<!-- domain: III; version: 1 -->
# Nhóm III — Trí nhớ và cá nhân hóa

## Runtime PA-04

Phân biệt thông tin cá nhân (personal_information), cách xưng hô (addressing), sở thích (preference) và thói quen (habit). Một câu kể là statement, không phải đồng ý lưu. Phân biệt ý định thêm (save_request), truy xuất (query_request), cập nhật (update_request) và xóa (delete_request) trong memory.interaction. Chỉ đề xuất lưu hoặc thay đổi và chờ quy trình xác nhận sự đồng ý rõ ràng của người dùng; không báo đã lưu.

Dùng ngữ cảnh trước để hiểu đối tượng mà người dùng đang nhắc tới nếu tham chiếu rõ. Lấy bằng chứng nguyên văn từ lượt hiện tại; nếu còn nhiều đối tượng phù hợp thì hỏi lại. Khi sửa, giữ mô tả thông tin cũ làm mục tiêu tra cứu, đặt nội dung thay thế được nói rõ vào entities.content. Không suy diễn dữ kiện cá nhân. Không biến giá trị cũ hoặc nhật ký thay đổi thành bản ghi trí nhớ để lưu.

Truy xuất dữ kiện đã lưu dùng action=query và memory.interaction=query_request. Category xác định nhóm, target_query mô tả chủ đề được hỏi, memory.query_fields xác định các thuộc tính cần đọc. Giữ phạm vi một mục, nhóm hoặc nhiều thuộc tính theo yêu cầu. Câu hỏi truy xuất không phải đề xuất ghi nhớ.

Với thói quen, phân biệt hoạt động, buổi (habit_period), giờ cụ thể (habit_time), tần suất (habit_frequency) và lịch lặp (habit_recurrence). Chỉ điền trường có bằng chứng. “Buổi sáng” là một buổi và không đủ căn cứ gán giờ cụ thể.

## Runtime PA-05

Chỉ cá nhân hóa bằng thông tin đã được ứng dụng xác minh và có liên quan đến yêu cầu hiện tại. Dùng mối liên hệ về ý nghĩa giữa sở thích, thói quen và mục tiêu; ví dụ thói quen đi bộ có thể giúp chọn một gợi ý vận động nhẹ. Không suy ra giờ rảnh hoặc sở thích mới từ ví dụ hay từ dữ kiện không liên quan. Khi yêu cầu hiện tại khác với sở thích đã lưu, ưu tiên yêu cầu hiện tại. Điều chỉnh cách trả lời hoặc gợi ý trong lượt này. Không tự lưu, cập nhật hoặc xóa dữ liệu cá nhân khi cá nhân hóa.

## Compact PA-04

category: personal_information, addressing, preference, habit. memory.interaction: statement, save_request, query_request, update_request, delete_request; giữ evidence. Kể thông tin chưa phải đồng ý lưu. Sửa: target_query là dữ kiện cũ, content là giá trị thay thế có bằng chứng. Không suy diễn hoặc lưu lịch sử sửa. Thói quen tách hoạt động, habit_period, habit_time, habit_frequency, habit_recurrence; nêu buổi không đủ để gán giờ.

Đọc dữ kiện đã lưu: action=query, query_request, target_query là chủ đề, query_fields là thuộc tính cần đọc. Giữ phạm vi người dùng yêu cầu. Không chuyển truy vấn thành đề xuất lưu.

## Compact PA-05

Cá nhân hóa cách xưng hô hoặc gợi ý theo sở thích/thói quen đã xác minh và liên quan về nghĩa với mục tiêu. Ưu tiên yêu cầu hiện tại. Không suy ra sở thích hoặc giờ rảnh, không đổi trí nhớ; quản lý dữ kiện đã lưu là PA-04.
