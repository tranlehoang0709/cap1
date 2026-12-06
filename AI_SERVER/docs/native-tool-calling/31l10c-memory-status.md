# 31L.10C Memory Module Status

## Scope and acceptance

This milestone covers PA-04 Memory CREATE, SELECT, UPDATE, DELETE, consent, personalization, habit metadata and use of permitted Memory context. Functional PASS requires separate authenticated Xiaozhi/Gemma/Backend/MySQL-development evidence for CREATE, SELECT, UPDATE and DELETE, including user consent, owner isolation, receipt/readback, and no reuse after deletion.

Preference-specific behavior is now governed by [PA-04 Preference Rules — 31L.10C.6](../pa04-preference-business-rules.md): preferences support CREATE, READ, DELETE, and Personalization; the shared UPDATE path is retained for other categories but blocks a resolved preference.

## Existing implementation reused

- `Tool Registry` aliases: `memory_create_proposal`, `memory_query`, `memory_update_proposal`, and `memory_delete_proposal`.
- `native_tool_analysis` and `dispatch_recovered` bridge Native calls to the existing PA-04 voice and consent workflows.
- Existing `MemoryUnderstanding`, prohibited-content guard, memory dialogue, pending session state, verified lookup, target selection, append/replace mode, before/after readback, consent, confirmation proof, Backend boundary and ACK/readback remain authoritative.
- Backend reuses `personal_memories`, device authorization, consent fields, scoped compare-and-swap update/delete and readback. No database schema or endpoint changed.
- Existing personalization reader and habit metadata/context code are unchanged.

## Changes in this milestone

- Added Native registry contract tests in `tests/test_native_memory_crud_31l10c.py`.
- Required grounded content for CREATE; required target and new content for UPDATE; required target for DELETE.
- Native CREATE proposal maps to PA-04 `create` with `save_request` consent semantics; it does not execute a write.
- Restricted proposal category to supported PA-04 categories and reject unknown values at the bridge.
- No model, system prompt, intent router, STT/TTS/VAD, firmware, API, schema, credential or production authorization changes.

## Verification evidence

| Check | Result |
|---|---|
| Memory + Native + consent + personalization targeted suite (including new tests) | **288 passed** (`.venv-win`, 8.07 s) |
| Backend PA-04 selective update authorization/SQL tests | **28 passed** |
| Backend build (`npm.cmd run build`) | **PASS** |
| Changed Python registry `compileall` | **PASS** |
| Gemma `/health`, AI Server `/ready`, Backend `/health` | **200** read-only checks |
| Gateway `48081` | **Unavailable** |
| Memory runtime catalog request/raw Gemma selection | **Not captured** |
| CREATE / SELECT / UPDATE / DELETE functional device E2E | **Not established** |
| Database impact | No migration/schema change; no row mutation performed |

An additional broad run of legacy voice wrapper tests produced 37 failures because fixtures pass `audio_context=None` or a session without the current authenticated `key` binding; failures occur at input setup before Memory behavior. One representative failure is `AttributeError` at `audio_context.general_chat_admission`. These are not counted as passes and were not “fixed” by weakening session/context safety. The focused PA-04 and Native suite remains green.

## Runtime blocker

The existing development grant is for owner `9`, device `6`, and only scopes `event.create`, `event.update`, `event.delete`. It does not authorize Memory. Gateway `48081` is down. The available gateway launcher also configures public Funnel/WSS, and the existing isolated AI startup wrapper restricts POST traffic to Calendar operations and read-only control paths. I did not change this configuration, create a Memory grant, expose a Funnel, restart services, run a mutation, or speak confirmation for the user.

### 31L.10C.1 continuation

