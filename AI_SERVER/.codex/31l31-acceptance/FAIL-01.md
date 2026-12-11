# FAIL-01 — Calendar conflict details and draft recovery

User-reported issue remains OPEN during ongoing acceptance. Investigation is read-only: no application source/config change, service restart, new model request, workflow replay or business mutation.

Session_ref cca7440b4df9748c. Times below UTC+7, 11 December 2026. Full captured rows: FAIL-01-capture.json.

|Time / turn|STT verbatim|Observed handling / response|
|---|---|---|
|19:32:29 / 80e5f76d9adff2dd|Tạo lịch học tiếng Anh ngày mai lúc 8h sáng đến 10h sáng.|Direct CREATE parsed title/date/08:00–10:00 correctly. event.check_conflict HTTP 201, 261 ms. Application draft IDLE -> WAITING_CONFLICT_CONFIRMATION. Pre-TTS: “Khung giờ này trùng lịch. Bạn có muốn lưu lịch học tiếng Anh ngày mai, từ 8 giờ đến 10 giờ dù trùng không?”|
|19:32:44 / bc1a77e45172d6dc|Công với lịch nào|Required clarification_request; no conflict lookup. Reply: “Bạn muốn tạo lịch học tiếng Anh ngày mai lúc 8h sáng đến 10h sáng. Đây là một sự kiện lịch mới. Bạn có muốn tôi tạo sự kiện này dù có xung đột lịch không?”|
|19:33:03 / 65813b161d5702fb|Xung độc với lịch tranh gì?|Required pending_response kind=clarify; validator accepted. Reply: “Bản nháp vẫn được giữ. Bạn muốn xác nhận, sửa thông tin hay hủy đề xuất?”|
|19:33:20 / 7b85d4c62fcc9d09|Sửa thành 11h sáng đến 12h chua|Required pending_response arguments contain kind=correct and evidence=current transcript, but no period_text or normalized time patch. Validator accepted correct. Dispatcher returns the same generic draft question. No subsequent conflict check evidenced for this edit.|
|19:34:29 / 6a5315bb25ea2c8a|Tạo lịch học tiếng Anh ngày mai từ 7h sáng đến 10h sáng|Required pending_response kind=clarify; unchanged generic question.|
|19:34:41 / 53a55998205469a1|Bạn nháp là gì?|Required pending_response kind=explain. Reply reads old draft: “Giữ bản nháp học tiếng Anh, ngày mai, từ 8 giờ đến 10 giờ. Chưa lưu lịch. Bạn muốn xác nhận, sửa hay hủy đề xuất?” This confirms the 11–12 edit did not apply; the original draft itself was not lost.|

At 19:34:55, STT “Sẹp nhau!” was classified pending_response kind=reject and the draft was cancelled. Actual intended wording is not known; do not relabel this as a verified user refusal. A later 07:00–08:00 fresh CREATE also reports conflict; that is a separate time window and must not be attributed to the same direct overlap without occurrence evidence.

## Backend data and current MySQL readback

Historical trace records event.check_conflict HTTP 201, but not its full JSON body. Do not present source-reconstructed response as a captured raw payload.

Source establishes the current response shape: calendar.service.ts checkConflict returns has_conflict and candidate start/end; tool-execution.controller.ts:771–784 merges voiceCreateConflict; calendar.repository.ts:64–69 calls createConflictSnapshot. voice-mutation.ts:150–170 returns has_conflict, occurrence counts/ratio, suggest_alternative and conflict_version. It does NOT expose the overlapping event titles/times/occurrence list in that snapshot.

Read-only SQL at 19:39:46 (FAIL-01-sql.json) confirms a current direct nonrecurring overlap for owner 2: event **681**, literal title **“hợp”**, 12 December 2026 **08:00–09:00 Asia/Ho_Chi_Minh**, scheduled, not deleted; created/updated before the tested conversation. It overlaps the original 08:00–10:00 draft. This SELECT does not expand recurring occurrences and is not a complete historical Backend conflict response. It does not explain the later 07:00–08:00 warning, which may have other/recurring overlaps.

## Source-level causes aligned with runtime

1. **Conflict details missing end-to-end.** Backend snapshot carries counts/proof rather than named overlaps. CalendarVoiceWorkflow._conflict at calendar_voice.py:3746–3770 keeps the version/bool and recurrence counts, not a conflict-event list. _create_conflict_question at 3803–3812 renders only a generic warning/count and the candidate's own title/time. pending_confirmation_context at 3250 onward supplies draft metadata/conflict flag, not names of blockers. It is therefore not solely a Gemma language-understanding failure.
2. **Follow-up conflict inquiry has no successful lookup in trace.** The first two questions have STT errors, but the observed required calls are clarification_request and pending_response clarify; neither resolves/reads conflicting events. recover_pending_create explain at 3283–3291 describes the candidate draft, not the conflicting saved events. Do not claim the model was given blocker names and ignored them; there is no such evidence.
3. **Correct disposition is accepted without a usable patch.** Registry pending_response schema at tool_registry.py:396–403 makes period_text optional. native_pending_turn at 539–558 maps only supplied title/period_text into recovery entities. In the actual edit, evidence alone did not become a time entity. live_local.py:1293–1306 normalizes only entities.start when present. CalendarVoiceWorkflow._apply_calendar_patch at 3165 onward reparses the full transcript only for initial recovery (draft explicitly supplied); the existing pending path depends on grounded entity fields. With none supplied, the candidate remains unchanged and the handler falls back to its generic prompt (live_local.py around 1372). The trace proves Gemma correctly selected **correct**; the usable time patch was missing at the Registry/normalization/workflow boundary. Do not blame this entirely on wrong operation selection.

## Required business behavior recorded for later authorized fix

- Include named conflicting saved events/occurrences with local date and start/end, not the candidate's own description.
- Support a read-only follow-up asking what conflicts, retaining the draft and its scope/owner.
- Use grounded user edits to update the same unconfirmed draft, preserving all other verified fields.
- Recheck conflicts after each effective edit; update revision/proof through existing workflow and ask confirmation again.
- Do not save without valid confirmation, and do not infer consent from a question or changed time.

No event.create execution/committed receipt is evidenced in the above conflict/edit turns. The conflict-stage application draft must not be equated with a completed Backend prepare/confirmation proof or a saved event. Remaining exact raw HTTP-body evidence is absent and is recorded as a capture limitation. No final acceptance matrix is closed; user continues system testing.
