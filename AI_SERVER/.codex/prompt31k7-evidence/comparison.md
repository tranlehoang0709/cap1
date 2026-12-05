# 31K.7 — Recovery A/B

Stable là profile 31K.6, compact là thử nghiệm chỉ trong tiến trình kiểm thử. So sánh cùng transcript, snapshot và production deadline. Probe gọi Recovery trực tiếp trên 12 ca 31K.6 để đo riêng chất lượng semantic, gồm những câu dispatcher thực tế xử lý trực tiếp. 30 ca 31K.4 đi qua dispatcher và Backend/MySQL cách ly. Không gửi xác nhận ghi.

| Ca | Input | Kỳ vọng | Stable | Compact |
|---:|---|---|---|---|
| 1 | Ngày mai tôi có lịch gì? | calendar.query | LLMError: timeout · 5.00 s | LLMError: timeout · 5.01 s |
| 3 | Tìm lịch Luyện phát âm e69656 | calendar.query | LLMError: timeout · 5.00 s | LLMError: timeout · 5.00 s |
| 4 | Khi nào tôi học tiếng Nhật? | calendar.query | {"kind": "clarify"} · 4.17 s | {"kind": "query", "feature": "PA-01", "action": "query", "source_text": "Khi nào tôi học tiếng Nhật?"} · 4.07 s |
| 7 | Đặt lịch tập piano ngày 22/12/2026 từ 8 đến 9 giờ sáng | calendar.create | LLMError: timeout · 5.01 s | LLMError: timeout · 5.01 s |
| 8 | Dời lịch Luyện phát âm e69656 sang 11 giờ sáng | calendar.update | LLMError: timeout · 5.00 s | LLMError: timeout · 5.02 s |
| 9 | Đổi tên lịch Luyện phát âm e69656 thành Luyện nói | calendar.update | LLMError: timeout · 5.00 s | LLMError: timeout · 5.01 s |
| 11 | Hủy lịch Luyện phát âm e69656 | calendar.delete | LLMError: timeout · 5.00 s | LLMError: timeout · 5.02 s |
| 14 | Đổi nhắc nhở lịch Luyện phát âm e69656 thành trước 30 phút | reminder.update | LLMError: timeout · 5.00 s | LLMError: timeout · 5.00 s |
| 18 | Hoàn thành công việc Hoàn thành báo cáo Capstone | task.complete | LLMError: timeout · 5.00 s | LLMError: timeout · 5.00 s |
| 19 | Mở lại công việc Hoàn thành báo cáo Capstone | task.reopen | LLMError: timeout · 5.00 s | LLMError: timeout · 5.00 s |
| 26 | Làm cái kia đi | clarify | {"kind": "clarify"} · 1.98 s | {"kind": "chat"} · 2.18 s |
| 27 | Từ 8 giờ đến 9 giờ sáng | supplement | LLMError: timeout · 5.00 s | LLMError: timeout · 5.01 s |

## Dispatcher có Gemma và draft

