# Prompt 31 — Ma trận nghiệm thu 31I

| Phạm vi | Kiểm thử cách ly | Xiaozhi thật |
| --- | --- | --- |
| 31H Calendar CREATE | PASS | PASS, event 20 |
| 31H Reminder CREATE | PASS | PASS, reminder 3. WEB 3 và VOICE 4 đều pending |
| PA-01 UPDATE | Các ca occurrence và recurring đã chạy đạt | NOT TESTED |
| PA-01 DELETE | Recurring đạt. 9 ca semantic DELETE lỗi tại fixture AudioContext | NOT TESTED |
| PA-02 UPDATE, ENABLE, DISABLE, DELETE và đồng bộ | Các suite Reminder mutation, recurrence và occurrence binding đạt | NOT TESTED |
| PA-09 Context và từ chối | Có ca đạt trong bộ tập trung. Chưa chốt hồi quy DELETE | NOT TESTED |
| PA-14 Conflict khi đổi lịch | Chưa chốt đủ biến thể | NOT TESTED |

Python đạt 86, lỗi 9 với AudioContext=None. Backend đạt 47, lỗi 1 do gate Calendar CREATE trả 400 thay vì 403 theo test.

Baseline chỉ đọc. Event 20 ngày 05/12/2026, 07:00–08:00. Reminder 3 lúc 06:30 Asia/Ho_Chi_Minh. VOICE khớp device_ref xác thực 31H. Chưa xác minh tài khoản mutation cách ly. Capture hiện có giới hạn 20 lượt/15 phút.

## Phiên Xiaozhi fe83af00313c1fa2

- 03:19:09–03:19:52 UTC+7. Ba lượt Router unknown, Calendar IDLE, mỗi lượt một structured call hoàn tất, ba playback ACK. Không thấy mutation/readback cho UPDATE/DELETE.
- 03:20:15 UTC+7. schedule.query hoàn tất trong 192 ms, không thấy mutation.
- Readback MySQL chỉ đọc. Event 20 và reminder 3 giữ nguyên baseline. WEB/VOICE vẫn pending.
- Trace/WAV chi tiết đã hết cửa sổ. Chưa đủ bằng chứng gán ba lượt unknown cho thao tác nghiệp vụ cụ thể.

### Checklist ảnh — text qua dispatcher

- FAIL. Khoảng “9 giờ đến 10 giờ sáng” đi vào UPDATE và tìm lịch nhưng dừng ở validation giờ đầu, chưa conflict check hay mutation. Nói rõ buổi ở cả hai đầu thì proposal, xác nhận và readback giả lập đạt.
- FAIL. Câu hỏi lịch theo tên và “lúc mấy giờ” trong ảnh trả về phản hồi Memory trong fixture, không gọi schedule.query.
- UNKNOWN. Câu hỏi giờ nhắc trong ảnh đi vào Recovery, fixture không có analyzer thật.
- PASS cách ly. Với lịch fixture bắt đầu 09:00 và reminder 08:30, đổi sang trước 15 phút tạo proposal 08:45, xác nhận cập nhật một lần.
