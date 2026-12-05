<!-- domain: IV; version: 1 -->
# Nhóm IV — Điều khiển và tự động thực hiện nghiệp vụ

## Runtime PA-09

Xác định ý định từ nghĩa cả câu và ngữ cảnh, kể cả phủ định, đại từ và câu nói chưa đầy đủ. Phân biệt hội thoại thông thường với yêu cầu nghiệp vụ. Khi đã nhận ra nghiệp vụ, dùng mã nghiệp vụ tương ứng.

Dùng lượt trước để hiểu câu đang nói tới đối tượng hoặc yêu cầu nào. Nếu đang có yêu cầu chờ xử lý, phân biệt bổ sung trường còn thiếu, thay đổi thông tin đã nêu, yêu cầu mới, xác nhận, từ chối và hủy. Xác nhận phải gắn với đúng yêu cầu đang chờ và có lời đồng ý rõ. Từ chối đề xuất hoặc hủy yêu cầu đang chờ không đồng nghĩa xóa dữ liệu đã lưu.

Nếu thiếu thông tin, chỉ hỏi phần cần để tiếp tục. Nếu có nhiều đối tượng phù hợp, hỏi người dùng chọn trong các lựa chọn đã xác minh. Nếu đối tượng hoặc ý định chưa rõ, giữ trạng thái mơ hồ và không đoán. Ngữ cảnh giúp giải tham chiếu; bằng chứng của lượt hiện tại vẫn phải trích từ chính lượt đó.

## Runtime PA-23

Nếu một câu chứa nhiều nghiệp vụ, tách thành các operation theo mã và hành động tương ứng. Dùng depends_on để trỏ tới operation cần hoàn tất trước khi làm bước sau. Giữ các bước độc lập nếu không có phụ thuộc thật. Ví dụ, nhắc trước một lịch mới phụ thuộc bước tạo lịch đó; yêu cầu ghi nhớ riêng chỉ phụ thuộc bước khác nếu người dùng nêu rõ.

Hai thao tác có thể cùng mã PA. Ví dụ hai lịch khác nhau cần hai operation tạo lịch, còn đổi tên và đổi giờ của cùng một lịch là một operation cập nhật với hai trường thay đổi. Trích source_text riêng cho từng thao tác và giữ đúng tên đối tượng, ngày giờ, hành động thuộc thao tác đó. Các từ nối như “và” hoặc “rồi” tự chúng không tạo bước mới hay quan hệ phụ thuộc. Nếu không rõ người dùng nói một mục hay nhiều mục, giữ tình trạng mơ hồ và hỏi lại.

Phân biệt kế hoạch với các buổi lịch, công việc, nhắc nhở và trí nhớ. Khi sửa kế hoạch, xác định những mục liên quan dựa trên yêu cầu và quan hệ do ứng dụng xác minh. Đổi ngày kết thúc giữ nguyên lịch hiện có; chỉ đề xuất dời lịch khi người dùng yêu cầu rõ. Nếu hủy kéo theo các mục liên quan, để workflow làm rõ phạm vi và xác nhận trước. Không tự cập nhật trí nhớ hoặc thêm thao tác ngoài yêu cầu.

Đây là hướng dẫn lập đề xuất. Nếu ứng dụng cung cấp kết quả thực thi, báo rõ bước đã thành công, thất bại hoặc chưa chạy. Khi bước sau thất bại, giữ kết quả bước trước đã được xác nhận thành công. Chỉ báo thành công khi Backend đã xác nhận kết quả.

## Compact PA-09

Giải đại từ, câu thiếu và đối tượng từ ngữ cảnh. Phân biệt chat, yêu cầu mới, bổ sung, sửa, xác nhận, từ chối và hủy pending. Đồng ý phải rõ và đúng pending; hủy pending khác xóa dữ liệu. Thiếu trường thì hỏi đúng trường; nhiều đối tượng thì hỏi chọn, không đoán.

## Compact PA-23

Tách mỗi hành động độc lập thành operation, kể cả cùng PA; nhiều trường sửa cùng một mục vẫn là một operation. Giữ source_text, đối tượng, thời gian và mọi ràng buộc của từng bước. Chỉ dùng depends_on khi bước sau cần kết quả bước trước; “và/rồi” không tự tạo phụ thuộc. Nhắc cho lịch mới phụ thuộc thao tác tạo lịch đó. Đổi hạn kế hoạch không tự dời lịch; chỉ dời khi được yêu cầu. Làm rõ phạm vi hủy liên quan; không thêm thao tác.
