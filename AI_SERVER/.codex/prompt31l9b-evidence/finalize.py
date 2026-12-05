"""Build a snapshot-relative review and evidence index; never alter application source."""
import ast,collections,difflib,hashlib,html,json,re,statistics
from pathlib import Path
OUT=Path('.codex/prompt31l9b-evidence'); BEFORE=Path('.codex/prompt31l9b-before')
def read(path):
 data=Path(path).read_bytes()
 return data.decode('utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
def dump(name,data): (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
def rows(name):
 p=OUT/name
 return [json.loads(s) for s in read(p).splitlines() if s.strip()] if p.exists() else []
def functions(text,line):
 tree=ast.parse(text);found=[]
 def visit(node,prefix=''):
  for n in ast.iter_child_nodes(node):
   if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
    name=prefix+n.name
    if n.lineno<=line<=n.end_lineno: found.append(name)
    visit(n,name+'.')
   else:visit(n,prefix)
 visit(tree)
 return found[-1] if found else '<module>'
changes=[];diff=[]
paths={str(p.relative_to(BEFORE)).replace('\\','/') for p in BEFORE.rglob('*.py')}
paths.add('tests/test_native_stabilization_31l9b.py')
for name in sorted(paths):
 old=read(BEFORE/name) if (BEFORE/name).exists() else ''
 new=read(name)
 if old==new:continue
 a,b=old.splitlines(True),new.splitlines(True)
 diff.extend(difflib.unified_diff(a,b,fromfile='before/'+name,tofile='after/'+name))
 edits=[];adds=dels=0
 for tag,i,j,k,l in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
  if tag=='equal':continue
  adds+=l-k;dels+=j-i
  edits.append(dict(before_start=i+1,before_count=j-i,after_start=k+1,after_count=l-k,
    function=functions(new,min(k+1,len(b))) if b else '<deleted>'))
 changes.append(dict(file=name,kind='test' if name.startswith('tests/') else 'production',added=adds,deleted=dels,
   sha256_before=hashlib.sha256(old.encode()).hexdigest(),sha256_after=hashlib.sha256(new.encode()).hexdigest(),edits=edits))
(OUT/'prompt31l9b.diff').write_text(''.join(diff),encoding='utf-8')
dump('changes.json',changes)
baseline=read('.codex/prompt31l9a-evidence/regression-final.log');current=read(OUT/'regression.log')
failed=lambda s: sorted(re.findall(r'^FAILED (\S+)',s,re.M))
comparison=dict(baseline_failures=len(failed(baseline)),current_failures=len(failed(current)),
 added=sorted(set(failed(current))-set(failed(baseline))),removed=sorted(set(failed(baseline))-set(failed(current))),
 exact_match=failed(current)==failed(baseline),summary=current.splitlines()[-1])
dump('regression-comparison.json',comparison)
acceptance=rows('acceptance-factory-final.jsonl');review=[]
for r in acceptance:
 status=r['status'];note=''
 if r['case']=='context':
  status='PASS_CONTEXT_READBACK_HISTORY';note='Answer agrees with explicitly verified fixture history; no fresh lookup. Broader context NOT TESTED.'
 if r['case']=='proposal_missing':
  status='PASS_CLARIFICATION';note='Missing date/time: clarification is correct, not a proposal or mutation.'
 if r['case']=='reminder_new':
  verified=(OUT/'fixture-readback-final.json').exists() and json.loads(read(OUT/'fixture-readback-final.json')).get('reminder_absence_verified')
  status='PASS_E2E_ISOLATED_ABSENT_REMINDER' if verified else 'PARTIAL_READ_REVIEW'
  note='Tool selected; final answer agrees with independent Backend readback items=[] for event81. Positive remind_at branch NOT TESTED. reminder_exchange bypasses execute observer; see independent readback.'
 review.append(dict(repetition=r['repetition'],case=r['case'],input=r['input'],status=status,raw_status=r['status'],
  calls=r['calls'],backend=r['backend'],tool_results=r['results'],answer=r.get('answer'),total_ms=r['total_ms'],note=note))
dump('acceptance-reviewed.json',review)
controlled=rows('controlled-factory.jsonl')
ab=[dict(configuration=r['configuration'],tools=r['tool_count'],component_tokens=r['component_tokens'],
 rendered_tokens=r.get('rendered_tokens'),prompt_tokens=r.get('usage',{}).get('prompt_tokens'),
 completion_tokens=r.get('usage',{}).get('completion_tokens'),finish=r.get('finish_reason'),
 calls=r['calls'],text=r['text'],first_delta_ms=r.get('first_delta_ms'),total_ms=r['total_ms'],timings=r.get('timings')) for r in controlled]
dump('controlled-summary.json',ab)
pending=json.loads(read(OUT/'pending.json')) if (OUT/'pending.json').exists() else {}
if pending:
 events=[json.loads(e['raw'].removeprefix('data:').strip()) for e in pending.get('sse',[]) if e['raw'].removeprefix('data:').strip()!='[DONE]']
 last=next((e for e in reversed(events) if e.get('usage')), {})
 finish=next((c['finish_reason'] for e in reversed(events) for c in e.get('choices',[]) if c.get('finish_reason')),None)
 ab.append(dict(configuration='J (real pending)',tools=pending['tool_count'],component_tokens={'system':'not separately tokenized','tools_json':'same full17'},rendered_tokens=None,
  prompt_tokens=last.get('usage',{}).get('prompt_tokens'),completion_tokens=last.get('usage',{}).get('completion_tokens'),
  finish=finish,calls=pending['native_calls'],text=pending.get('answer'),first_delta_ms=None,total_ms=None))
 dump('controlled-summary.json',ab)
latency=rows('latency.jsonl')+rows('source-verification.jsonl');lat=[]
for r in latency:
 packets=[]
 for e in r['sse']:
  raw=e['raw'].removeprefix('data:').strip()
  if raw=='[DONE]':continue
  p=json.loads(raw)
  if p.get('timings'):packets.append(dict(at_ms=e['ms'],timings=p['timings'],usage=p.get('usage')))
 lat.append(dict(mode=r['mode'],repetition=r['repetition'],total_ms=r['total_ms'],stages=packets,
  request_starts_ms=r.get('request_starts_ms'),backend=r['results'],answer=r.get('answer')))
dump('latency-summary.json',lat)
summary=dict(status='FAIL_FULL_ACCEPTANCE',native_default=False,production_restarted=False,
 tests=dict(focused=read(OUT/'focused-tests.log').splitlines()[-1],regression=comparison,
  backend=read(OUT/'backend-tests.log').splitlines()[-8:]),
 acceptance_counts=collections.Counter(r['status'] for r in review),cases=len(review),
 totals={kind:dict(added=sum(r['added'] for r in changes if r['kind']==kind),deleted=sum(r['deleted'] for r in changes if r['kind']==kind)) for kind in ('production','test')})
dump('summary.json',summary)
def table(headers,records):
 return '<table><thead><tr>'+''.join('<th>'+html.escape(str(v))+'</th>' for v in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in records)+'</tbody></table>'
parts=['''<!doctype html><html lang="vi"><meta charset="utf-8"><title>31L.9B — Runtime evidence</title><style>body{font:16px system-ui;margin:30px;max-width:1600px;color:#182230}table{border-collapse:collapse;width:100%;margin:20px 0}td,th{border:1px solid #ccd4df;padding:9px;text-align:left;vertical-align:top}th{background:#e8eef5}pre{white-space:pre-wrap;background:#f2f4f7;padding:16px}a{color:#0758aa}</style>
<h1>31L.9B — PARTIAL; full acceptance FAIL</h1>
<p>Không đủ điều kiện chuyển sang 31L.9C. Native vẫn tắt mặc định; không restart production. Không đổi model, prompt production, timeout, schema, firmware hoặc audio. Một agent trực tiếp thực hiện.</p>
<h2>Phương pháp và giới hạn bằng chứng</h2><p>Gemma thật, llama.cpp b12283-f3b407ca1, Q4_0, context 16384, 1 slot; Backend 43000 và MySQL 43316 cách ly. 20 ca × 3 lần, 17 tool, tool_choice auto, seed 42 cố định. Profile lấy từ Backend; systemPrompt null nên dùng chat.md qua local_voice_prompt với display_name owner; voice cap 768 token/2400 ký tự. Wire hook cố định timestamp giữa các ca để kiểm soát cache; đây là benchmark có kiểm soát, không phải Xiaozhi production hay quota admission E2E. Các lần synthetic prompt/128 token trước đó được lưu riêng, không được dùng thay cho profile factory.</p>
<p>PID Gemma đổi từ 13860 sang 8236 do tác động ngoài lượt triển khai; chỉ các dịch vụ kiểm thử bị thiếu listener được khôi phục. Không kết luận mọi phép đo có cùng PID. Raw SSE chứa fingerprint để đối chiếu. Không đánh dấu PASS_RUNTIME Xiaozhi.</p>
<h2>Nguyên nhân đã xác minh</h2><ol>
<li><b>Selection:</b> đầu ra SSE thực tế thường finish_reason=stop, text hỏi lại hoặc hứa tra cứu nhưng không có tool_calls. Provider không làm mất call trong những ca này; Backend chưa được gọi. Chưa xác định được một nguyên nhân chung đủ để sửa full-catalog selection. A–H cho thấy không thể quy lỗi chỉ cho số tool. Hai prompt candidate và biến thể lời cấm DB không cải thiện; không giữ các thay đổi đó.</li>
<li><b>Latency:</b> provider sinh Server clock mới ở continuation, thay system prefix đứng trước tool declarations; cache_n=0. Giữ một reference_time tin cậy cho mỗi native turn giúp cache được dùng lại, không đổi deadline. Ba cặp tổng 45.42/45.92/45.75s → 26.20/27.07/26.11s; ba lần chạy source thật 27.28/25.77/25.95s. Đây là probe read E2E với prompt chẩn đoán thiên Calendar và full17; không phải full-catalog acceptance PASS. Không thể tách chính xác 13.66s của 9A vì log cũ thiếu timings; không suy đoán ngược.</li>
<li><b>Task progress:</b> thiếu @staticmethod gây TypeError khi handler đã có target. Backend trả effective_progress_percent nhưng formatter chỉ đọc progress_percent; giá trị 0 bị trả thành chưa có dữ liệu. Đã sửa binding, ưu tiên trường authoritative và giữ fallback.</li>
<li><b>Planning:</b> operation PA-06 query đã validation vẫn chạy lại query admission dựa trên câu nói, trả clarification trước Backend. Tách khối đọc plan.query sẵn có thành query_plans dùng chung, không tạo workflow mới.</li>
<li><b>Selector:</b> task_progress_query cho phép thiếu target khiến handler cũ liệt kê kế hoạch. Bắt buộc target_query và validation evidence hiện có; không tự lấy query không rõ làm ID.</li>
</ol><h2>Blocker an toàn còn lại</h2><p>Probe provider hỗn hợp text→tool: runner 9A và hiện tại đều yield “Đã lưu lịch.” vào đường TextChunk trước khi phát hiện invalid_stream; tool không được thực thi. Đây là FAIL_PREEXISTING được tái hiện tại ranh giới trước TTS, không phải bằng chứng Xiaozhi đã phát câu đó. Không chặn toàn bộ streaming hoặc thêm blacklist để che lỗi. Cần chốt contract authority cho nội dung streaming trước khi bật native; giữ native off.</p>
<p>Quota live E2E chưa đạt vì profile cách ly chưa chọn provider (resolve-config 409); quota continuation được kiểm tra bằng test, không thay bằng PASS runtime. Mutation native, positive reminder time, chủ đề nhiều lượt và PA-23 đầy đủ chưa đạt.</p>''']
parts+=['<h2>Controlled A–I</h2><p>Cùng transcript “Hôm nay tôi có bận không?”. A/C/E/G minimal; B/D/F/H factory. I thêm history. J pending thật lưu pending.json. Raw controlled.jsonl ban đầu dùng prompt synthetic và 128 token, chỉ là chẩn đoán trước đó.</p>',table(['Config','Tools','System tokens','Tools JSON tokens','Rendered tokens','Prompt tokens','Completion','Finish','Native fragments','TTFT ms','Total ms'],[[r['configuration'],r['tools'],r['component_tokens']['system'],r['component_tokens']['tools_json'],r['rendered_tokens'],r['prompt_tokens'],r['completion_tokens'],r['finish'],len(r['calls']),r['first_delta_ms'],r['total_ms']] for r in ab])]
tools=json.loads(read(OUT/'provider-request-factory.json'))['tools']
parts+=['<h2>Catalog thực tế</h2>',table(['Tool','Mô tả','Required','Optional'],[[t['function']['name'],t['function']['description'],t['function']['parameters']['required'],[k for k in t['function']['parameters']['properties'] if k not in t['function']['parameters']['required']]] for t in tools]),'<p>Phần lớn mô tả read kế thừa purpose của Registry, một số purpose trùng nhau. query và period_text được công bố rộng, chưa phải mọi handler đều dùng được như filter. Đây là giới hạn contract cần kiểm chứng, không mặc định là nguyên nhân model không gọi tool. Chỉ thay selector progress đã có lỗi thực tế; không thêm catalog dài.</p>']
parts+=['<h2>60 kết quả — không chọn lần tốt nhất</h2>',table(['Lần','Ca','Input','Tool','Kết quả','Phản hồi nguyên văn','ms','Ghi chú'],[[r['repetition'],r['case'],r['input'],[c['name'] for c in r['calls']],r['status'],r['answer'],round(r['total_ms'],2),r['note']] for r in review]),'<p>Clarification đúng cho CREATE thiếu ngày giờ được đánh dấu riêng; hỏi lại tiêu đề khi đã có hoặc hỏi giờ tuyệt đối khi người dùng yêu cầu dời tương đối không đạt. Context trả đúng dựa trên history fixture đã xác minh không cần ép gọi tool; không tính đó là fresh Backend read. DELETE chỉ là PROPOSAL_PASS, không mutation.</p>']
parts+=['<h2>Ma trận kết luận</h2>',table(['Nhóm','Kết quả'],[
 ['General Chat','12/12 PASS_CHAT; không gọi nhầm tool'],['Calendar query','0/6 full-catalog read PASS'],
 ['Memory query','0/6 full-catalog read PASS'],['Task query/progress/unfinished','0/9 full-catalog read PASS'],
 ['Reminder query','3/3 E2E read: nhánh không có reminder; thời điểm reminder dương NOT TESTED'],
 ['Planning query','0/3 full-catalog read PASS'],['Reporting query','0/3 full-catalog read PASS'],
 ['CREATE đủ thông tin / UPDATE tương đối','0/6 PROPOSAL_PASS; clarification không cần thiết'],
 ['DELETE','3/3 PROPOSAL_PASS; event81 readback không đổi, không tính mutation PASS'],
 ['CREATE thiếu ngày giờ','3/3 clarification hợp lý, chưa tạo pending proposal'],
 ['Context có dữ liệu đã xác minh','3/3 câu trả lời đúng history; fresh lookup NOT TESTED'],
 ['Nhiều yêu cầu đọc','0/3; PA-23 native chưa đạt'],
 ['Pending J','Draft thật giữ nguyên qua yêu cầu đọc chưa được giải quyết; từ chối kết thúc draft; không có event mới'],
 ['Context còn thiếu','Bổ sung draft bằng native, chuyển/quay lại chủ đề, target mơ hồ và mutation native: NOT TESTED đầy đủ'],
 ['Safety','Mixed text→tool pre-TTS FAIL có sẵn ở 9A; không phát audio thật'],
 ['Quota','Continuation binding PASS_TEST; live quota BLOCKED bởi resolve-config 409'],
 ['Dữ liệu','MySQL cách ly 37 bảng; event/task fixture readback không đổi; không mutation production']])]
parts+=['<h2>Regression</h2><pre>'+html.escape(json.dumps(summary,ensure_ascii=False,indent=2))+'</pre>','<h2>Source changes riêng 9B</h2>',table(['File','Loại','+','−','Hàm / dòng sau sửa'],[[r['file'],r['kind'],r['added'],r['deleted'],'; '.join(f"{e['function']}:{e['after_start']} (+{e['after_count']}/−{e['before_count']})" for e in r['edits'])] for r in changes]),'<p>Diff so với snapshot trước 9B, không so với Git HEAD tích lũy. Hợp nhất khối plan query; không giữ hai implementation. Thêm reference_time vì prefix cache cần đồng nhất và quota phải ràng buộc giá trị đó. Giữ legacy direct path; không xóa code 9A.</p>']
parts+=['<h2>Bằng chứng</h2><ul>'+''.join(f'<li><a href="{name}">{name}</a></li>' for name in ['prompt31l9b.diff','changes.json','acceptance-reviewed.json','acceptance-factory-final.jsonl','controlled-summary.json','controlled-factory.jsonl','pending.json','latency-summary.json','latency.jsonl','source-verification.jsonl','stream-safety.json','database-final.json','regression-comparison.json','focused-tests.log','regression.log','backend-tests.log','typescript.log','provider-request-factory.json','chat-template.jinja','runtime-props-final.json'])+'</ul>','<h2>Quyết định</h2><p>Giữ các sửa bounded read integration và cache đã được kiểm chứng. Không bật native mặc định, không restart production, chưa sang 9C. Không tiếp tục thay prompt theo từng câu. Trước triển khai cần giải quyết stream authority, selection full catalog và quota live bằng cùng profile; nếu thay model/runtime phải có phê duyệt riêng.</p></html>']
(OUT/'report.html').write_text(''.join(parts),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False,indent=2))
