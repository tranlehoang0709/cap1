"""Launcher safety: run_safe.bat and start-backend.cjs, with every external command mocked."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
RUN_BAT = REPO / 'run.bat'
SAFE_BAT = REPO / 'run_safe.bat'
BACKEND_LAUNCHER = REPO / 'AI_SERVER/.codex/prompt31l9b2a-evidence/start-backend.cjs'
GUARDED_PORTS = (3000, 3100, 8001, 8000, 8002, 8081, 43000, 48002, 48081)
START_LINE = 'start "%~2" /D "%~3" "%CONHOST%" cmd.exe /k call "%~f0" %~4'
needs_cmd = pytest.mark.skipif(os.name != 'nt', reason='cmd.exe required')


def run_launcher(tmp_path, busy=(), action='start', llama=False):
    """Run a copy of run.bat whose only process-creating line is replaced by a log entry."""
    repo = tmp_path / 'repo with space'
    for name in ('BE/package.json', 'frontend/next-app/package.json', 'AI_SERVER/.venv/Scripts/python.exe',
                 'AI_SERVER/.env.local', 'AI_SERVER/scripts/run_dev.py', 'AI_SERVER/scripts/run_local.py',
                 'AI_SERVER/scripts/run_robot_gateway.py'):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text('mock', encoding='ascii')
    source = RUN_BAT.read_bytes().decode('utf-8')
    assert source.count(START_LINE) == 1
    (repo / 'run.bat').write_bytes(source.replace(START_LINE, 'echo %~4>>"%MOCK_LOG%"').encode('utf-8'))
    shutil.copy(SAFE_BAT, repo / 'run_safe.bat')
    mocks = tmp_path / 'mocks'
    mocks.mkdir()
    log = tmp_path / 'calls.log'
    rows = ''.join(f'echo   TCP    127.0.0.1:{port}    0.0.0.0:0    LISTENING    4242\r\n' for port in busy)
    for name, body in (('netstat', rows), ('npm', ''), ('taskkill', 'echo KILL %*>>"%MOCK_LOG%"\r\n'),
                       ('tasklist', 'echo llama-server.exe 1\r\necho llama-server.exe 2\r\n' if llama else ''),
                       ('tailscale', 'echo PUBLISH>>"%MOCK_LOG%"\r\n'), ('ngrok', 'echo PUBLISH>>"%MOCK_LOG%"\r\n')):
        (mocks / f'{name}.cmd').write_bytes(('@echo off\r\n' + body + 'exit /b 0\r\n').encode('ascii'))
    system32 = Path(os.environ['SystemRoot']) / 'System32'
    env = dict(os.environ, PATH=f'{mocks};{system32}', MOCK_LOG=str(log), PATHEXT='.CMD;.EXE')
    env.pop('DRY_RUN', None)
    result = subprocess.run([str(system32 / 'cmd.exe'), '/d', '/c', str(repo / 'run_safe.bat'), action],
                            capture_output=True, text=True, env=env, cwd=tmp_path, timeout=60)
    calls = [line.strip() for line in log.read_text().splitlines()] if log.exists() else []
    return result, calls


@needs_cmd
def test_free_machine_starts_every_service_without_killing_or_publishing(tmp_path):
    result, calls = run_launcher(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == ['_be', '_fe', '_llama', '_cloud', '_local', '_gw']


@needs_cmd
@pytest.mark.parametrize('port', GUARDED_PORTS)
def test_busy_port_stops_startup_and_leaves_processes_alone(tmp_path, port):
    result, calls = run_launcher(tmp_path, busy=[port])
    assert result.returncode == 1, result.stdout + result.stderr
    assert f'Port {port} is already in use' in result.stdout
    assert 'Nothing was started or stopped' in result.stdout
    assert calls == []


@needs_cmd
def test_running_llama_server_is_never_killed(tmp_path):
    result, calls = run_launcher(tmp_path, llama=True)
    assert result.returncode == 1, result.stdout + result.stderr
    assert 'llama-server.exe is already running' in result.stdout
    assert calls == []


@needs_cmd
def test_dry_run_starts_and_stops_nothing(tmp_path):
    result, calls = run_launcher(tmp_path, busy=GUARDED_PORTS, action='dry-run', llama=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == []


@pytest.mark.parametrize('script', [RUN_BAT, SAFE_BAT], ids=['run', 'run_safe'])
def test_windows_launchers_have_no_publishing_command(script):
    source = script.read_text(encoding='utf-8').lower()
    assert 'funnel' not in source and 'ngrok' not in source


@pytest.mark.skipif(not shutil.which('node'), reason='Node.js required')
def test_backend_launcher_uses_absolute_entrypoint_from_any_working_directory(tmp_path):
    repo = tmp_path / 'repo with space'
    folder = repo / 'AI_SERVER/.codex/prompt31l9b2a-evidence'
    dotenv = repo / 'BE/node_modules/dotenv'
    elsewhere = tmp_path / 'other cwd'
    for directory in (folder, dotenv, elsewhere):
        directory.mkdir(parents=True)
    shutil.copy(BACKEND_LAUNCHER, folder / 'start-backend.cjs')
    (dotenv / 'index.js').write_text("exports.parse=()=>({APP_ENCRYPTION_KEY:'mock'});", encoding='ascii')
    (repo / 'BE/.env').write_text('', encoding='ascii')
    record = tmp_path / 'spawn.json'
    mock = tmp_path / 'mock.cjs'
    # Replaces spawn before the launcher loads it: no Backend and no database is started.
    mock.write_text(
        "require('child_process').spawn=(exe,args,options)=>{require('fs').writeFileSync(process.env.MOCK_RECORD,"
        "JSON.stringify({args,cwd:options.cwd,env:options.env}));return {pid:1,on(){}};};", encoding='ascii')
    env = dict(os.environ, LOCALAPPDATA=str(tmp_path / 'appdata'), MOCK_RECORD=str(record))
    result = subprocess.run([shutil.which('node'), '-r', str(mock), str(folder / 'start-backend.cjs')],
                            capture_output=True, text=True, env=env, cwd=elsewhere, timeout=60)
    assert result.returncode == 0, result.stderr
    spawned = json.loads(record.read_text(encoding='utf-8'))
    backend = (repo / 'BE').resolve()
    assert Path(spawned['cwd']) == backend
    assert Path(spawned['args'][-1]) == backend / 'src' / 'main.ts'
    assert Path(spawned['args'][-1]).is_absolute()
    assert {key: spawned['env'][key] for key in ('NODE_ENV', 'PORT', 'DB_PORT', 'DB_NAME')} == {
        'NODE_ENV': 'test', 'PORT': '43000', 'DB_PORT': '43316', 'DB_NAME': 'aiva_iot_test_31i2'}
