# 31L.32 — trạng thái thực hiện

**Báo cáo lịch sử trước duyệt triển khai. Trạng thái hiện tại: xem [deployment-report.md](deployment-report.md) và runtime-final.json — Backend đã được duyệt/applied, application đã flash và hệ thống FULL_SYSTEM_READY để nghiệm thu.**

Source chính thức: `E:/learn/AI_Project/cap1`, V9. Không commit/push, không sửa Backend/Frontend, không flash/reset thiết bị. Báo cáo này chưa chốt nghiệm thu thiết bị.

## Kết quả theo vấn đề

| Hạng mục | Bằng chứng và thay đổi | Trạng thái |
|---|---|---|
| FAIL-02 nhịp audio | Hai test RED chứng minh sender cộng thời gian truyền vào mỗi nhịp 60 ms. Đổi sang media clock tuyệt đối; không đổi frame/rate/model/volume/buffer/timeout. Firmware bỏ đánh thức main loop sau từng frame, vẫn giữ counter, clock poll và thông báo drain thật. | PASS_TEST; chất lượng loa/A-B vật lý PENDING |
| FAIL-03 panic | Panic 19:45:30 là IllegalInstruction thật, reset RTC_SW_CPU_RST; đúng ELF firmware cũ được decode ra ROM regi2c → temperature sensor → PHY wake → WiFi TX. PC 0x400358ef trỏ vào lệnh ROM hợp lệ, không đủ chứng minh lỗi power-save, heap hoặc nguồn. | ROOT_CAUSE_UNRESOLVED; chưa tuyên bố sửa hết panic |
| Heartbeat | Deadline 15 giây không được cập nhật sau lần gửi, dẫn đến gửi ở mọi tick 1 giây. Đã cập nhật deadline sau gửi; giữ heartbeat mọi trạng thái có socket, không tắt power-save/watchdog. | BUILD_PASS; tác động thực tế đến panic PENDING |
| FAIL-01.1 lịch đơn | Tái sử dụng `event.query`, trả occurrence hiệu lực từ Backend (đã áp recurrence/exception), lọc overlap nửa mở. Đọc đúng lịch “hợp”, ngày 12/12/2026 08:00–09:00. Hỏi lại chi tiết qua `pending_response/explain_conflicts` thật. | PASS_GEMMA_BACKEND_READ; device E2E PENDING |
| FAIL-01.1 chuỗi đề xuất lặp | Conflict snapshot chỉ trả số lượng/fingerprint; chưa có mapping từng occurrence đề xuất sang lịch gây trùng. Không tự dựng recurrence engine ở AI. Đã chuẩn bị một diff bổ sung metadata chỉ đọc, chưa áp dụng. | BLOCKED_APPROVAL_BACKEND_CONTRACT |
| FAIL-01.2 chỉnh draft | `correct` thiếu `period_text` vẫn dùng nguyên văn người dùng qua temporal parser. Giữ tên/ngày, không lấy ngày tạm của parser; giữ draft khi mơ hồ; recheck conflict và prepare pending mới. | PASS_TEST + PASS_GEMMA_BACKEND_PROPOSAL; mutation thiết bị PENDING |
| Giờ trống | Dùng API Calendar đã có và `Interval/subtract` của Planning, không tạo engine mới. Nêu rõ chỉ là khoảng không có lịch trong ngày, chưa áp giờ sinh hoạt. | IMPLEMENTED; real Gemma/device acceptance PENDING |
| OPT-01 Planning | Dùng `format_draft(max_slots=0)` tại các đường proposal voice: mục tiêu, khoảng ngày thật của allocation, số buổi, thời lượng và câu hỏi lưu. Giữ cảnh báo/thiếu dữ liệu/xung đột. Nhánh hỏi chi tiết dùng formatter đầy đủ. Không sửa allocator/DB/Website. | PASS_TEST; Planning voice thực tế PENDING |

