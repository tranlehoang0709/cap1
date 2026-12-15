"""Phase 5G.3: the development launcher must never publish the Gateway by itself."""
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path('scripts/start-native-dev.ps1')


def test_launcher_has_no_publishing_command():
    commands = [line.strip() for line in SCRIPT.read_text(encoding='utf-8').splitlines()
                if 'tailscale.exe' in line and '&' in line]
    assert commands == ['$funnel=& tailscale.exe funnel status --json']


@pytest.mark.skipif(not shutil.which('powershell'), reason='Windows PowerShell required')
@pytest.mark.parametrize('status,warning', [
    ('{}', ''),
    ('{"AllowFunnel":{"host:8443":true}}', 'already configured'),
])
def test_launcher_tail_only_reads_funnel_state(tmp_path, status, warning):
    source = SCRIPT.read_text(encoding='utf-8')
    tail = source[source.index('# Read-only: this launcher never publishes'):]
    calls = tmp_path / 'calls.txt'
    script = tmp_path / 'tail.ps1'
    # A function shadows the real executable, so Tailscale is never touched.
    script.write_text(
        "$ErrorActionPreference='Stop'\n"
        f"function tailscale.exe {{ Add-Content -LiteralPath '{calls}' -Value ($args -join ' '); "
        f"$global:LASTEXITCODE=0; '{status}' }}\n" + tail, encoding='utf-8-sig')
    result = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script)],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert calls.read_text(encoding='utf-8-sig').split('\n')[:-1] == ['funnel status --json']
    assert ('already configured' in result.stdout) is bool(warning)
    assert 'nothing published' in result.stdout
