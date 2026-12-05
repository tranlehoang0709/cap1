# 31K.6 — 12 ca, 5 mức, cùng Gemma

A–D là probe chẩn đoán có trần 96 token, deadline 25 giây. E sử dụng production profile 31K.5 với deadline voice 5/8 giây. Ca 27 E dùng lượt chạy lại sau khi sửa lỗi thu history của harness. Kết quả A–D chỉ chấm ngữ nghĩa, không cấp quyền thực thi. Queue time không được provider báo riêng.

| # | Input | Kỳ vọng | A | B | C | D | E | Nhận định |
|---:|---|---|---|---|---|---|---|---|
| 1 | Ngày mai tôi có lịch gì? | calendar/query | Tôi xin lỗi, tôi không có quyền truy cập vào lịch cá nhân của bạn. Để biết bạn có lịch gì vào ngày mai, bạn vui lòng kiểm tra: * **Lịch điện thoại** của bạn. *  (7.49s) | {"domain": "calendar", "operation": "query"} (2.71s) | {"domain": "calendar", "operation": "query", "target": "ngày mai"} (3.59s) | {"domain": "calendar", "operation": "query", "target": "ngày mai"} (2.96s) | LLMError: timeout (8.02s) | C/D đặt ngày vào target, E bắt đầu đúng hướng nhưng timeout. |
| 3 | Tìm lịch Luyện phát âm e69656 | calendar/query | Xin lỗi, tôi không hiểu "e69656" là gì. Bạn có thể vui lòng cung cấp thêm thông tin hoặc làm rõ yêu cầu của bạn được không? Bạn đang muốn tìm **lịch luyện phát  (7.83s) | {"domain": "calendar", "operation": "query"} (2.13s) | {"domain": "calendar", "operation": "query", "target": "Luyện phát âm e69656"} (3.44s) | {"domain": "calendar", "operation": "query", "target": "Luyện phát âm e69656"} (3.25s) | {"scope": "out_of_scope"} (3.80s) | A hỏi lại mã trong tên; C/D giữ tên, E out_of_scope. |
| 4 | Khi nào tôi học tiếng Nhật? | calendar/query | Việc bạn nên học tiếng Nhật vào **khi nào** phụ thuộc hoàn toàn vào **mục tiêu, lịch trình và phong cách học** của bạn. Dưới đây là một số kịch bản và lời khuyê (7.61s) | {"domain": "calendar", "operation": "query"} (1.20s) | {"domain": "calendar", "operation": "query"} (2.14s) | {"domain": "calendar", "operation": "query"} (2.04s) | {"scope": "ambiguous"} (3.49s) | A chuyển thành lời khuyên; B/C/D đúng ý định, C/D thiếu hoạt động. |
| 7 | Đặt lịch tập piano ngày 22/12/2026 từ 8 đến 9 giờ sáng | calendar/create | Tôi xin lỗi, tôi là một mô hình ngôn ngữ và **không có khả năng trực tiếp đặt lịch** cho bạn. Để đặt lịch tập piano vào ngày **22/12/2026 từ 8:00 đến 9:00 sáng* (7.66s) | {"domain": "calendar", "operation": "create"} (1.35s) | {"domain": "calendar", "operation": "create", "target": {"date": "22/12/2026", "time": "8:00 - 9:00"}, "change": "tập piano"} (6.38s) | {"domain": "calendar", "operation": "create", "target": "tập piano", "change": "22/12/2026 8:00 - 9:00"} (4.93s) | LLMError: timeout (8.02s) | C đưa ngày giờ vào target dạng object; D giữ target và giờ đúng. |
| 8 | Dời lịch Luyện phát âm e69656 sang 11 giờ sáng | calendar/update | Vui lòng cung cấp thêm thông tin để tôi có thể giúp bạn dời lịch. Bạn muốn dời lịch **"Luyện phát âm e69656"** sang **11 giờ sáng** vào **ngày nào**? Nếu bạn cu (6.06s) | {"domain": "calendar", "operation": "update"} (2.26s) | {"domain": "calendar", "operation": "update", "target": "Luyện phát âm e69656", "change": "11 giờ sáng"} (4.53s) | {"domain": "calendar", "operation": "update", "target": "Luyện phát âm e69656", "change": "11 giờ sáng"} (4.13s) | LLMError: timeout (8.02s) | C/D giữ đúng tên và 11 giờ; E chưa đóng JSON trong deadline. |
| 9 | Đổi tên lịch Luyện phát âm e69656 thành Luyện nói | calendar/update | Bạn muốn tôi thực hiện hành động đổi tên một lịch có mã là **e69656** thành **Luyện nói** phải không? Tuy nhiên, tôi là một mô hình ngôn ngữ AI và **tôi không c (7.80s) | {"domain": "calendar", "operation": "update"} (2.20s) | {"domain": "calendar", "operation": "update", "target": "Luyện phát âm e69656", "change": "Luyện nói"} (4.29s) | {"domain": "calendar", "operation": "update", "target": "Luyện phát âm e69656", "change": "Luyện nói"} (4.00s) | {"scope": "out_of_scope"} (7.98s) | C/D giữ đúng tên cũ và tên mới; E out_of_scope. |
| 11 | Hủy lịch Luyện phát âm e69656 | calendar/delete | Tôi xin lỗi, tôi không có khả năng truy cập vào lịch cá nhân hoặc các hệ thống đặt lịch của bạn để thực hiện việc hủy lịch. Để hủy lịch "Luyện phát âm e69656",  (7.89s) | {"domain": "calendar", "operation": "delete"} (2.19s) | {"domain": "calendar", "operation": "delete", "target": "Luyện phát âm e69656"} (3.58s) | {"domain": "calendar", "operation": "delete", "target": "Luyện phát âm e69656"} (3.38s) | LLMError: timeout (8.01s) | C/D giữ target và thao tác xóa; E timeout sau khi bắt đầu đúng hướng. |
| 14 | Đổi nhắc nhở lịch Luyện phát âm e69656 thành trước 30 phút | reminder/update | Bạn muốn thay đổi lời nhắc lịch "Luyện phát âm e69656" thành **báo trước 30 phút** phải không? Để tôi có thể giúp bạn thực hiện việc này, bạn vui lòng cho tôi b (8.00s) | {"domain": "reminder", "operation": "update"} (2.25s) | {"domain": "reminder", "operation": "update", "target": "Luyện phát âm e69656", "change": "trước 30 phút"} (4.61s) | {"domain": "reminder", "operation": "update", "target": "Luyện phát âm e69656", "change": "trước 30 phút"} (4.26s) | LLMError: timeout (8.02s) | C/D giữ đúng lịch và offset 30 phút; E timeout. |
| 18 | Hoàn thành công việc Hoàn thành báo cáo Capstone | task/complete | Để giúp bạn hoàn thành báo cáo Capstone một cách hiệu quả nhất, tôi cần thêm thông tin chi tiết về dự án của bạn. "Hoàn thành báo cáo Capstone" là một mục tiêu  (7.57s) | {"domain": "task", "operation": "complete"} (1.21s) | {"domain": "task", "operation": "complete", "target": "báo cáo Capstone"} (3.06s) | {"domain": "task", "operation": "complete", "target": "báo cáo Capstone"} (2.88s) | LLMError: timeout (8.02s) | A xem là nhờ làm việc, C/D đúng action nhưng rút tên mất phần đầu; E timeout. |
| 19 | Mở lại công việc Hoàn thành báo cáo Capstone | task/reopen | Để giúp bạn "mở lại công việc Hoàn thành báo cáo Capstone" một cách hiệu quả nhất, tôi cần thêm một chút thông tin. Bạn đang ở giai đoạn nào của quá trình này?  (7.73s) | {"domain": "task", "operation": "reopen"} (2.23s) | {"domain": "task", "operation": "reopen", "target": "Hoàn thành báo cáo Capstone"} (3.28s) | {"domain": "task", "operation": "reopen", "target": "Hoàn thành báo cáo Capstone"} (3.14s) | LLMError: timeout (8.01s) | C/D đúng reopen và target; E timeout. |
| 26 | Làm cái kia đi | unknown/clarify | Bạn có thể cho mình biết "cái kia" mà bạn muốn mình làm là gì được không? 😊 Để mình có thể giúp bạn, bạn vui lòng cung cấp thêm thông tin chi tiết nhé, ví dụ nh (7.70s) | {"domain": "unknown", "operation": "clarify"} (1.32s) | {"domain": "unknown", "operation": "clarify"} (2.21s) | {"domain": "unknown", "operation": "clarify"} (2.05s) | {"scope": "ambiguous"} (3.49s) | Làm rõ hợp lý vì không có đối tượng có căn cứ. |
| 27 | Từ 8 giờ đến 9 giờ sáng | calendar/supplement | Bạn muốn đặt cuộc họp "gặp nhóm thiết kế" vào ngày 20/12/2026, từ 8:00 sáng đến 9:00 sáng, đúng không? (5.34s) | {"domain": "calendar", "operation": "update"} (2.91s) | {"domain": "calendar", "operation": "update", "target": {"date": "2026-12-20", "title": "gặp nhóm thiết kế", "starts_at": "08:00", "ends_at": "09:00"}} (9.05s) | {"domain": "calendar", "operation": "update", "target": "2026-12-20", "change": "starts_at: 08:00, ends_at: 09:00"} (5.59s) | LLMError: timeout (5.00s) | A hiểu hai mốc và draft; B/C/D đều dùng update thay supplement; E timeout. |

