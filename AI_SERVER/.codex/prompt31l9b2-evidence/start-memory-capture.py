"""One-time development AI launcher using the existing isolated capture hooks."""
import importlib.util
import json
import os
import time
from pathlib import Path

evidence = Path(__file__).resolve().parent
wrapper = evidence / 'start_isolated.py'
os.environ['SMOKE_TEST_DEVICE_ID'] = '6'
spec = importlib.util.spec_from_file_location('isolated_memory_runtime', wrapper)
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)

capture_root = evidence / 'memory-acceptance-capture'
configure_capture = runtime.configure_capture
runtime.configure_capture = lambda root=None: configure_capture(capture_root)
application = runtime.create_app()

# Exercise the same logger/file path with a harmless synthetic preflight line,
# separate from the device acceptance capture and without a business request.
import app.core.logging as diagnostic
acceptance_file = os.environ['PA01_DIAG_CAPTURE_FILE']
preflight_file = str(capture_root / 'capture-preflight.jsonl')
os.environ['PA01_DIAG_CAPTURE_FILE'] = preflight_file
diagnostic._pa01_capture_deadline = time.monotonic() + 3600
diagnostic.pa01_delete_diagnostic('CP02.stt_final', session_ref='capture-preflight',
    turn_ref='capture-preflight', capture_device_id='6', transcript='capture preflight only')
if not Path(preflight_file).is_file() or not Path(preflight_file).read_text(encoding='utf-8').strip():
    raise RuntimeError('Workspace capture preflight failed')
os.environ['PA01_DIAG_CAPTURE_FILE'] = acceptance_file
diagnostic._pa01_capture_turns.clear()
pointer = evidence / 'active-capture.json'
metadata = json.loads(pointer.read_text(encoding='utf-8'))
metadata.update(capture_seconds=3600, max_turns=20, preflight_file=preflight_file)
pointer.write_text(json.dumps(metadata, indent=2), encoding='utf-8')

import uvicorn
uvicorn.run(application, host='127.0.0.1', port=48002, proxy_headers=False,
    access_log=False)
