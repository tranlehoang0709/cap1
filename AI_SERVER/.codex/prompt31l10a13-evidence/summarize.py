import ast
import difflib
import hashlib
import html
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

root = Path(__file__).resolve().parents[2]
out = Path(__file__).parent
before = root / '.codex/prompt31l10a13-before'
paths = ['app/personal_assistant/semantic_roles.py', 'app/personal_assistant/tool_registry.py',
         'app/services/calendar_voice.py', 'app/services/live_local.py', 'tests/test_argument_recovery_31l10a13.py']
changes, patches = [], []
for relative in paths:
    path = root / relative
    old = (before / path.name).read_text(encoding='utf-8') if (before / path.name).exists() else ''
    new = path.read_text(encoding='utf-8')
    diff = list(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
        fromfile='before/' + relative, tofile='after/' + relative))
    patches.extend(diff)
    old_functions = {n.name: ast.dump(n, include_attributes=False) for n in ast.walk(ast.parse(old.lstrip(chr(65279))))
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    functions = [{'function':n.name, 'line':n.lineno} for n in ast.walk(ast.parse(new.lstrip(chr(65279))))
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and old_functions.get(n.name) != ast.dump(n, include_attributes=False)]
    changes.append({'file': relative, 'kind':'test' if relative.startswith('tests/') else 'production',
        'added':sum(l.startswith('+') and not l.startswith('+++') for l in diff),
        'deleted':sum(l.startswith('-') and not l.startswith('---') for l in diff),
        'sha256':hashlib.sha256(path.read_bytes()).hexdigest(), 'functions': functions})
(out/'changes.diff').write_text(''.join(patches), encoding='utf-8')
(out/'changes.json').write_text(json.dumps(changes, ensure_ascii=False, indent=2), encoding='utf-8')
live = json.loads((out/'live-results.json').read_text(encoding='utf-8'))
readback = json.loads((out/'mysql-readback.json').read_text(encoding='utf-8'))
conversations=json.loads((out/'device-conversations.json').read_text(encoding='utf-8'))
runtime={'capture':json.loads((root/'.codex/prompt31l9b2-evidence/active-capture.json').read_text(encoding='utf-8-sig')),
         'session':json.loads((root/'.codex/prompt31l9b2-evidence/calendar-create-session.json').read_text(encoding='utf-8-sig'))}
report = {'status':'READY_FOR_DEVICE_TEST; Required Native CREATE E2E NOT PASSED',
    'tests':{'passed':128,'xfail':3,'failed':0,'scope':'targeted; not full regression'},
    'live':live, 'mysql':readback, 'changes':changes,
    'runtime':runtime, 'device_conversations':conversations,
    'runtime_findings':['No new device-6 event or committed CREATE receipt; only prior Direct E2E event 89.',
        'Actual native call recovered into Calendar conflict proposal: 6/7 overlaps; no verified user confirmation/mutation.',
        'Later capture exposed unclear recurrence discarding a valid date; fixed and tested after capture, then redeployed.',
        'Pending semantic interpretation timed out around 5 seconds; incomplete native stream took 88.748 seconds. Not fixed in this scope.',
        'VOICE reminder admission is disabled: delivery_unsupported; notify_origin_valid=true.'],
    'limits':['Three text-only safety xfails remain.', 'No mutation or confirmation performed by agent.',
              'Live Gemma tests prove selection and real proposal only; mixed-field normalization additionally has recorded-argument tests.',
              'Shared grounding projection is reusable; only Calendar recovery integration is enabled and verified in this task.']}
(out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
rows = ''.join('<tr><td>'+html.escape(c['file'])+'</td><td>+'+str(c['added'])+' / −'+str(c['deleted'])+
               '</td><td>'+html.escape(', '.join(f"{f['function']}:{f['line']}" for f in c['functions']))+'</td></tr>' for c in changes)
page = '''<!doctype html><meta charset="utf-8"><title>31L.10A.13</title>
<style>body{font:16px system-ui;max-width:1200px;margin:32px auto;background:#151515;color:#eee}td,th{border:1px solid #555;padding:10px;text-align:left}table{border-collapse:collapse}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>
<h1>31L.10A.13 — Argument grounding & recovery</h1>
<p>Targeted: 128 PASS, 3 xfail. Required Native → proposal thật: đạt. CREATE E2E trên thiết bị: CHƯA ĐẠT; không có mutation/receipt mới.</p>
<p>Giờ thiếu buổi không được mặc định. Chỉ dùng transcript và context người dùng; không lấy lời assistant làm bằng chứng.</p>
<table><tr><th>File</th><th>Thêm / xóa</th><th>Hàm : line</th></tr>'''+rows+'</table><h2>Hội thoại thực tế (UTC+7)</h2><table><tr><th>Thời gian / Turn</th><th>STT nguyên văn</th><th>Phản hồi nguyên văn</th></tr>'
for turn in conversations:
    local=datetime.fromisoformat(turn['time']).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%H:%M:%S')
    page+='<tr><td>'+local+'<br>'+html.escape(turn['turn'])+'</td><td>'+html.escape(turn['stt'])+'</td><td>'+html.escape(' '.join(turn['responses']) or 'Không có phản hồi trong capture')+'</td></tr>'
page+='</table><h2>Bằng chứng thực tế và giới hạn</h2><pre>'+html.escape(json.dumps(report,ensure_ascii=False,indent=2))+'</pre>'
(out/'report.html').write_text(page,encoding='utf-8')
for kind in ('production','test'):
    selected = [c for c in changes if c['kind']==kind]
    print(kind, '+'+str(sum(c['added'] for c in selected)), '-'+str(sum(c['deleted'] for c in selected)))
print(json.dumps(changes,ensure_ascii=False))

