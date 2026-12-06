from pathlib import Path
root=Path(__file__).resolve().parents[2]
source=(root/'.codex/prompt31l10d-evidence/runtime-integration.py').read_text(encoding='utf-8')
source=source[:source.index('  if smoke:')]
source=source.replace("revoke=os.getenv('PLANNING_REVOKE_VERIFY')=='1'", 'revoke=True')
source=source.replace("  if output.exists():", "  output=OUT/'grant-revoked.json'\n  if output.exists():")
source+="if __name__=='__main__':asyncio.run(main())\n"
(Path(__file__).parent/'verify-grant-revoked.py').write_text(source,encoding='utf-8')
