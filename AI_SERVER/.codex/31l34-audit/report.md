# 31L.34 — Business Understanding Audit

Source: V9 cap1. Audit only; no application/configuration changes, service actions, model requests, confirmation execution or business writes. Evidence: `evidence.json`. `compare.py` reads existing capture/WAV and invokes production pure validation functions; its synthetic calls are NOT native runtime or E2E evidence.

## Actual latest captured conversation

Session `bbf563707d9b3843`, 2026-12-11, Asia/Ho_Chi_Minh (UTC+7). No newer business turn appears in the capture inspected. Ten whole-turn WAVs exist; metadata and SHA256 recorded. This does not establish phonetic ground truth or prove what the user intended to say.

| Local time | Turn | Verbatim STT | Path / actual call | Result / first observed break |
|---|---|---|---|---|
|23:13:21|ec08afa6ad59359d|Tạo lịch tập thể dục ngày mai 1 giờ chiều đến 3 giờ chiều.|Direct Calendar|Parsed title tập thể dục; 2026-12-12 13:00–15:00; IDLE → WAITING_CONFIRMATION. Proposal only.|
|23:13:46|62ec7d716f3af790|Hello, Aiba. Sát nhận.|Required pending_response: evidence=Sát nhận.; kind=confirm|Validator accepted call shape but changed disposition to clarify. Pending retained.|
|23:14:04|4f999e2cef6bbe66|Hello Ava. Xác nhận.|Required pending_response: evidence=Xác nhận.; kind=confirm|Same clarify conversion even with correct confirmation phrase. No execution.|
|23:14:15|c7e38a00c5bb0d75|Sạc nhạm!|Required pending_response: evidence=Sạc nhạm!; kind=reject|Validator retained reject; Server cancelled draft. Dangerous ambiguity: no independent evidence user intended refusal; do not claim correct rejection.|
|23:14:37|a16a1a022187441a|Tạo nên tập hay dục ngày mai từ 1h chiều đến 3h chiều.|Required event_create_proposal: period_text=ngày mai; query=tập thể dục; title=Tập thể dục|Grounding cannot verify generated title against damaged transcript; asks “Bạn muốn đặt tên lịch là gì?”. Preserves date/time in COLLECTING_INFO.|
|23:14:48|e92e8991c1893830|Tạp thể yếu|Required pending_response: kind=clarify|Does not supplement missing title. Asks generic confirm/edit/cancel rather than the specific missing name.|
|23:15:04|b755cdc3548ece60|Ok|Direct Calendar|Still missing title; remains COLLECTING_INFO. Correctly does not execute incomplete draft.|
|23:15:15|c9522dea7ea77690|đặc biệt là tập thể yếu.|Required event_create_proposal: period_text=ngày mai; query=tập thể yếu; title=tập thể yếu|Workflow reparses follow-up and proposes title “đặc biệt là tập thể yếu” rather than tool title. Prior 13:00–15:00 preserved. Boundary between semantic title and parser title differs.|
|23:15:30|3fca7d1db057be45|Ok|Direct confirmation|Server says “Đã lưu lịch. Bạn có muốn tôi nhắc trước 10 phút không?”. Capture alone is insufficient to certify receipt/SQL; not classified E2E PASS here.|
|23:15:41|df3e500d7e81d31c|OK|Direct Reminder confirmation|Server says “Đã đặt nhắc nhở.”; not independent SQL evidence.|

All ten playback ACKs completed; mic frame counts match decoded PCM equivalents. These transport facts do not validate STT wording, semantic decisions or business execution. Existing manual mic acceptance remains unchanged.

## Confirmed source causes