Không thể suy từ test pacing hoặc số liệu WAV rằng loa đã hết rè. Không có byte stream ESP nhận/ghi I2S của lượt lỗi cũ để đối chiếu từng mẫu. Các WAV Piper/Opus tham chiếu từ 31L.31 là tổng hợp mới, không phải ghi âm đầu ra loa của lượt lỗi.

Lưu ý về nhân quả: biểu thức pacing cũ đã có trong Git HEAD V9; nó là lỗi nhịp truyền được xác minh, **không đủ chứng minh nó được đưa vào bởi 31L.28–30.1**. Per-frame main-loop event là thay đổi 31L.30 đã được loại bỏ có phạm vi. Hiệu quả âm học của từng biến cần A/B thiết bị, chưa thực hiện vì chưa được duyệt flash.

## Kiểm thử đã thực hiện

`targeted-tests.txt`: **126 PASS, 3 XFAIL**, 9,05 giây. Chỉ các nhóm playback, pending/cancellation, Calendar patch, Planning formatter/engine liên quan và safety characterization. Không full regression.

`pacing-red.txt`: hai ca trước sửa FAIL với chi phí send 20/90 ms; sau sửa PASS. Đây là test hành vi nhịp truyền, không phải chứng minh chất lượng loa.

`real-conflict.json`: Provider/Gemma thật, required catalog, authentication chính thức owner 2/device 3, Backend 3000 thật. Không gọi mutation. Script chỉ cho phép `event.check_conflict`/`event.query`; workflow còn tạo pending qua API prepare chính thức sau khi hết trùng. Không tự xác nhận/lưu event, không sửa dữ liệu người dùng.

| Câu nói test | Native call | Workflow/Backend | Inference / tổng |
|---|---|---|---|
| “Trùng với những lịch nào?” | pending_response, kind=explain_conflicts | Đọc lại lịch “hợp”, ngày mai 08:00–09:00; draft chưa lưu | 1.885 / 2.177 giây |
| “Sửa thành từ 11 giờ sáng đến 12 giờ trưa” | pending_response, kind=correct; evidence nguyên câu; không period_text | Giữ tên/ngày; check_conflict=false; pending thật mới, revision mới; 11:00–12:00 | 1.274 / 1.870 giây |
| “Tôi đổi ý, đừng lưu bản nháp này nữa” | pending_response, kind=cancel | Draft được giải phóng; mutated=false | 0.716 / 0.718 giây |

Đầu vào test ban đầu là lịch nháp có nhãn “kiểm thử 31L32” ngày 12/12/2026 08:00–10:00; không tạo sự kiện. Các thời gian trên gồm Provider parsing/Backend tương ứng, không phải latency âm thanh/TTFT vật lý. Raw SSE, WAV hoặc mutation receipt của phép thử này không được giả định tồn tại.

Một biến thể schema thử nghiệm có field `detail` đã làm Gemma sinh `detail=correct` không hợp lệ. Đã loại bỏ field đó khỏi native arguments, dùng disposition chỉ đọc trong enum hiện có; không nới validator. Lần kiểm chứng sau có ba call/result hợp lệ như bảng. Contract Calendar giữ nguyên thứ tự/description đã kiểm chứng; catalog các domain khác không nhận hai lựa chọn đọc Calendar mới.

Ba XFAIL vẫn tái hiện: text-only tự tuyên bố đã tạo; tự tuyên bố không có Memory khi chưa lookup; dùng lời assistant ở lượt trước làm receipt. Đây là giới hạn ngoài bằng chứng workflow, không được coi là đã giải quyết bởi patch pacing/draft.

## Source và build

