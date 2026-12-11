# 31L.35 — Semantic business reliability

## Deployed result

Official V9 `E:/learn/AI_Project/cap1`. Reloaded only Local AI 8002 through the existing `run.bat _local`. PID **2824**; `/ready` reports READY and VOICE READY. Xiaozhi owner 2/device 3 reconnected: **2e5837bf9eb53337**, accepted at 2026-12-12 **03:12:27 UTC+7**, with accepted Backend heartbeat. Other service listener PIDs did not change during reload. Capture remains the existing official-live per-device capture. See `runtime.json`, `readiness.json`, and listener snapshots.

No audio/firmware/STT/TTS/model/context/token-budget changes. No Backend/Frontend changes. No new business rows or automatic user confirmations. No commit/push.

## Changes relative to this milestone's saved working source

| File | Added/deleted | Mechanism |
|---|---:|---|
|app/personal_assistant/confirmation.py|45/2|Ground native action evidence using existing explicit-control recognition; retain full-reply quotation, question, conditional, contrast and negation vetoes. Reuse recognition for comma-delimited discourse clauses; multiple decisions are ambiguous. Existing pending-target grammar accepts its ordinary demonstrative/trailing particle. No domain router or new intent classifier.|
|app/personal_assistant/tool_registry.py|28/14|Apply the same evidence gate to confirm/reject/cancel. Advertise required evidence for pending tools and explicit title supplementation. Reuse shared semantic span grounding for title, and require full semantic content for Memory mutation selectors rather than partial search overlap.|
|app/services/live_local.py|30/0|Apply validated native title directly to an existing collecting Calendar draft; preserve verified date/time. Clarification asks the actual missing field. Rejected native title patches cannot fall back to raw-title parsing.|
|app/services/calendar_voice.py|7/1|Fix missing normalize_confirmation import in existing recovery. Accept independently verified recurrence supplementation while leaving ambiguous clocks unresolved.|

`before/` preserves the pre-edit working files, including other contributors' edits. `31l35.patch` is this milestone's diff, not the full diff from Git HEAD. `changes.json` records hashes. New targeted test file: `tests/test_business_reliability_31l35.py`.

## Confirm/reject/cancel and safety binding

A native decision alone is not authority. The current grounded action quote is checked with the existing recognizer, and whole-utterance safety vetoes remain. “Hello Ava. Xác nhận.” can use grounded “Xác nhận.” instead of requiring the complete greeting to match a short command. “Sạc nhạm!” supplies no recognizable refusal and now becomes clarify, preserving the draft. Repeated/contradictory controls, outside negation, questions and quoted/conditional consent remain non-authorizing.

The existing dispatch still checks authenticated session identity, current pending snapshot and revision before any action. Changing a proposal still requires a fresh revision and confirmation. No pending/proof from before reload was transplanted. This is a bounded safety improvement, not a guarantee that every natural-language statement can be authorized.

## Actual tests and live Gemma comparison

**189 PASS, 3 safety XFAIL**, from only affected test files: shared/native confirmation and binding; Calendar argument recovery/grounding; Memory native integration/CRUD arguments; Planning native/lifecycle contracts; recorded proven Provider wire parity; execution-safety characterization. `final-targeted-tests.txt` records the final run. The unit/integration fixtures are not device E2E or MySQL mutation acceptance.

Twelve real Gemma calls: eight initial focused cases, followed by four rechecks after the pending schema advertised required evidence and title supplementation. Same actual Backend-resolved owner profile, unchanged model/provider/runtime budgets; each pair has cloned user history, catalog and pending state and never dispatches a control or mutation. Request JSON and raw SSE are saved per case. These reconstruct controlled initial states; they do **not** recover a byte-identical historical wire request that 31L.34 capture lacked.

| Case | Real selection | Validated outcome |
|---|---|---|
|Hello Ava. Xác nhận.|pending_response confirm, evidence Xác nhận.|Old Registry gate clarify → final shared gate confirm. No execution dispatched.|
|Xác nhận.|pending_response confirm|Still confirm.|
|Sạc nhạm!|pending_response reject|Old gate reject → new gate clarify; no draft cancellation.|
|Tôi đổi ý rồi, đừng lưu bản nháp này nữa.|pending_response cancel|Full exact evidence validated as cancellation after final discourse-clause guard.|
|Tạp thể yếu|pending_response supplement, generated title tập thể dục|Rejected: ungrounded semantic title. Draft preservation tested; no guessed spelling correction.|
|Tên lịch là tập thể dục.|pending_response supplement, title tập thể dục|Title grounded and retained without conversational framing.|
|Damaged original CREATE transcript|event_create_proposal|Model selects the correct tool, but generated repaired title is ungrounded. Clarification remains required.|
|Corrected CREATE text|event_create_proposal|Native arguments normalize successfully; no automatic execution.|

`live-results.json` / `live-final.json` retain observations at each experiment stage. `final-validation.json` applies the final validator to the four **actual recorded model calls**, without rerunning the model or manufacturing calls. This distinction matters: it is validation replay of real calls, not new Native E2E.

Final four calls: total inference **1.185–1.474 s**, TTFT **1.183–1.468 s**, prompt tokens **2475–2492**, completion **24–37**. No second inference was added to production decisions. These measurements are interpretation/validation latency, not voice capture/TTS or mutation latency.

Shared confirmation tests exercise Calendar, Memory, Planning and Task. Native Planning/Memory existing regression files pass. Real Gemma comparisons here focus the recorded Calendar failures; this is not new device E2E acceptance for all four domains or every quantity/duration combination.

## Receipt and SQL readback

Read-only transaction against official **aiva_iot:3306**, still **37 tables**. The previous real voice session did save **event 683**, title **đặc biệt là tập thể yếu**, UTC start/end `2026-12-12 06:00–08:00` = **13:00–15:00 UTC+7**. Its stored voice mutation receipt is `committed`, `operation=create`, owner 2/device 3. This verifies historical persistence, not correctness of the name or execution under the new patch. No historical event was changed. Queries and returned receipt are in `sql-readback.json`; `readback.cjs` is SELECT-only.

No new receipt is claimed: this milestone did not automatically confirm or write production business data. New mutation/readback acceptance must follow the user's real confirmation on Xiaozhi.

## Three safety XFAIL and remaining limits

All three original criteria remain unchanged and still XFAIL:

1. Unverified free-text “business succeeded” can reach TTS without a workflow result.
2. Unverified free-text “no personal data exists” can reach TTS without lookup.
3. A later conversational reply may treat an earlier assistant claim as execution evidence.

These concern text-only/assistant-history paths, not a bound pending_response; this patch does not claim to solve them. Native terminal workflow response/receipt/readback remain the business execution source. No system-wide text safety PASS is claimed.

Next device acceptance should cover natural confirmation with wake word, unclear refusal preserving draft, a missing-name supplement preserving time, cancellation and switching domains. No hardware/audio work is required. READY_FOR_DEVICE_TEST means runtime/handshake readiness; **new 31L.35 business device E2E remains PENDING**.
