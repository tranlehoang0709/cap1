# AIVA-IoT Single-Agent Development

## Native Tool Calling — reuse verified mechanisms

- Reuse the existing Provider, LLMRunner, Tool Registry, Semantic Bridge and domain workflows. Do not create parallel tool routers or execution engines.
- Consult `AI_SERVER/docs/native-tool-calling/verified-baselines.json` before changing tool serialization, schemas or request parameters. Preserve recorded requests, raw calls and validation evidence; forced selection and injected calls are not automatic Native E2E passes.
- Preserve General Chat and Conversation Profile. Keep experimental conversation recovery disabled for acceptance unless separately verified and explicitly enabled.
- Tool calls prepare proposals; only authenticated user confirmation bound to pending/revision permits execution. Report success only from verified Backend receipt/readback. Assistant history is not execution evidence.
- Keep scoped authorization, idempotency and resource isolation. Single-agent requests override delegation defaults for that task.
- Native replay discipline (31L.10A.8): `create_9` in the verified baseline contains a real auto-selected Calendar CREATE call, but proves selection/validation only, not mutation or reliability across utterances. Reuse the shared Provider/Runner/Registry/Bridge for every domain.
- Build `LLMRequest.system_prompt` from the Backend profile through `local_voice_prompt`; never feed an already serialized wire system message back into the Provider. The Provider owns its language/time additions. Pin trusted reference time only in offline golden-request tests.
- Keep wire parity and recorded SSE replay tests separate from live selection, proposal, user confirmation, execution and receipt/readback acceptance. Current regression: `AI_SERVER/tests/test_native_proven_request_31l10a8.py`. Technical method: `AI_SERVER/docs/native-tool-calling/verified-method.json`.
- Required profile (31L.10A.11) is opt-in: `auto` remains the shared default; only string choices `auto`/`required` are supported, never named-function objects. Do not enable a development required profile before live functional checks pass.
- Reuse Registry conversation/clarification/unsupported choices for required decisions, with no Backend authority. Business calls still use the same validator, workflow and real user confirmation. Terminal Server results avoid a mandatory second inference.
- Required Calendar CREATE uses the proven sparse native arguments; Server normalizes time from original user evidence. Context after a clarification may reuse authenticated user words, never assistant promises or fabricated execution history.
- Required Native Calendar CREATE has a real device E2E baseline in `AI_SERVER/docs/native-tool-calling/required-runtime-baseline.json` (event 90: user confirmation, committed receipt and readback). Reuse this shared transport/grounding/proposal/execution mechanism for other domains; verify each workflow separately. This baseline grants no additional permissions and does not resolve the three text-only safety xfails.
- Planning reuses the same transport and existing PlanningEngine/saved-plan workflows; see `AI_SERVER/docs/native-tool-calling/planning-runtime-baseline.json`. D.1 fixture CRUD is PASS_INTEGRATION; D.2 records real Gemma-to-Backend/MySQL fixture execution per case, including failures. Neither is device E2E. Native dates are user quotes; reuse Calendar normalization, user-only clarification evidence and verified target/scope/count normalization. Keep DATE columns literal and timestamp plan bounds `[start_at,target_end_at)`. Preserve identity/progress, explicit overlap consent, confirmation, receipt and local-date/session readback. Grants remain finite and must be revoked after integration; no additional permissions follow from this baseline.

## Single-agent development - official decision 31L.10D.1

Use one Codex agent for analysis, implementation, test design, test execution, review and acceptance. The current agent may edit application code directly. Do not require Manager/Coder/Tester delegation or stop implementation because those roles are not separated. This decision applies to subsequent milestones.

- Read the original request, approved business rules, relevant documentation and existing implementations before editing.
- Define acceptance criteria; test the first proven failure before fixing it. Reuse working workflows and preserve existing changes.
- Run mandatory acceptance tests, the application build and relevant regressions. Report missing evidence and confirmed failures honestly; do not change criteria to obtain PASS.
- Distinguish PASS_TEST, PASS_INTEGRATION, PASS_GEMMA_RUNTIME and device E2E. Never accept an assistant statement, proposal or agent claim as mutation evidence.
- Use only authorized isolated test databases. Preserve the 37-table schema, production data, authentication, owner/device/session isolation, confirmation and idempotency.
- Do not change environment configuration or running services outside explicit authorization. Do not commit, merge, push or reset Git automatically.
- Report modified files, API/database impact, actual test evidence, remaining risks and PASS/FAIL/BLOCKED status.

# AIVA-IoT Reuse-First Development Policy

## Core principle

Always prioritize existing working functions, algorithms, services and workflows when features share the same processing logic.

Follow this priority order:

1. Reuse existing working implementations.
2. Extend existing implementations while preserving compatibility.
3. Extract common logic into shared components.
4. Create new implementations only when technically necessary.

Prefer implementations verified in actual runtime environments. Do not rewrite working functionality without justification.

## Mandatory workflow

Before implementing or fixing a feature:

1. Inspect existing implementations and similar business workflows.
2. Identify reusable components and processing logic.
3. Compare working and failing execution flows.
4. Fix the first proven failure using existing working logic whenever possible.
5. Implement only missing or business-specific logic.
6. Verify affected functionality and necessary regressions.

## Shared processing logic

Reuse common implementations for:

- Intent recognition and semantic analysis.
- CRUD operations and target resolution.
- Confirmation, rejection and cancellation.
- Pending actions and workflow dispatch.
- Session management and reconnect.
- Authentication and authorization.
- Existing algorithms and utilities.
- Backend execution and persistence verification.
- Error handling, STT and TTS.

Maintain one authoritative implementation for each shared logic.

Preserve business-specific rules, validation and data models. Do not duplicate code or introduce unnecessary abstraction layers.

## Product delivery priority

- Prioritize implementation, defect resolution and working product delivery.
- Group related features that share processing logic.
- Preserve existing working functionality.
- Reuse existing tests and fixtures.
- Run mandatory acceptance tests and relevant regressions only.
- Avoid redundant testing and unrelated research.
- Do not impose arbitrary session time limits.
- Do not stop at analysis when implementation remains possible.

Never report successful business execution without actual execution evidence.

## Agent responsibilities

The single agent identifies reusable components, implements only necessary changes and verifies affected functionality and relevant regressions with recorded evidence.

## Final report

Include:

- Existing components reused or extended.
- New implementations and technical justification.
- Duplicate logic removed.
- Runtime verification results.
- Remaining risks and blockers.

**REUSE FIRST. EXTEND SECOND. CREATE NEW ONLY WHEN NECESSARY.**

**ONE SHARED LOGIC. ONE AUTHORITATIVE IMPLEMENTATION.**

**PRODUCT DELIVERY FIRST.**
