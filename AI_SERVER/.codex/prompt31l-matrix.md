# Prompt 31L — acceptance evidence

No production data, schema, firmware, model or running service configuration changed.
Fixture: Backend 127.0.0.1:43000; MySQL 127.0.0.1:43316; aiva_iot_test_31i2 (37 tables).

| ID | Requirement | Status | Evidence / limitation |
|---|---|---|---|
| L01 | Voice CREATE with consent and readback | PASS_TEST | integration-paced.log; actual dispatcher + Backend + isolated MySQL |
| L02 | Reject proposal, repeated confirmation, duplicate content | PASS_TEST | integration-paced.log; no additional active record |
| L03 | Name, residence, preferences, habits, individual habit and summary queries | PASS_TEST | test_memory_acceptance_31l.py; integration-paced.log |
| L04 | Missing information does not invent stored facts | PASS_TEST | Backend reads after deletion |
| L05 | Memory read preserves Calendar draft | PASS_TEST | real dispatcher and unit assertion on unchanged draft |
| L06 | Session/device/owner changes during read | PASS_TEST | binding-change tests; cross-owner Backend delete denied |
| L07 | Saved Memory UPDATE through Xiaozhi dispatcher | BLOCKED | live_local.dispatch_recovered rejects PA-04 UPDATE/DELETE; context allows only memory.create; BackendScheduleAdapter has no memory.query binding |
| L08 | Saved Memory DELETE / category deletion through Xiaozhi | BLOCKED | same voice bridge; no authorization checks bypassed |
| L09 | Backend Website UPDATE/DELETE | PASS_TEST | existing authenticated APIs, fixture ID/readback and cross-owner denial; does not prove voice workflow |
| L10 | Planning wake/sleep input from stored consented habits | PASS_TEST | existing _memory reader; unique clock only; ambiguity yields None |
| L11 | Updated/deleted facts in personalization input | PASS_TEST | integration-paced.log; preferences and daily times reread after mutation |
| L12 | Actual personalized generated answers on Xiaozhi | NOT TESTED | no new firmware conversation or inference used |
| L13 | Full Memory regression gate | BLOCKED | 38 pre-existing failures also present before edits; see baseline and regression logs |
| L14 | Deployment | NOT TESTED | AI_SERVER restart requires user approval; source not deployed |

Baseline: 36 FSM failures comprise 31 calls with AudioContext=None, 3 confirmation expectation mismatches, 2 pending assertions.
Two other baseline failures: old Session fixture lacks key; personalized local-chat handoff expects DECLINED but receives PA04_HANDOFF_UNAVAILABLE.
The five confirmation/pending mismatches and personalization handoff remain unresolved baseline issues, not declared harmless fixture failures.

Reuse: voice_memory.handle_voice_memory, _read_voice_memory, _read_semantic_memory; existing DialogueManager/MemoryWorkflow consent and write receipt;
PlanningContextReader._memory/_time; existing Website APIs and selective mutation tests.

For complete voice UPDATE/DELETE, finish the existing MemoryWorkflow adapter's authorized lookup (ID, exact type/content/revision),
selection, device-bound confirmation proof, dispatch/readback and non-replay handling. Do not enable unavailable tools or map guessed IDs.
No separate Memory engine is proposed.