- Added exact development-only Memory grant names `memory.create`, `memory.query`, `memory.update`, and `memory.delete` to the isolated backend grant allowlist. The grant remains limited to the existing `127.0.0.1:43316/aiva_iot_test_31i2` database, configured owner/device, reconnect binding, and a maximum 24-hour expiry. General production device-delegation scopes and API routes are unchanged.
- Tightened the isolated AI wrapper so the existing Personal Memory read/create, update and delete endpoints require the corresponding exact grant, the configured owner, the authenticated device proof fields, and one active development session. Wildcards and missing sessions fail closed.
- Updated the development grant file for owner `9` / device `6` with the existing three Calendar scopes plus the four Memory scopes and a four-hour expiry. No production authorization was changed.
- Targeted Backend grant/PA-04/reconnect/device delegation tests: **48 passed**. Backend build: **PASS**.
- Isolated launcher authorization tests: **2 passed**.
- Targeted Memory/native/consent/personalization selection: **296 passed, 38 failed**. Thirty-seven failures reproduce the previously recorded legacy wrapper setup errors (`audio_context=None` or missing authenticated session key). One additional separate local-chat update follow-up test expects `DECLINED` but receives `PA04_HANDOFF_UNAVAILABLE`; it performs no write. This behavior remains failing and was not changed in this runtime-gating work.
- Current local listeners were observed on Gemma `8001`, Backend `43000`, AI `48002`, and Gateway `48081`; Gemma, Backend and AI health/readiness returned 200. A previous AI PID (`10364`) refused termination with Windows `Access denied`, including the elevated restart attempt. Therefore the grant file changed, but the active AI process did not reload the new grant or wrapper. Tailscale Funnel status was also inaccessible (`Access denied`); no Funnel, public endpoint, or credential was created or changed.
- The most recent saved runtime catalog for owner `9` / device `6` contains `memory_query` but not the three Memory mutation proposal tools. It predates the updated grant and confirms runtime Memory CRUD is currently **NOT_EXPOSED**. The revised catalog contract test passes with all four Memory tools plus conversation/clarification/unsupported choices when the scoped grant is active.
- Source-on-disk SHA-256: isolated AI wrapper `B0D60E3064B86E3E07AFDE96B8C99E9FCDEC89204608EA29895A519E3E4BCBA4`; loopback Gateway wrapper `BFA47D95D4D5D3EAD77DF8DE8561A19D289EE28CAED5A79433DB1EBA7DAC7B42`; Backend development grant validator `B781ABC3C87F25826387C99C78D354BD75CE4C6733E6715FBCE23BA20EF413E5`; development grant file `46FD5C8258C310F2A1A4EBB4FDFA50F552CAFCF6AEA4A4086DB9D96F78A1688F`. These are source/config hashes on disk; the running AI process source hash could not be confirmed.
- No database mutation was run, no user consent was simulated, and no new Xiaozhi acceptance session/capture was conducted.

Do not record a Memory runtime baseline or update project-wide `AGENTS.md` to claim acceptance until actual Gemma tool selection, authenticated device/session binding, the user's own consent, Backend mutation receipt and readback are captured for the required flows. Current status: **BLOCKED for Functional E2E; isolated authorization checks and build pass. Runtime reload and real Xiaozhi acceptance remain outstanding.**

### 31L.10C.6 preference rules and integration

- PA-04 preference rules and acceptance IDs are recorded in `docs/pa04-preference-business-rules.md`.
- A selected `preference` record cannot pass through generic `memory.update`; the workflow blocks it before mutation and explains exact DELETE followed by separate CREATE. The shared UPDATE tool/API remain in place for personal information and habits.
- The `memory.update_proposal` catalog description limits that shared action to supported non-preference categories. The delete proposal description directs a no-longer-liked preference to exact-target DELETE under existing confirmation.
- The existing 31L.10D integration runner verified two independent preference CREATEs, SELECT/Personalization, duplicate prevention, consent refusal with no write, DELETE of only one preference, preservation of the other, personalization exclusion after deletion, and cleanup DELETE of the remaining fixture. Both DELETEs had Backend receipts and MySQL readback. Evidence: `.codex/prompt31l10c3-evidence/memory-integration.json`, status `PASS_BACKEND_MYSQL_PREFERENCE_INTEGRATION`.
- The runner used the existing isolated Backend launcher values for the trusted proof issuer and service authentication in its child process only. No persistent environment, credential, endpoint, schema, or service was changed or restarted.
- Targeted tests cover independent/deduplicated preference keys, blocking preference UPDATE, exact single-item DELETE scope, deleted-preference exclusion in Personalization, and tool-catalog guidance. See the acceptance matrix in the PA-04 rules document.
- Database schema remains 37 tables. No ranking, intensity, favorite-preference, or change-history behavior was added.
- Status: **PASS_INTEGRATION** for automated development fixtures; **XIAOZHI_E2E_PENDING**. This evidence does not claim a device/Gemma E2E pass.