| Ca | Profile | Input | Phản hồi | Timeout | Giữ nguyên draft |
|---:|---|---|---|---|---|
| 31 | compact | Tôi muốn dùng 8 giờ sáng làm mốc đầu, 9 giờ sáng làm mốc cuối | Tôi chưa hiểu phần bạn vừa nói. Bạn muốn bổ sung hay hủy lịch nháp? | inference_simple | True |
| 31 | stable | Tôi muốn dùng 8 giờ sáng làm mốc đầu, 9 giờ sáng làm mốc cuối | Tôi chưa hiểu phần bạn vừa nói. Bạn muốn bổ sung hay hủy lịch nháp? | inference_simple | True |
| 32 | stable | Phần tên cứ giữ, mốc mở đầu là 8 giờ sáng và mốc kết là 9 giờ sáng | Tôi chưa hiểu phần bạn vừa nói. Bạn muốn bổ sung hay hủy lịch nháp? | inference_simple | True |
| 32 | compact | Phần tên cứ giữ, mốc mở đầu là 8 giờ sáng và mốc kết là 9 giờ sáng | Tôi chưa hiểu phần bạn vừa nói. Bạn muốn bổ sung hay hủy lịch nháp? | inference_simple | True |
| 33 | compact | Từ 9 giờ sáng đến 10 giờ sáng nhé | Khung giờ này trùng lịch. Bạn có muốn lưu lịch gặp nhóm thiết kế ngày 20 tháng 12, từ 9 giờ đến 10 giờ dù trùng không? | — | False |
| 33 | stable | Từ 9 giờ sáng đến 10 giờ sáng nhé | Khung giờ này trùng lịch. Bạn có muốn lưu lịch gặp nhóm thiết kế ngày 20 tháng 12, từ 9 giờ đến 10 giờ dù trùng không? | — | False |
| 34 | stable | Tạm bỏ bản nháp này đi | Chưa đủ thông tin để xác định lịch cần xóa. Bạn hãy nêu rõ tên hoạt động hoặc thời gian của lịch. | — | False |
| 34 | compact | Tạm bỏ bản nháp này đi | Chưa đủ thông tin để xác định lịch cần xóa. Bạn hãy nêu rõ tên hoạt động hoặc thời gian của lịch. | — | False |
| 23 | compact | Hủy kế hoạch Ôn thi | Bạn muốn thực hiện thao tác nào, với đối tượng nào? | — | True |
| 23 | stable | Hủy kế hoạch Ôn thi | Bạn muốn thực hiện thao tác nào, với đối tượng nào? | — | True |
| 25 | compact | Tôi thường học piano vào buổi nào? | Tôi chưa thể xác minh thông tin ghi nhớ phù hợp lúc này. | inference_simple | True |
| 25 | stable | Tôi thường học piano vào buổi nào? | Tôi chưa thể xác minh thông tin ghi nhớ phù hợp lúc này. | inference_simple | True |
| 26 | stable | Làm cái kia đi | Tôi chưa hiểu rõ. Bạn muốn tôi làm gì? | — | True |
| 26 | compact | Làm cái kia đi | Không có phản hồi nghiệp vụ | — | True |

## 30 ca Dispatcher trên Backend cách ly

