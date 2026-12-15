"""PC B580 half of run_b580.ps1: llama 8001, AI_SERVER 8002, robot gateway 8081, ngrok.

The Backend runs on the laptop and is reached through the SSH reverse tunnel on 127.0.0.1:3000.
Usage: py -3 b580_stack.py start|stop|status   (spawn is used internally by start)
Nothing that was not started by this script is ever stopped.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT = Path(r'F:\codecapstone\tichhopv5')
AI, BE = PROJECT / 'AI_SERVER', PROJECT / 'BE'
LOGS = Path(r'F:\AIVA-Control-Center\logs')
STATE = LOGS / 'b580-stack-pids.json'
TASK = 'AivaB580Stack'
PUBLIC_HOST = 'thickness-outshine-gathering.ngrok-free.dev'
LLAMA = [r'F:\ai-models\llama-vulkan\llama-server.exe', '-m', r'F:\ai-models\gemma4-12b-q4_k_m.gguf',
         '--host', '127.0.0.1', '--port', '8001', '-c', '8192', '-ngl', '999',
         '--api-key-file', r'F:\ai-models\llama-vulkan\api-keys.txt']
NGROK = [r'F:\ngrok.exe', 'http', '127.0.0.1:8081', f'--url={PUBLIC_HOST}',
         f'--traffic-policy-file={PROJECT}\\reports\\ngrok\\dev-robot-policy.yml']


def dotenv(path):
    values = {}
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        match = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$', line.strip())
        if match:
            key, value = match.groups()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
                value = value[1:-1]
            values[key] = value
    return values


def listening(port):
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(('127.0.0.1', port)) == 0


def running(image):
    out = subprocess.run(['tasklist', '/NH', '/FI', f'IMAGENAME eq {image}'], capture_output=True, text=True)
    return image in out.stdout


def spawn():
    """Runs inside the desktop session (scheduled task) so children outlive SSH."""
    tokens = dotenv(BE / '.env')
    # Same derivation as run_b580.ps1 -> no extra secret is stored or sent.
    proof = hmac.new(tokens['AI_TOOL_SERVICE_TOKEN'].encode(), b'aiva-voice-proof', hashlib.sha256).hexdigest()
    ai = os.environ | dotenv(AI / '.env.local') | dict(
        AI_RUNTIME='local', AI_SERVER_BACKEND_MODE='integrated', AI_SERVER_ROBOT_ENABLED='true',
        AI_SERVER_ROBOT_ENERGY_THRESHOLD='300', AI_SERVER_ROBOT_TOKEN=secrets.token_urlsafe(32),
        AI_SERVER_BACKEND_URL='http://127.0.0.1:3000', AI_SERVER_BACKEND_ALLOW_LOCAL_HTTP='true',
        AI_SERVER_BACKEND_DEVICE_TOKEN=tokens['AI_DEVICE_SERVICE_TOKEN'],
        AI_SERVER_BACKEND_CONFIG_TOKEN=tokens['AI_CONFIG_SERVICE_TOKEN'],
        AI_SERVER_BACKEND_QUOTA_TOKEN=tokens['AI_QUOTA_SERVICE_TOKEN'],
        AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN=tokens['AI_TOOL_SERVICE_TOKEN'],
        AI_SERVER_WEB_TOKEN=tokens['AI_SERVER_WEB_TOKEN'],
        AI_SERVER_MEMORY_CONFIRMATION_SECRET=proof, CALENDAR_VOICE_WRITES_ENABLED='true',
        PYTHONDONTWRITEBYTECODE='1')
    gateway = ai | dict(AI_RUNTIME='cloud', AI_SERVER_GATEWAY_PUBLIC_HOST=PUBLIC_HOST,
                        AI_SERVER_LOG_DIR=str(LOGS / 'v9gw'))
    python = str(AI / '.venv' / 'Scripts' / 'python.exe')
    plan = [('llama', 8001, LLAMA, Path(LLAMA[0]).parent, os.environ),
            ('ai', 8002, [python, str(AI / 'scripts' / 'run_local.py')], AI, ai),
            ('gateway', 8081, [python, str(AI / 'scripts' / 'run_robot_gateway.py')], AI, gateway),
            ('ngrok', None, NGROK, PROJECT, os.environ)]
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    started = json.loads(STATE.read_text()) if STATE.exists() else {}
    for name, port, args, cwd, env in plan:
        if (listening(port) if port else running('ngrok.exe')):
            continue
        with (LOGS / f'b580-{name}-{stamp}.log').open('ab') as log:
            started[name] = subprocess.Popen(args, cwd=cwd, env=dict(env), stdin=subprocess.DEVNULL,
                                             stdout=log, stderr=log, creationflags=flags, close_fds=True).pid
    STATE.write_text(json.dumps(started))


def command_line(pid):
    out = subprocess.run(['powershell', '-NoProfile', '-Command',
                          f'(Get-CimInstance Win32_Process -Filter "ProcessId={int(pid)}").CommandLine'],
                         capture_output=True, text=True)
    return out.stdout.strip()


def status():
    for name, port in (('MySQL', 3306), ('llama', 8001), ('AI_SERVER', 8002), ('gateway', 8081)):
        print(f'  PC {name:10} :{port}  {"RUNNING" if listening(port) else "STOPPED"}')
    print(f'  PC ngrok            {"RUNNING" if running("ngrok.exe") else "STOPPED"}')


def stop():
    """Stops AI_SERVER and gateway started by this script; llama, ngrok and MySQL stay up."""
    started = json.loads(STATE.read_text()) if STATE.exists() else {}
    for name, script in (('ai', 'run_local.py'), ('gateway', 'run_robot_gateway.py')):
        pid = started.pop(name, None)
        if pid and script in command_line(pid):
            subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True)
            print(f'  stopped {name} (PID {pid})')
    STATE.write_text(json.dumps(started))


def start():
    if not listening(3306):
        raise SystemExit('PC MySQL (3306) is not running. Start the AIVA_MySQL service first.')
    action = f'"{sys.executable}" "{Path(__file__)}" spawn'
    subprocess.run(['schtasks', '/create', '/tn', TASK, '/tr', action, '/sc', 'once', '/st', '00:00', '/f'],
                   check=True, capture_output=True)
    try:
        subprocess.run(['schtasks', '/run', '/tn', TASK], check=True, capture_output=True)
        for _ in range(180):
            if all(map(listening, (8001, 8002, 8081))):
                break
            time.sleep(1)
    finally:
        subprocess.run(['schtasks', '/delete', '/tn', TASK, '/f'], capture_output=True)
    status()
    if not all(map(listening, (8001, 8002, 8081))):
        raise SystemExit(f'Some PC services did not start; see {LOGS}\\b580-*.log')


if __name__ == '__main__':
    actions = dict(start=start, stop=stop, status=status, spawn=spawn)
    actions[sys.argv[1] if len(sys.argv) > 1 else 'status']()
