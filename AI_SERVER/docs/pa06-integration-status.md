# PA-06 · Trạng thái triển khai và nghiệm thu

## Phạm vi đã triển khai

PA-06 tiếp tục dùng Planning Engine đã có. Bản này thêm sửa số buổi, dời deadline, giờ tối thiểu mỗi ngày, ngày trong tuần bị loại trừ, đổi ngày của một buổi và từ chối draft. Các thao tác dùng revision của lượt đã hiển thị. Mất session làm mất draft chưa lưu. Lệnh lưu rõ ràng trên session mới được trả lời bằng trạng thái chưa có draft.

Voice Xiaozhi đã nối ở mã nguồn sau xử lý Memory và trước Calendar. Yêu cầu lập kế hoạch rõ ràng hoặc lượt điều khiển có draft đang chờ mới đi vào PA-06. Xác nhận ngắn nhường cho Calendar hoặc Memory khi có thao tác cạnh tranh. Kết quả lưu chỉ được đọc sau khi adapter nhận được plan ID từ Backend. Phiên này chưa triển khai lại tiến trình đang chạy.

## API và dữ liệu

| Endpoint | Điều kiện | Dữ liệu và thao tác |
|---|---|---|
| `GET /internal/tool-execution/planning-context` | Service token, JWT `schedule.query`, session và thiết bị khi JWT có `did` | Đọc Calendar, task và plan theo owner trong khoảng `from`/ `to`. Bao gồm liên kết task/event, occurrence đã giải ngoại lệ, cùng hash snapshot. |
| `POST /internal/tool-execution/planning-commit` | Service token và JWT `planning.commit` bắt buộc gắn thiết bị, owner và session | Xác nhận từ luồng AI đã xác thực, khóa owner, so snapshot hiện tại, kiểm tra giờ và trùng lịch, ghi plan, event, task và receipt trong một giao dịch. |

Receipt sử dụng bảng `audit_logs` hiện có. Khóa operation gồm correlation và revision. Backend trả plan ID gốc cho request lặp cùng payload. Nếu timeout, AI gửi lại payload đã đóng băng. Các thay đổi schema, cấu hình server, model và credential không được thực hiện trong phiên này. Phần ghi thử nghiệm chưa chạy trên DB thật.

Backend dùng cùng một bộ tính occurrence khi đọc và khi tái kiểm tra trong giao dịch. Bộ tính bỏ sự kiện hủy/xóa và xử lý rule dạng chuỗi `DAILY` hoặc `WEEKLY` với khoảng lặp cố định, `COUNT` hoặc `UNTIL`. Exception có series ID và index thay thế occurrence tương ứng. Rule chưa biết encoding hoặc dùng tùy chọn chưa hỗ trợ bị chặn. Dữ liệu thực tế của rule và ngoại lệ chưa được xác minh trên MySQL cách ly. Memory vẫn lấy từ reader đã lọc consent của PA-04. Giờ thức/ngủ còn thiếu được hỏi trong draft.

## Bằng chứng

| Nhóm | Kết quả |
|---|---|
| Planning Engine và voice flow, fixture | 43 đạt, 0 lỗi. Bao gồm lệnh sửa nhiều lượt, từ chối, routing, lịch thay đổi trước lưu và retry sau timeout. |
| Backend context, commit và Calendar repository, fixture | 11 đạt, 0 lỗi. Bao gồm owner/session/device, từ chối token đọc khi ghi, rollback, recurrence, ngoại lệ, xung đột khi commit và replay receipt. |
| Compile | Python compile và khởi tạo AI Server đạt. TypeScript `tsc --noEmit` đạt. |
| Regression AI Server, nhóm cùng baseline | 160 đạt, 21 lỗi. Cùng danh sách lỗi với baseline, thuộc dialogue, registry, Calendar và Memory. Các lượt chạy toàn suite không có tổng kết, kể cả lượt thử bỏ module interactive voice demo. |
| Regression Backend | Suite ownership vẫn có 18 lỗi. Fixture ownership dùng khóa cấu hình `AI_DEVICE_SERVICE_TOKEN`, trong khi guard đọc `auth.deviceServiceToken`, dẫn tới 401 ở các ca auth HTTP. Ca auth trực tiếp của endpoint PA-06 đạt. Lần chạy toàn suite dừng do Nest gọi `process.exit(1)` khi khởi tạo suite `ai-http`. |
| Gemma thật | BLOCKED. Health 200, metadata `gemma-4-e4b-it-GGUF:Q4_0`. Tiến trình llama.cpp đổi PID và PA-04 có lượt trong log dùng chung. PA-06 không gửi inference, nên không có raw output của ca ngữ nghĩa thật. |
| Backend, MySQL và Xiaozhi runtime | BLOCKED. Chưa xác minh qua phiên test được phép. Workspace không có cấu hình `BE/.env.test`. Chưa chạy ghi MySQL, kiểm tra persistence hoặc thiết bị Xiaozhi. |

### File thay đổi

- AI Server · `app/personal_assistant/planning.py`, `planning_engine.py`, `planning_semantic.py`, `planning_context.py`, `backend_schedule.py`, `app/models/backend.py`, `app/services/live_local.py`, `app/services/planning_voice.py`, `tests/test_planning_engine.py`.
- Backend · `src/modules/calendar/calendar.repository.ts`, `tool-execution.controller.ts`, `planning-commit.ts`, `planning-occurrences.ts`, `src/modules/auth/auth.types.ts`, `src/modules/auth/dto/device-tool-delegation.dto.ts`, `test/planning-context.spec.ts`, `test/planning-commit.spec.ts`.
- Bằng chứng · `artifacts/pa06-next-*.txt`.

Chưa đủ điều kiện nghiệm thu toàn bộ PA-06. Cần kiểm tra Gemma khi PA-04 nhường runtime, xác minh rule và exception đang lưu thực tế, rồi chạy end-to-end với owner test trên MySQL cách ly và Xiaozhi.
