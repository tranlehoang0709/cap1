# Prompt 31L.1 ? verification and deployment gate

Production +257/-34; tests +99/-5. No schema or production data changes.

| File | Added | Removed |
|---|---:|---:|
| BE/test/ownership.spec.ts | 1 | 1 |
| BE/src/modules/devices/memory-confirmation.service.ts | 2 | 0 |
| BE/src/modules/devices/memory-update-confirmation.ts | 2 | 0 |
| BE/src/modules/devices/ownership.repository.ts | 19 | 6 |
| BE/src/modules/devices/ownership.service.ts | 4 | 0 |
| BE/src/modules/devices/dto/memory-update.dto.ts | 13 | 3 |
| AI_SERVER/tests/test_memory_tool_contracts.py | 4 | 4 |
| AI_SERVER/app/personal_assistant/backend_schedule.py | 56 | 4 |
| AI_SERVER/app/personal_assistant/dialogue.py | 39 | 4 |
| AI_SERVER/app/personal_assistant/memory_contracts.py | 1 | 0 |
| AI_SERVER/app/personal_assistant/memory_workflow.py | 15 | 3 |
| AI_SERVER/app/personal_assistant/tool_boundary.py | 3 | 2 |
| AI_SERVER/app/personal_assistant/tool_contracts.py | 4 | 0 |
| AI_SERVER/app/personal_assistant/tool_registry.py | 2 | 2 |
| AI_SERVER/app/services/live_local.py | 46 | 9 |
| AI_SERVER/app/services/memory_confirmation.py | 2 | 0 |
| AI_SERVER/app/services/voice_memory.py | 49 | 1 |
| AI_SERVER/tests/test_memory_crud_31l1.py | 46 | 0 |
| BE/test/memory-voice-31l1.spec.ts | 48 | 0 |

## Evidence
- regression.log: 414 passed, same 38 baseline failures, zero new failure names.
- backend-tests.log: 83 passed; build.log: nest build succeeded.
- integration-final.log: actual dispatcher, Backend 43000 and isolated MySQL 43316.
- selection.log: context delete and ambiguous choice.
- safety.log: owner/device/session denial, deleted context and UNKNOWN no replay.

## Runtime deployment is blocked pending approval
Backend changed: device memory read now supplies ID/updated_at; selective mutations verify snapshot and optional expiry; habit metadata is replaced with updated content.
No production restart performed. Backend VOICE_MUTATION_SECRET and AI_SERVER_MEMORY_CONFIRMATION_SECRET must match via launch environment, never a Website credential.
Existing 38 baseline failures remain; 31 None AudioContext fixtures, one Session fixture without key, plus confirmation/pending/handoff assertions. They do not qualify as a green full suite.
Xiaozhi runtime acceptance is NOT TESTED for this source. No READY claim until deployment, readiness and handshake.
