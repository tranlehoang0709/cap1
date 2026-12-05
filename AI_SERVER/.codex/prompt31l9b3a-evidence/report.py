import collections,html,json
from pathlib import Path
OUT=Path(__file__).parent
rows=[json.loads(s) for s in (OUT/'selection-summary.jsonl').read_text(encoding='utf-8').splitlines()]
test_bytes=(OUT/'targeted.log').read_bytes()
tests=test_bytes.decode('utf-16' if test_bytes.startswith(b'\xff\xfe') else 'utf-8-sig').splitlines()[-1]
report={
 'status':'BLOCKED_NATIVE_MEMORY_SELECTION','production_added':0,'production_deleted':0,
 'experiments':[{ 'variant':v,'cases':len(rs),'tool_calls':sum(len(x['calls']) for x in rs),
    'latency_ms':[round(x['total_ms'],2) for x in rs]} for v in ('baseline','description','policy','minimal_arguments')
    if (rs:=[r for r in rows if r['variant']==v])],
 'fixtures':json.loads((OUT/'fixture-counts.json').read_text()),
 'first_deviation':'Gemma SSE emits content and finish_reason=stop, without tool_calls. Validator, workflow and Backend are not reached by these16Memory probes.',
 'selection_root_cause':'UNKNOWN. Memory tool was present and authorized. Changing its description, adding a shared source-authority instruction, and removing optional arguments independently did not improve selection. No evidence supports keeping these changes.',
 'integration_gap':{'file':'app/personal_assistant/tool_registry.py:253','reader':'app/services/voice_memory.py:470',
    'detail':'Native schema has no query_fields; bridge leaves query_fields=[] and category may be None. Existing semantic reader clarifies before querying Backend. A valid category alone still results in zero Backend reads.',
    'evidence':'bridge-audit-summary.json. These manually constructed calls are diagnostic, not native E2E PASS.'},
 'backend_readback':'Real Backend43000 confirms owner9 has1Memory item and owner10 has0. Existing direct summary reader performs one authenticated read for each. The other two exact formulations did not resolve in that reader. No data changes.',
 'controls':[{ 'case':r['case'],'finish':r['finish_reason'],'calls':r['calls'],'reply':r['text'],'total_ms':r['total_ms']} for r in rows if r['variant']=='controls'],
 'control_assessment':'General Chat answered naturally. Native Calendar probe also asked an unnecessary clarification and made no call; this is not a new regression because application source is unchanged. Previously reported Calendar PASS_MANUAL is not replaced by this probe.',
 'tests':tests,'full_regression':False,
 'native_memory_e2e':'NOT PASSED on either owner; no model-selected workflow readback exists.',
 'latency_caveat':'Cold/warm cache differs across requests. Do not interpret shorter later requests as a production optimization. No token-limit finish observed.',
 'limits':'Same model, original captured prompt, exactly8readtools, auto choice, fixedseed42. Descriptions/policy/schema variants only diagnostic, not deployed. No forced tool, classifier, keyword routing, database mutation or production restart.',
 'runtime':'Restored missing isolated services using approved permanent launcher; Gemma already running at PID10040. Endpoint and device credential unchanged. No selection change was deployed.',
 'raw_evidence':json.loads((OUT/'private-evidence.json').read_text()),
 'privacy':'Full requests/SSE and Memory values remain only under the ACL-restricted capture directory, subject to24h cleanup. Summaries contain counts and generic diagnostic utterances.',
 'decision':'Stop further prompt experiments. BLOCKED; no unproven source change retained. Do not request Xiaozhi Memory retest until selection and bridge are resolved.'}
(OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
page='<meta charset="utf-8"><title>31L.9B.3A — BLOCKED</title><style>body{font:16px system-ui;margin:30px}pre{white-space:pre-wrap;background:#f3f5f7;padding:20px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccd;padding:9px;vertical-align:top}</style><h1>31L.9B.3A — BLOCKED</h1><p>Không giữ thay đổi chưa có hiệu quả. Production +0/−0 dòng.</p><pre>'+html.escape(json.dumps(report,ensure_ascii=False,indent=2))+'</pre><h2>Toàn bộ18probe thực tế</h2><table><tr><th>Variant</th><th>Input</th><th>Finish</th><th>Tool fragments</th><th>Reply</th><th>Total/TTFT ms</th><th>Usage</th></tr>'
for r in rows:
 page+='<tr>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in [r['variant'],r['input'],r['finish_reason'],r['calls'],r['text'],f"{r['total_ms']:.2f}/{r['ttft_ms']:.2f}",r.get('usage')])+'</tr>'
page+='</table><p><a href="source-comparison.json">Source unchanged checksums</a> · <a href="bridge-audit-summary.json">Bridge audit</a> · <a href="targeted.log">Targeted tests</a></p>'
(OUT/'report.html').write_text(page,encoding='utf-8')
print(json.dumps({'status':report['status'],'tests':tests,'counts':dict(collections.Counter(r['variant'] for r in rows))},indent=2))
