"""Phase 5B item 4: launcher tests must leave the process environment as they found it."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = '''
import os, sys
BEFORE = dict(os.environ)
PATH_BEFORE = list(sys.path)

def pytest_sessionfinish(session):
    added = sorted(set(os.environ) - set(BEFORE) - {'PYTEST_CURRENT_TEST', 'PYTEST_VERSION'})
    changed = sorted(k for k in BEFORE if k != 'PYTEST_CURRENT_TEST' and os.environ.get(k) != BEFORE[k])
    print('ENVIRONMENT-LEAK', added, changed)
'''


@pytest.mark.parametrize('name', [
    'test_scoped_create_launcher_31l10a31', 'test_scoped_memory_launcher_31l10c1',
    'test_delivery_scope_31l10a14', 'test_business_trace_31l9b2d',
])
def test_launcher_tests_do_not_leak_environment(name, tmp_path):
    (tmp_path / 'leak_probe.py').write_text(PROBE, encoding='utf-8')
    code = ('import sys,pytest; sys.path.insert(0, sys.argv[1]); '
            'sys.exit(pytest.main(["-q","-s","-p","no:cacheprovider","-p","leak_probe",'
            '"--basetemp",sys.argv[3],sys.argv[2]]))')
    run = subprocess.run(
        [sys.executable, '-c', code, str(tmp_path), f'tests/{name}.py', str(tmp_path / 'bt')],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
    assert 'ENVIRONMENT-LEAK [] []' in run.stdout, run.stdout[-1500:]
