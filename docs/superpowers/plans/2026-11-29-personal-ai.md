# Xiaozhi Personal AI implementation ledger

Goal: implement approved D01–D11 locally without Git, production DB writes or flashing.

Architecture: retain Opus/Whisper/Ollama/Piper; per-request device proof is verified by Backend. Personal operations use an allowlist, transactions and durable request IDs. Device identity never comes from a caller-supplied user ID. Missing Backend permits only generic conversation with a fresh context.

- [ ] Backend proof-scoped profile/history/memory/read contracts and test-only reversible schema.
- [ ] N16R8 personal dialogue adapter: consent, privacy, restoration, bounded retrieval and outage isolation.
- [ ] Firmware NVS preservation, provisioned proof and bounded single reconnect.
- [ ] Unit/integration/security tests, Backend typecheck and firmware build.
- [ ] Record actual results and blockers; no hardware or production-DB PASS without evidence.

Ruling: user approved implementation and tests, so proceed inline without further design gates. Existing local workspace is authorized; no worktree or Git commands. No secrets are created. Real credential provisioning, stable endpoint activation, production migration and physical validation remain blocked pending environment/operator actions.