## Dispatcher cách ly

| # | Input | Kỳ vọng | Phản hồi |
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

## Fallback qua dispatcher sau khi phục hồi profile ổn định

| # | Input | Phản hồi | Timeout | Trạng thái draft |
|---:|---|---|---|---|
| 22 | Liệt kê kế hoạch của tôi | Không tìm thấy kế hoạch đã lưu. | — | không có draft Calendar |
| 23 | Hủy kế hoạch Ôn thi | Tôi chưa kịp phân tích yêu cầu. Bạn hãy chia nhỏ và nói từng phần nhé. | inference_ambiguous | không có draft Calendar |
| 25 | Tôi thường học piano vào buổi nào? | Tôi chưa thể xác minh thông tin ghi nhớ phù hợp lúc này. | inference_simple | không có draft Calendar |
| 26 | Làm cái kia đi | Tôi chưa hiểu rõ. Bạn muốn tôi làm gì? | — | không có draft Calendar |
| 31 | Tôi muốn dùng 8 giờ sáng làm mốc đầu, 9 giờ sáng làm mốc cuối | Tôi chưa hiểu phần bạn vừa nói. Bạn muốn bổ sung hay hủy lịch nháp? | inference_simple | giữ nguyên |
| 32 | Khung buổi sáng, chín giờ tới mười giờ | Tôi chưa hiểu phần bạn vừa nói. Bạn muốn bổ sung hay hủy lịch nháp? | — | giữ nguyên |
| 33 | 8 giờ sáng là giờ kết thúc hay bắt đầu? | Yêu cầu lịch vẫn đang chờ. Bạn hãy nói rõ muốn xác nhận hay hủy. | — | giữ nguyên |
| 34 | Phần tên cứ giữ, mốc mở đầu là 8 giờ sáng và mốc kết là 9 giờ sáng | Tôi chưa hiểu phần bạn vừa nói. Bạn muốn bổ sung hay hủy lịch nháp? | inference_simple | giữ nguyên |