| Ca | Input | Kỳ vọng | Kết quả |
|---:|---|---|---|
| 1 | Ngày mai tôi có lịch gì? | calendar.query | Ngày mai bạn có lịch 1. Alpha65220, từ 7 giờ đến 8 giờ; 2. Controldfbe6, từ 11 giờ đến 12 giờ; 3. Control21fdf, từ 13 giờ đến 14 giờ; 4. Control506c9, từ 15 giờ đến 16 giờ. |
| 2 | Xem lịch tuần này | calendar.query | Tuần này bạn có lịch 1. Alpha65220, ngày mai, từ 7 giờ đến 8 giờ; 2. Controldfbe6, ngày mai, từ 11 giờ đến 12 giờ; 3. Control21fdf, ngày mai, từ 13 giờ đến 14 giờ; 4. Control506c9, ngày mai, từ 15 giờ đến 16 giờ. |
| 3 | Tìm lịch Luyện phát âm e69656 | calendar.query | Trong 30 ngày tới bạn có lịch 1. Luyện phát âm e69656, ngày 20 tháng 12, từ 9 giờ đến 10 giờ. |
| 4 | Khi nào tôi học tiếng Nhật? | calendar.query | Không tìm thấy lịch học tiếng Nhật. Phạm vi đã kiểm tra: Trong 30 ngày tới. |
| 5 | Lịch Luyện phát âm e69656 kéo dài bao lâu? | calendar.query | Trong 30 ngày tới bạn có lịch 1. Luyện phát âm e69656, kéo dài 60 phút. |
| 6 | Tạo lịch gặp nhóm thiết kế ngày 20/12/2026 | calendar.create | Lịch bắt đầu lúc mấy giờ, buổi nào? |
| 7 | Đặt lịch tập piano ngày 22/12/2026 từ 8 đến 9 giờ sáng | calendar.create | Lịch tập piano, ngày 22 tháng 12, từ 8 giờ đến 9 giờ. Bạn xác nhận lưu chứ? |
| 8 | Dời lịch Luyện phát âm e69656 sang 11 giờ sáng | calendar.update | Bạn muốn cập nhật lịch Luyện phát âm e69656, ngày 20 tháng 12, từ 9 giờ đến 10 giờ, thành lịch Luyện phát âm e69656, ngày 20 tháng 12, từ 11 giờ đến 12 giờ, đúng không? |
| 9 | Đổi tên lịch Luyện phát âm e69656 thành Luyện nói | calendar.update | Bạn muốn cập nhật lịch Luyện phát âm e69656, ngày 20 tháng 12, từ 9 giờ đến 10 giờ, thành lịch Luyện nói, ngày 20 tháng 12, từ 9 giờ đến 10 giờ, đúng không? |
| 10 | Chuyển buổi luyện phát âm sang ngày kia | calendar.update | Tên lịch chưa khớp chính xác. Bạn muốn chọn mục nào? 1. Luyện phát âm e69656, 20/12 09:00 |
| 11 | Hủy lịch Luyện phát âm e69656 | calendar.delete | Bạn muốn xóa lịch Luyện phát âm e69656, ngày 20 tháng 12, từ 9 giờ đến 10 giờ, đúng không? |
| 12 | Bỏ buổi luyện phát âm ngày 20/12/2026 | calendar.delete | Tên lịch chưa khớp chính xác. Bạn muốn chọn mục nào? 1. Luyện phát âm e69656, 20/12 09:00 |
| 13 | Lịch Luyện phát âm e69656 được nhắc lúc mấy giờ? | reminder.query | Chưa có nhắc nhở phù hợp. |
| 14 | Đổi nhắc nhở lịch Luyện phát âm e69656 thành trước 30 phút | reminder.update | Không tìm thấy nhắc nhở phù hợp. |
| 15 | Hủy nhắc nhở lịch Luyện phát âm e69656 | reminder.delete | Không tìm thấy nhắc nhở phù hợp. |
| 16 | Tạo công việc Viết tài liệu hạn ngày 22/12/2026 lúc 18 giờ | task.create | Tạo công việc Viết tài liệu, hạn 2026-12-22 lúc 18:00. Bạn có đồng ý tạo công việc này không? |
| 17 | Đổi tên công việc Hoàn thành báo cáo Capstone thành Báo cáo tốt nghiệp | task.update | Cập nhật công việc Hoàn thành báo cáo Capstone: đổi tên thành Báo cáo tốt nghiệp. Bạn có đồng ý không? |
| 18 | Hoàn thành công việc Hoàn thành báo cáo Capstone | task.complete | Bạn có đồng ý đánh dấu hoàn thành công việc Hoàn thành báo cáo Capstone không? |
| 19 | Mở lại công việc Hoàn thành báo cáo Capstone | task.reopen | Bạn có đồng ý mở lại công việc Hoàn thành báo cáo Capstone không? |
| 20 | Hủy công việc Hoàn thành báo cáo Capstone | task.cancel | Bạn có đồng ý hủy công việc Hoàn thành báo cáo Capstone không? |
| 21 | Công việc nào có mức ưu tiên cao? | task.query | Không tìm thấy công việc có mức ưu tiên này. |
| 22 | Liệt kê kế hoạch của tôi | plan.query | Không tìm thấy kế hoạch đã lưu. |
| 23 | Hủy kế hoạch Ôn thi | plan.cancel | Bạn hãy nói rõ một yêu cầu nghiệp vụ mỗi lượt. Chưa thực hiện thao tác nào. |
| 24 | Tên tôi là gì? | memory.query | Tôi chưa biết tên của bạn. |
| 25 | Tôi thường học piano vào buổi nào? | memory.query | Bạn muốn tra cứu mục thông tin đã lưu nào? |
| 26 | Làm cái kia đi | clarify | Tôi chưa hiểu rõ. Bạn muốn tôi làm gì? |
| 27 | Từ 8 giờ đến 9 giờ sáng | supplement | Lịch gặp nhóm thiết kế, ngày 20 tháng 12, từ 8 giờ đến 9 giờ. Bạn xác nhận lưu chứ? |
| 28 | Ngày 20/12/2026 tôi có lịch gì? | calendar.query | Ngày 20/12/2026 bạn có lịch 1. Luyện phát âm e69656, từ 9 giờ đến 10 giờ. |
| 29 | Tạo công việc Soạn đề cương hạn ngày 23/12/2026 lúc 17 giờ | new.task.create | Tạo công việc Soạn đề cương, hạn 2026-12-23 lúc 17:00. Bạn có đồng ý tạo công việc này không? |
| 30 | Thế còn luyện phát âm? | calendar.query.referent | Ngày 20/12/2026 bạn có lịch 1. Luyện phát âm e69656, bắt đầu ngày 20 tháng 12 lúc 9 giờ. |
