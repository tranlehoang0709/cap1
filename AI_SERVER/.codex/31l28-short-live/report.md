# Real short-utterance acceptance — 2026-12-11

## Confirmed incident

Physical session `cb341a97b46b1912`, turn `d53bcf86a05fe648`: user intended “hủy”; STT returned “Hello Hỡi”. Whole WAV is 5.82 seconds; VAD retained 3.104 seconds. Existing beam 5 reproduced the error. Diagnostic beams 1 and 10 also failed; runtime STT parameters were preserved.

The preceding turn `dd438fad43b4cbe9` created a real Calendar proposal. The ambiguous reply reached confirmation and event.create returned HTTP 201. SQL readback proves event 682, owner 2, 2026-12-12 10:00–11:00 Asia/Ho_Chi_Minh, committed create receipt for device 3. Response: “Đã lưu lịch. Bạn có muốn tôi nhắc trước 10 phút không?”. Total failed-turn pipeline latency: 9321 ms. Event 682 was not edited or deleted.

Raw native arguments for that historical turn were not captured. Do not assert their exact contents. Existing direct classification returned OTHER; native confirmation nevertheless reached the workflow.

## Narrow safety correction

Reuse native_pending_turn and existing confirmation classification. A native confirm/confirm_conflict disposition cannot promote an OTHER current utterance into mutation authority; it becomes clarify and preserves the pending snapshot. No phonetic mapping, new intent regex, blacklist, threshold change or model change.

Tradeoff: natural positive responses outside the existing explicit confirmation classifier now require clarification. This is a conservative restriction, not a complete semantic-confirmation solution. The three pre-existing text-only safety XFAIL remain unresolved.

Enabled existing device-scoped capture stages native.call, native.validation and native.pending_result, including raw tool arguments under existing redaction. No conversation-profile change.

## Evidence and status

- STT recognition of actual “hủy”: FAIL.
- Cancellation in historical device test: FAIL; unintended mutation occurred.
- Guard tests: 6 PASS_TEST, with three ambiguous-confirm rejection cases and three clear control-contract cases. These are not physical ASR/E2E tests.
- AI 8002 reloaded: PID 7440, cap1 V9 source, startup 05:32:14 UTC.
- Physical reconnect: session 7276d92fa60e7365 at 05:32:35 UTC; device_ref 4e07408562bedb8b; notification admission enabled/ready.
- Actual short agree/disagree and feature-switch acceptance after this reload: PENDING user audio.

Artifacts: stt-probe.json, sql-readback.json, device-capture.json, targeted.xml, changes.diff and change-stats.json in this directory. Snapshots are in before/.

Production source delta for this narrow correction: tool_registry.py +5/-0; core/logging.py +1/-0; services/live_local.py +5/-0. New targeted test: tests/test_short_confirmation_31l28.py. Previously deployed playback and STT fixes preserved; unpromoted cropped-audio experiments excluded.