1. **Semantic confirmation is still gated by a full-utterance lexical decision.** `app/personal_assistant/tool_registry.py:491` converts native confirm to clarify whenever `classify_confirmation(request.transcript)` is OTHER, regardless of the correctly grounded short evidence. `confirmation.py:110` normalization removes greeting tokens but not the assistant name following them. Thus “Hello Ava. Xác nhận.” remains outside the short-form recognizer. Reproduced with production validator, no Backend invocation. This is not failure to emit a native call.
2. **Asymmetry for uncertain refusal.** Same function applies the extra OTHER gate to confirm, not reject/cancel. Actual “Sạc nhạm!” + model reject therefore cancels a real draft, whereas a correct confirmation phrase with greeting cannot confirm. Shape validation accepted is not semantic correctness. Do not solve this by removing the write-safety gate; preserve uncertainty handling and valid user authorization.
3. **Grounding protects against an unsupported repaired title, but recovery needs precise supplementation.** `semantic_roles.py:11` permits an approximate title only under tightly bounded unique matching. Pure comparison: title “tập thể dục” against “Tạo nên tập hay dục...” rejects; against “Tạo lịch tập thể dục...” accepts. `live_local.py:2490` uses existing unconfirmed-create recovery after grounding failure. Actual subsequent native `clarify` does not supply missing title; Calendar supplement handling is only for correct/supplement (`live_local.py:1308`, `calendar_voice.py:3166`). Do not loosen grounding to guess a proper event name.
4. **Parser/semantic title reconciliation.** Actual native call provides “tập thể yếu”, but workflow proposal contains the complete follow-up “đặc biệt là tập thể yếu”. Production Calendar parser is `calendar_voice.py:3592`; native dispatcher returns to existing handler (`live_local.py:2381`). The trace proves the value changes across this boundary; exact assignment and intended name require a narrower follow-up trace before changing it. Neither assistant wording nor generated title is authoritative evidence.

## Text comparisons actually performed

Same pure function and fixed synthetic snapshot, no pending/proof/Backend authority:

| Input / tool decision fixture | Production validation |
|---|---|
|Hello, Aiba. Sát nhận. / confirm|clarify|
|Hello Ava. Xác nhận. / confirm|clarify|
|Xác nhận. / confirm|confirm|
|Sạc nhạm! / reject|reject|
|Hủy / cancel|cancel|

These are boundary reproductions, NOT tests that Gemma selected the fixture call. Actual Gemma selection is established only by recorded `native.call` rows above.

## Prompt, schema, context and coverage limits

Current prompt builder `live_local.py:139` appends voice/identity/native-tool policies; `tool_registry.py:237` filters catalog by caller capabilities and pending; `:388` defines pending_response dispositions including supplement/correct/clarify. Native choice was required in all six recorded calls; calls and arguments reached validation. The evidence does not support blaming the model or catalog exposure for all failures.

Historical full wire system prompt, messages/history, exact per-turn tool catalog, raw SSE and prompt/completion token counts are NOT present in these ten captured turns. Native-path provider logging in `clients/local/llama.py:254` emits gemma.request only for the structured business branch; that is not full native wire capture. No trustworthy count proves the historical prompt was too long, contradictory or truncated. Prompt overload remains unproven.

Exact same-state **voice vs corrected text → real Gemma → dispatcher → Backend** A/B is therefore **NOT COMPLETED**. A reconstructed default prompt or a new session would not establish the requested historical parity. No speculative Gemma calls were run; no old confirmation was replayed. Need a reconstructible authenticated read/proposal-only harness with the actual bound profile/history/pending snapshots before that comparison; execution must remain closed and no confirmation may be dispatched.

No independent listening judgment was made from WAVs, so apparent STT spelling errors are not measured WER. No SQL/receipt lookup was performed in this audit; the two success replies are explicitly unverified execution claims for reporting purposes. No new Memory/Planning/Task/Reporting examples appear in this inspected latest session: cross-domain accuracy cannot be inferred from Calendar turns.

## Smallest next corrections to consider, not implemented

- Align grounded semantic confirmation evidence with the existing authorization boundary, while preserving question/quote/conditional/refusal safeguards and pending/revision binding; address asymmetric uncertain rejection at the same boundary.
- For missing-field drafts, distinguish supplement/correct/clarify and preserve verified date/time; verify the exact semantic-title-to-parser assignment before editing it.
- Establish exact request/state evidence for focused voice/text comparison before attributing remaining failures to prompt complexity or STT.

No microphone changes, BE/FE/firmware changes, build, flash, restart or regression suite. Audit status: source-level causes above VERIFIED; complete voice/text Gemma A/B and SQL acceptance INCOMPLETE.
