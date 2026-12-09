from pathlib import Path


def test_existing_launcher_only_reads_funnel_configuration():
    source = Path('scripts/start-native-dev.ps1').read_text(encoding='utf-8')
    assert 'funnel --bg' not in source
    assert 'funnel status --json' in source


def test_backend_entrypoint_is_absolute_for_process_provenance():
    source = Path('.codex/prompt31l9b2a-evidence/start-backend.cjs').read_text(encoding='utf-8')
    assert "path.join(be,'src/main.ts')" in source


def test_development_frontend_targets_only_isolated_backend():
    source = Path('scripts/start-native-dev.ps1').read_text(encoding='utf-8')
    assert "$env:AIVA_BACKEND_URL='http://127.0.0.1:43000'" in source
    assert "'frontend/next-app'" in source


def test_next_worker_requires_the_expected_v7_parent_entrypoint():
    source = Path('scripts/start-native-dev.ps1').read_text(encoding='utf-8')
    assert '$Port -eq 3100' in source
    assert 'ParentProcessId' in source


def test_run_bat_defaults_to_the_isolated_development_stack():
    source = Path('../run.bat').read_text(encoding='utf-8')
    assert 'if not defined ACTION set "ACTION=native-start"' in source
    assert 'if /I "%ACTION%"=="start" goto start_native' in source