- `robot_transport.py`, `RobotAudioOutput.write`: media-clock pacing.
- `calendar_voice.py`, `_apply_calendar_patch`: fallback temporal grounding cho correct, giữ ngày; `_parse`: đánh dấu range chưa rõ; `_read_conflict_items`, `_conflict_description`, `_create_conflict_question`, `recover_pending_create`: đọc chi tiết/hỏi giờ trống/giữ draft khi lỗi đọc.
- `tool_registry.py`, `native_tool_definitions/native_pending_turn`: hai semantic disposition đọc Calendar, không có quyền ghi.
- `dialogue.py`, `RecoveryTurn.detail`: thông tin nội bộ cho nhánh explain; không có thêm engine.
- `planning.py`, `format_draft`; `planning_voice.py`, `live_local.py`: proposal voice ngắn, chi tiết vẫn đầy đủ.
- `application.cc`: bỏ per-frame main event; heartbeat theo deadline 15 giây.

`source.diff` và `changes.json` so với snapshot trước 31L.32, không gộp thay đổi trước đó của người khác. Riêng `dialogue.py` không nằm trong snapshot đầu, diff chỉ tái dựng bằng cách loại đúng một field do đợt này thêm; không dùng Git HEAD thay cho source chưa commit của người khác.

Firmware full build ESP-IDF 6.0.3 PASS (`build.log`). Application 3.433.712 byte, slot 0x3f0000 còn 17%; SHA256:

`50a14d3b744049e2f531eca1d4c20056b3fec294e99ef8c3c12317ea500b57e3`

ELF SHA256: `09a850ee4319c4d5041cb1b103e64fbc90297ef434694e1c9e14cf4557fb2e5e`.

Artifact cố định: `xiaozhi-31l32.bin`, `xiaozhi-31l32.elf`. Không thay assets, bootloader, partition, NVS, WiFi, credential, endpoint. Không có host C++ test execution được tuyên bố; full ESP build không thay thế test phần cứng.

## Runtime / phần cần duyệt

Listener gần nhất trước lệnh reload: BE3000 PID7592, FE3100 PID12784, Gemma8001 PID16996, Cloud8000 PID13092, Local8002 PID19652, Gateway8081 PID12908. Đây là lần kiểm tra listener; không phải bằng chứng tiến trình đã nạp patch 31L.32. MySQL 37 bảng được xác minh trong preflight 31L.31; chưa có preflight mới sau patch.

Lệnh restart AI8002 từ source cap1 rồi gọi `run.bat start` **không được thực thi**: automatic approval review không hoàn tất do hết hạn mức. Không tiến trình nào bị dừng bởi lệnh bị từ chối đó. Chưa được báo SOURCE_DEPLOYED hoặc FULL_SYSTEM_READY.

1. Cần duyệt **flash application-only** artifact trên. Khi được duyệt và công cụ truy cập sẵn sàng, phải backup application hiện tại, xác minh partition/OTA đang active, dừng observer COM có kiểm soát, chỉ ghi application, đối chiếu vùng ngoài app không thay đổi và bật lại capture.
2. Cần duyệt **Backend contract bổ sung chỉ đọc** trong `backend-contract-PROPOSED-NOT-APPLIED.diff`: một hàm `createConflictSnapshot`, thêm danh sách tên/start/end/occurrence và khoảng đề xuất tương ứng, dùng chính expansion hiện có; giữ nguyên hits/fingerprint, authorization, consent, schema và mutation. Sau duyệt mới áp dụng, kiểm thử đơn/lặp/exception/owner và nối AI reader. Diff là đề xuất chưa compile/test Backend.
3. Cần nạp source AI mới bằng launcher cũ khi bộ duyệt khả dụng hoặc người dùng chạy lệnh được cung cấp. Không restart các dịch vụ không liên quan chỉ để đổi PID.
4. Sau flash/reconnect mới chạy A/B âm thanh, ACK lỗi/liên tiếp, BOOT/Hello AIVA và theo dõi UART panic. Capture 31L.31 đã được bật 4 giờ từ 19:20:40; không suy từ metadata cũ rằng observer hiện còn sống.

**Trạng thái: FIRMWARE_BUILD_READY / DEPLOYMENT_BLOCKED / DEVICE_ACCEPTANCE_PENDING.** Không đánh dấu PASS toàn bộ 31L.32.