### 31L.10C.2 runtime audit

- User-provided PIDs were checked against locally visible process records: Gemma `19760`, Backend `2040`, MySQL `20128`, AI Server `19192`, Gateway `4764`. Backend and AI process start times are `2026-12-06 01:56` local; health checks passed on Gemma, Backend and AI. No process was restarted.
- The AI wrapper (`start_isolated.py`), registry, Backend adapter, and development grant file modification times precede AI PID `19192` startup. Backend startup source (`start-backend.cjs`) constructs `ISOLATED_CALENDAR_CREATE_GRANTS` from the same development config when no inherited grant is supplied; Backend log confirms PID `2040` started successfully. The config/session snapshot contains `memory.create/query/update/delete`, expires `2026-12-05T22:44:55Z` (still active at audit time), and also retains the existing Calendar scopes and `planning.commit`.
- Runtime catalog/session files last updated `2026-12-05 19:54 UTC` identify owner `9`, device `6`, and contain `memory_query`, all three Memory proposal tools, `conversation_reply`, `clarification_request`, and `unsupported_request`. The server creates this metadata from its authenticated device session. This confirms handshake binding and Gemma request catalog contents; it does not prove Gemma selected each tool.
- The capture pointer belongs to PID `19192`, but its capture window is one hour from `18:56 UTC` startup and had elapsed by this audit. The target lives under the user-local AppData directory, outside the workspace access boundary; its directory could not be inspected from this process. No fresh continuous capture was created.
- `PA04_HANDOFF_UNAVAILABLE` remains one failing test in the separate `/local/chat` personalization handoff (`test_personalization_group3.py::test_local_chat_update_followup_uses_session_pending_without_execution`). The Xiaozhi runtime uses the voice transcript workflow and does not call this Local Chat handoff path; no evidence shows this test failure blocks the device Memory workflow. It remains documented as a failing text-personalization test, not waived as PASS.

Current continuation status: **NOT READY_FOR_DEVICE_TEST** because the continuous capture window has elapsed and the protected capture target cannot be verified. Do not restart the source-current AI process under the user's no-restart condition. No Gemma CRUD selection sequence or memory mutation was run; no user consent was simulated. Functional E2E remains **BLOCKED**.

### 31L.10C.2 authorized restart attempt

- The user explicitly authorized one AI Server development restart and superseded the previous no-restart condition.
- Confirmed the existing AI PID `19192` was a Python process and attempted to stop only that process after checking its ownership of port `48002`. Both `Stop-Process -Force` and `taskkill /PID 19192 /F` returned Windows `Access is denied`.
- Did not start a second process and did not restart Backend, MySQL, Gemma, or Gateway.
- Prepared `../.codex/prompt31l9b2-evidence/start-memory-capture.py`, a one-time wrapper around the existing isolated AI launcher and `configure_capture(root=...)` hook. It writes capture into the workspace and runs a harmless synthetic file-write preflight separate from the device capture. Python syntax check passed. It has not been run because the existing AI process could not be stopped.
- Grant remains development-scoped for owner `9`/device `6` and was active at the time of the restart attempt. No configuration, endpoint, credential, or database was changed.
- Current status remains **BLOCKED / NOT READY_FOR_DEVICE_TEST** until an Administrator process can stop PID `19192`; then run the prepared capture wrapper exactly once, verify the new PID/capture/catalog, and only then begin the user's single CRUD acceptance sequence.
