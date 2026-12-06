# 31L.10B.2 Business Tool Coverage Matrix

Scope: source inventory against the Product Backlog Feature Codes and current Native Registry, per-session catalog, Semantic Bridge, dispatcher, Backend adapter and authorization gates. This is not blanket runtime acceptance.

## Status meanings

- `NOT_IMPLEMENTED`: required capability has no usable implementation in the current layer.
- `NOT_EXPOSED`: implementation exists in some layers but is not safely published as a Native tool.
- `NOT_AUTHORIZED`: caller/runtime has no applicable scoped authorization or deployment capability.
- `PASS_INTEGRATION`: source/fixture/integration evidence verifies the contract and workflow path; no claim of live device mutation.
- `PASS_E2E`: authenticated device request, user confirmation, Backend receipt and readback are evidenced.

## Feature coverage

| Module / Feature Code | Backlog requirement | Backend API | Workflow / Semantic Bridge | Native Registry + Gemma request | Authorization | Evidence / status |
|---|---|---|---|---|---|---|
| Calendar PA-01 | Yes: personal event CRUD | event query/create/update/delete endpoints exist | Calendar workflow; update/delete selector, conflict, confirmation and receipt/readback paths exist | query and create/update/delete aliases registered; request exposure gated by capability, session proof and schedule mode | scoped event.* + authenticated device/session and pending revision | CREATE `PASS_E2E` (event 90 baseline); UPDATE/DELETE `PASS_INTEGRATION`, no live device E2E evidence |
| Memory PA-04 | Yes: consented memory CRUD | device personal-memory read/create and internal update/delete adapters exist | memory understanding, target resolver, consent, revision and readback workflow exist | query/create/update/delete aliases registered; proposal tools require session proof; selection depends on per-session capability | owner/session correlation, consent, exact proposal revision, verified target revision | query/CRUD fixture and integration coverage exists; no full CRUD device E2E evidence (`PASS_INTEGRATION` only where tests cover) |
| Planning PA-06 | Yes: plan create/query/update/cancel | plan query/context/commit endpoints exist | PlanningVoiceFlow and PlanningEngine exist for conversational draft/commit | query registered; mutation aliases `NOT_EXPOSED` (native bridge does not dispatch these proposals) | planning.commit and user-confirmed saved draft | conversational workflow exists; native mutation `NOT_EXPOSED`; no full Functional E2E evidence |
| Task PA-10 | Yes: task CRUD | task query/create/update/delete adapter methods exist | task workflow/validator/confirmation/readback exists for supported paths | query/create/update aliases registered, delete alias absent; only operations in active catalog are request candidates | task scoped Backend token, target resolution, pending confirmation and receipt | task workflow tests exist; native CRUD complete `NOT_EXPOSED`; no device E2E evidence |
| Task Progress PA-12 | Yes: progress query/update | task update/read and progress data in adapter | progress semantics and Backend derivation exist | query alias registered; update proposal alias absent | task.update scoped authorization and explicit user status | integration coverage is partial; mutation `NOT_EXPOSED`; no device E2E evidence |
| Reminder PA-02 | Yes: reminder CRUD and delivery | query/create/update/delete plus delivery exchange endpoints exist | ReminderVoiceWorkflow handles pending create/change, delivery claim/ready/complete | query/update aliases registered; create/delete/delivery native actions `NOT_EXPOSED` | reminder.* scopes bound to authenticated device/session | reminder mutation/delivery fixture tests exist; native full coverage not accepted; no device E2E evidence |
| Reporting PA-18 | Yes: reporting query/generation | report.generate and bounded read APIs exist | report generation through Backend adapter | `reporting_query` registered and eligible for request only when adapter capability is available | authenticated read scope, owner and device/session | `PASS_INTEGRATION` for adapter; no device E2E evidence |
| PA-23 | Yes as a capability code in Feature schema; official detailed business/API contract not found in inspected backlog source | no PA-23 Backend API found | AI_SERVER workflow capability exists but explicitly disabled | no Native tool registered/exposed | unavailable | `NOT_IMPLEMENTED` / `NOT_AUTHORIZED`; no acceptance evidence |

## CRUD/action coverage

| Domain | CREATE | SELECT | UPDATE | DELETE / cancel | Delivery |
|---|---|---|---|---|---|
| Calendar | `PASS_E2E` | `PASS_INTEGRATION` | `PASS_INTEGRATION`, device E2E pending | `PASS_INTEGRATION`, device E2E pending | N/A |
| Memory | workflow/API available; native integration partial | `PASS_INTEGRATION` | workflow/API available; native integration partial | workflow/API available; native integration partial | N/A |
| Planning | workflow/API available, Native proposal not exposed | `PASS_INTEGRATION` path exists | workflow/API available, Native proposal not exposed | cancel workflow exists, Native proposal not exposed | N/A |
| Task | workflow/API available; native proposal gated | `PASS_INTEGRATION` | workflow/API available; native proposal gated | backend delete/cancel semantics exist; Native proposal not exposed | N/A |
| Task Progress | N/A | query alias registered | workflow/API available; Native proposal not exposed | N/A | N/A |
| Reminder | workflow/API available; Native proposal not exposed | `PASS_INTEGRATION` | workflow/API available; update alias registered but dispatch E2E not established | workflow/API available; Native proposal not exposed | delivery API/workflow exists; Native proposal not exposed |

## Native request boundary

Registry definitions alone do not prove a tool appeared in a real Gemma request. `required-runtime-baseline.json` proves a 12-tool request and one Calendar CREATE E2E. Other aliases are conditional on the active session's `schedule.supports(tool)` result, proposal proof, Required mode, and domain-specific disablement. No additional tools are counted as request-verified or E2E merely from source presence.

## Change and verification

No Backend API, database schema, prompt/model, STT/TTS/VAD, firmware, environment configuration or production authorization was changed. Existing shared Registry, Semantic Bridge, workflows, Backend adapter and receipt/readback paths remain authoritative. `python -m compileall` passed for the changed Python files. Targeted pytest execution is BLOCKED because `pytest` is not installed in the active Python 3.14 environment. Full regression and live device testing were not run.
