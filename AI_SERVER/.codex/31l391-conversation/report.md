# Chốt 31L.39.1 — 12/12/2026

## Nguyên nhân và sửa đổi

- Conversation 476: owner 2, device 3, channel robot, status active. Đây là trạng thái bản ghi lịch sử, không phải quyền gửi từ Website. Backend từ chối đúng binding; FE đã cho chọn và gửi nhầm phạm vi.
- Conversation 478: owner 2, device NULL, channel WEB, active; thuộc phạm vi Website. Lượt hello đã PASS_MANUAL trước bản sửa này.
- FE phân loại Website / kênh Xiaozhi / fixture, hiển thị chỉ đọc và hướng dẫn tạo phiên mới cho phiên không hợp lệ. Không cho mở/đóng phiên robot qua Website. Lịch sử cũ giữ nguyên.
- Conversation ID được giữ trong URL, dùng lại sau tải trang. Backend cấp lại delegation cho cùng web_conv_ID và cung cấp history đã xác minh từ SQL; AI tái sử dụng session và pending hiện có.
- Backend trước đây chỉ kiểm tra một message mỗi role trên cả conversation; hiện chống trùng theo lượt/role bằng audit_logs. DTO TurnResult nhận history khi tiếp tục phiên.
- Web request_id được giữ khi gửi lại cùng request. Backend ghi user trước suy luận, ghi assistant sau kết quả, và lưu receipt ánh xạ message. Replay trả cùng kết quả; khác nội dung/owner bị từ chối. Request đang chạy hoặc kết quả chưa rõ trả 409, không tự chạy lại.
- Xiaozhi lưu STT ngay trước handler, lưu phản hồi cuối của runner/workflow thay vì tool arguments; dùng chung cho General Chat, Calendar, Reminder, Memory, Planning. History completion tách khỏi receipt thực thi nghiệp vụ và playback ACK.
- Reconnect chỉ tiếp tục conversation live đã đánh dấu, cùng owner/device và assignment hiện hành. Không tự gộp các conversation cũ chưa đánh dấu hoặc fixture. History chỉ gồm user/assistant, có giới hạn hiện có và tôn trọng save_history. Không khôi phục confirmation proof cũ; pending vẫn ràng buộc session/revision.

## Kiểm thử và bằng chứng

| Phần | Kết quả |
|---|---|
| AI history / local chat / orchestrator | 60 PASS; các phần mới bổ sung chạy mục tiêu 6 PASS và 1 PASS; số lượt có chồng lặp |
| AI client / auth / robot pipeline / native stream | 59 PASS |
| BE Chat / AI service / configuration | 69 PASS |
| BE handover / access / monitoring | 24 PASS |
| BE continuation/isolation sau sửa cuối | 4 PASS |
| FE policy | 10 PASS ở lượt đầu; contract request_id đã mở rộng đúng phạm vi, ca mục tiêu chạy lại 1 PASS |
| BE build / FE typecheck | PASS |
| Gemma thật → workflow hiện có → MySQL | PASS_INTEGRATION, conversation 481, messages 689–692: 2 user + 2 assistant |
| API robot history / replay / completion | PASS_INTEGRATION_STORAGE, conversation 480, messages 685–688; cả 2 ai_session completed |
| Website trình duyệt sau reload / Xiaozhi hội thoại vật lý | PENDING; không dùng handshake hoặc test fixture thay thế E2E |

Gemma thật: “Xin chào. Tôi đang đọc sách về thiên văn.” → “Trong lượt trước tôi đang đọc sách về chủ đề gì?”. Lượt hai nhận đúng thiên văn. Latency cuối: 5788 ms / 3766 ms. Replay không thêm message; sửa nội dung cùng request_id trả 409; owner khác và phiên robot không được tiếp tục từ Web. Đóng, từ chối gửi vào phiên đóng, mở lại đã kiểm tra trên fixture mới. Conversation 479 là lần integration trước khi hoàn thiện lưu user sớm; giữ nguyên và đánh dấu fixture. Không mutation Calendar/Reminder/Memory/Planning trong kiểm thử lịch sử.

Bằng chứng: integration.json, robot-storage.json, final-readback.json. Schema vẫn 37 bảng. Conversation 476/478 không bị sửa, xóa hoặc gộp. Các fixture mới được ghi rõ nguồn kiểm thử; các lượt cũ không có source metadata không được coi là chứng cứ giọng nói vật lý.

SQL kiểm tra:

```sql
SELECT id,user_id,device_id,channel,title,status
FROM conversations WHERE id IN (476,478,479,480,481);
SELECT id,conversation_id,role,content
FROM messages WHERE conversation_id IN (480,481) ORDER BY id;
```

## File sửa trong phạm vi Chat/Conversation

- BE: modules/ai/ai.repository.ts, ai.service.ts, ai.controller.ts, dto/ai.dto.ts; modules/ai-providers/ai-providers.service.ts; modules/ai-profiles/ai-profiles.controller.ts.
- FE: components/user/UserSections.tsx; lib/chat-policy.ts, operations.ts; app/api/backend/route.ts.
- AI: models/backend.py; clients/backend.py; services/backend_execution.py, orchestrator.py, llm.py, local_chat.py; api/local_chat.py.
- Mở rộng test cũ: BE/test/live-chat.spec.ts; frontend tests/policy.test.ts; AI tests/test_local_chat.py và test_live_gemini_integration.py. Không thêm engine/router hoặc bảng.

## Runtime và giới hạn

BE đã reload qua launcher/watch build chính thức: PID 17780, dist mới nhất. AI 8002 đã reload: PID 360, source cap1, READY/auth/VOICE READY. FE 3100 PID 10512 nạp source qua Next development HMR, giữ phiên đăng nhập. Xiaozhi session e8f97cdccf3e343e heartbeat accepted. Gemma/model và endpoint không đổi.

READY_FOR_DEVICE_TEST. Chốt implementation/integration, dừng mở rộng để chuyển 31L.40. Chưa tuyên bố PASS_WEB_E2E hoặc PASS_XIAOZHI_E2E sau bản sửa cuối. Các lịch sử thiếu phản hồi cũ không được tự điền. Proof cũ không được phục hồi sau reconnect; nghiệp vụ ghi vẫn cần proposal/confirmation mới hợp lệ. Không commit/push.
