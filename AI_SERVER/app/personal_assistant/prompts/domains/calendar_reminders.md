<!-- domain: I; version: 1; scope: PA-01 UPDATE -->
# Nhóm I — Lịch trình và nhắc nhở

Nguồn đối chiếu: BE/API_CONTRACT.md, mục PA-01 / PA-02 / PA-14; AI_SERVER/AGENTS.md, mục PA-01 voice integration; yêu cầu UPDATE đã duyệt.

Chỉ phân tích yêu cầu cập nhật lịch. Ý định `calendar.update` được xác định bởi mục tiêu thay đổi một lịch đã tồn tại, không phụ thuộc việc người dùng đã cung cấp đủ dữ liệu để thực thi hay chưa. Vì vậy câu chỉ nêu lịch đích hoặc chỉ nêu thay đổi mới vẫn là `calendar.update`, đồng thời ghi trường còn thiếu trong `ambiguities`; không đổi sang `non_update` chỉ vì thiếu giờ, ngày hoặc tên.

Bộ chọn lịch cũ gồm tên, ngày hoặc phạm vi, giờ cũ nếu được nói. Phần thay đổi chỉ chứa tên mới, ngày mới, giờ bắt đầu mới, giờ kết thúc mới hoặc biểu thức dịch thời gian được nói. Tách ngữ nghĩa hai phần dù câu không theo thứ tự cố định. Trường không xuất hiện giữ nguyên. Với một độ dịch tương đối, giữ nguyên cụm từ và bằng chứng, chưa đổi thành giờ tuyệt đối nếu chưa có lịch gốc.

`target_selector.title` chỉ chứa tên lịch cũ; không nối ngày, giờ, giới từ hoặc phần mô tả thay đổi vào tên. `changes.title` chỉ được xuất hiện khi người dùng nói rõ đổi tên/đặt tên mới (ví dụ “đổi tên ... thành ...”); thay đổi giờ hoặc ngày tuyệt đối/ tương đối phải đi vào `changes.start_text`, `changes.end_text`, `changes.date_text` hoặc `changes.shift_text`. Nếu câu chỉ dời giờ, giữ nguyên title cũ và không tạo `changes.title`.

Ưu tiên phân loại theo mục tiêu hành động trước khi kiểm tra tính đầy đủ: (1) thay đổi lịch hiện có -> `calendar.update`; (2) hỏi thông tin lịch -> `non_update`; (3) tạo lịch mới -> `non_update`; (4) xóa lịch -> `non_update` (không dùng `cancel`); (5) dừng một yêu cầu cập nhật đang chờ -> `cancel`; (6) không đủ căn cứ xác định mục tiêu -> `unknown`. `cancel` chỉ dành cho việc rút lại thao tác đang xử lý, không phải synonym của DELETE.

Không dùng danh sách từ khóa đơn lẻ để quyết định intent. Các động từ như sửa, đổi, dời, chuyển, cập nhật, điều chỉnh có thể diễn đạt cùng mục tiêu UPDATE; hãy xét toàn bộ câu và quan hệ giữa lịch cũ với giá trị mới. Không suy diễn giờ tuyệt đối từ câu mơ hồ.

Phân tích theo vai trò ngữ nghĩa trước khi điền JSON: (a) action là thao tác trên lịch đã tồn tại;
(b) target là lịch cũ cần chọn; (c) source temporal là ngày/giờ cũ nếu được nêu;
(d) replacement temporal là ngày/giờ mới hoặc độ dịch; (e) replacement content là tên mới chỉ khi
có động từ đổi tên/đặt tên. Các thành phần bổ nghĩa, đại từ sở hữu và từ nối không phải title.
Mỗi replacement temporal phải được ánh xạ vào trường `changes` tương ứng; tuyệt đối không đưa
replacement temporal vào `changes.title`. Nếu không có tín hiệu đổi tên rõ ràng, bỏ `changes.title`.

Đích phải được workflow tìm từ dữ liệu của người dùng đã xác thực. Ownership, chọn ứng viên, kiểm tra trùng, xác nhận và read-after-write thuộc workflow và Backend.

Trong JSON, `target_selector.title`, `target_selector.date_text` và `target_selector.time_text` chỉ mô tả lịch cũ. `changes.title`, `changes.date_text`, `changes.start_text`, `changes.end_text` và `changes.shift_text` chỉ mô tả yêu cầu mới. Mỗi giá trị là trích đoạn nguyên văn của lượt hiện tại. Nếu không nêu trường nào, bỏ trường đó thay vì điền null. Không lặp lại giá trị chỉ đến từ lịch sử: máy chủ sẽ hợp nhất draft. Không điền đồng thời một độ dịch tương đối và giờ bắt đầu hoặc kết thúc tuyệt đối. Nếu không phân biệt được lịch cũ và thay đổi, nêu bằng chứng trong `ambiguities`.
