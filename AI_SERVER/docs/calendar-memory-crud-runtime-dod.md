# Tiêu chí nghiệm thu runtime Calendar và Memory CRUD

Cả 16 ca dưới đây có trạng thái **Chưa xác minh**. Mỗi ca dùng lời nói trên robot Xiaozhi đã xác thực và phản hồi được phát trên thiết bị. Ghi mã phiên và lượt để đối chiếu transcript cuối, trích xuất, trạng thái chờ, lệnh Backend, phản hồi thoại và kết quả truy vấn lại. Fixture mô phỏng có thể kiểm tra logic, còn nghiệm thu runtime cần bằng chứng từ thiết bị và Backend.

Chỉ tạo dữ liệu riêng cho lần kiểm thử qua API chính thức trong môi trường đã được phép. Ghi ID của từng bản ghi do lần kiểm thử tạo. UPDATE và DELETE chỉ áp dụng cho các ID đó. Với hồ sơ có sẵn trường tên hoặc nơi sống, dùng tài khoản kiểm thử có trường trống hoặc báo BLOCKED. Sau ngắt kết nối, xác thực lại cùng người dùng để kiểm tra dữ liệu đã ghi. Một câu đồng ý trong phiên mới không được thực thi yêu cầu chờ của phiên cũ. Dùng cơ chế đồng ý, xác thực và kiểm tra quyền hiện hành.

## Calendar

| ID | Input và trích xuất | Trạng thái chờ và thực thi | Output, dữ liệu và kết nối lại |
|---|---|---|---|
| CAL-C | Nói tạo lịch với tên riêng cho lần chạy, ngày địa phương và giờ bắt đầu, kết thúc. Giữ nguyên tên và tách thời gian ra khỏi tên. | Robot đọc lại tên và khung giờ. Chỉ xác nhận mới kích hoạt CREATE sau kiểm tra trùng lịch và xác nhận Backend. | Robot báo đã tạo khi Backend xác minh ID và lịch xuất hiện đúng khung giờ. Kết nối lại rồi hỏi lịch ngày đó, lịch vừa tạo xuất hiện đúng một lần. |
| CAL-R | Hỏi lịch của một ngày hoặc khung giờ chứa lịch vừa tạo. Ngày và khoảng thời gian được giải theo múi giờ người dùng. | Gọi truy vấn lịch trong phạm vi người dùng. Số lượt ghi bằng 0. | Robot đọc đúng tên và giờ từ Backend. Hỏi lại sau kết nối mới vẫn trả đúng lịch với cùng ngữ nghĩa thời gian. |
| CAL-U | Nói dời lịch vừa tạo, nêu đủ tên và giờ cũ cùng giờ mới. Tách đúng lịch đích và thay đổi được yêu cầu. | Nếu nhiều ứng viên, chọn rõ trước khi xác nhận. Robot đọc lại lịch đích và giờ mới. Kiểm tra phiên bản và xung đột theo luồng hiện hành. | Chỉ ID thử nghiệm đổi sang khung giờ mới. Robot báo cập nhật sau readback. Kết nối lại và xác minh khung giờ mới, cùng một ID và tên đã lưu. |
| CAL-D | Nói xóa lịch thử nghiệm theo tên và khung giờ đã xác minh. Chọn rõ nếu có nhiều ứng viên. | Robot đọc lại lịch sẽ xóa. Sau đồng ý, DELETE dùng đúng ID, phiên bản và proof của yêu cầu chờ. | Robot báo xóa sau khi đọc lại trạng thái xóa. Kết nối lại và xác minh lịch không còn trong danh sách của ngày đó. |

## Hồ sơ cá nhân

| ID | Input và trích xuất | Trạng thái chờ và thực thi | Output, dữ liệu và kết nối lại |
|---|---|---|---|
| PRO-C | Trên hồ sơ thử nghiệm có trường tên trống, nói ghi nhớ tên thử nghiệm. Trích đúng giá trị tên từ lời tự giới thiệu. | Robot đọc lại tên và hỏi đồng ý lưu. Sau xác nhận, CREATE ghi đúng trường tên của tài khoản. | Robot báo lưu sau phản hồi Backend. Kết nối lại, hỏi “Tôi tên là gì?” và xác minh đúng tên vừa lưu. |
| PRO-R | Hỏi “Tôi tên là gì?” trên tài khoản đã tạo tên thử nghiệm. Nhận diện truy vấn hồ sơ tên. | Gọi Backend đọc theo người dùng đã xác thực. Số lượt ghi bằng 0. | Robot đọc tên do Backend trả. Sau kết nối lại, hỏi lại và nhận cùng tên thử nghiệm. |
| PRO-U | Yêu cầu sửa tên hồ sơ thử nghiệm từ giá trị cũ sang tên mới. Trích đúng trường và giá trị thay thế. | Xác minh đúng mục hồ sơ và giá trị hiện tại rồi đọc lại trước/sau. Xác nhận mới được cập nhật ID thử nghiệm. | Readback trả giá trị tên mới cho ID đó và robot báo đã cập nhật. Kết nối lại rồi hỏi tên, nhận giá trị mới. |
| PRO-D | Yêu cầu xóa đúng mục tên vừa tạo trong hồ sơ thử nghiệm, nêu giá trị để xác định phạm vi. | Robot tóm tắt trường tên và giá trị được chọn. Chỉ xóa ID thử nghiệm có xác nhận tương ứng. | Xác minh qua Backend mục tên đã xóa. Kết nối lại và hỏi tên, robot không đọc tên đã xóa như thông tin hồ sơ đã lưu. |

## Sở thích

| ID | Input và trích xuất | Trạng thái chờ và thực thi | Output, dữ liệu và kết nối lại |
|---|---|---|---|
| PREF-C | **Ưu tiên.** Nói trên thiết bị “Hãy nhớ tôi thích chơi cầu lông”. Transcript cuối phải giữ ý định ghi nhớ của người nói và trích đúng sở thích “chơi cầu lông”. | Robot hỏi “Bạn có đồng ý để tôi lưu sở thích ‘chơi cầu lông’ không?” hoặc câu tương đương. Lượt đầu vào trạng thái chờ và có 0 lượt ghi. Sau “Đồng ý” cùng phiên, có đúng một CREATE. | Robot phát thông báo đã lưu sau khi Backend trả xác nhận đúng giá trị. Ghi nhận ID mục do lần chạy tạo. Kết nối lại rồi hỏi “Tôi thích gì?” để xác minh mục đã lưu vẫn đọc được. |
| PREF-R | Hỏi “Tôi thích gì?” sau khi đã có mục sở thích thử nghiệm cùng tài khoản. Nhận diện đúng nhóm sở thích. | Chỉ gọi đọc. Nếu đang có đề xuất khác, giữ nguyên ID và phiên bản đề xuất đó. | Robot đọc sở thích vừa tạo từ Backend. Kết nối lại và hỏi lại, mục đó vẫn xuất hiện trong phạm vi sở thích của người dùng. |
| PREF-U | Người dùng nói không còn thích một sở thích đã lưu và muốn bỏ sở thích đó. Xác định đúng mục cũ; không suy ra sở thích thay thế. | Dùng DELETE proposal, đọc lại đúng mục, yêu cầu xác nhận hiện có, xác minh proof, owner/device/session và revision trước khi gọi Backend. UPDATE preference phải bị chặn trước mutation. | Backend receipt và readback xác nhận đúng mục đã xóa; mục sở thích độc lập khác vẫn đọc được và vẫn dùng được cho Personalization. Muốn thêm sở thích mới thì thực hiện CREATE riêng với consent riêng. |
| PREF-D | Yêu cầu xóa một sở thích thử nghiệm theo giá trị đã lưu. Giải quyết lựa chọn nếu trùng tên. | Robot đọc lại đúng một mục. Chỉ DELETE khi đã chọn đúng ID thử nghiệm và đồng ý. | Backend xác minh mục bị xóa. Kết nối lại và hỏi sở thích, mục đã xóa không xuất hiện và các mục khác vẫn đọc được. |

Nếu tài khoản đã có sở thích “chơi cầu lông”, dùng tài khoản kiểm thử được phép chưa có mục đó. Nếu không bố trí được tài khoản phù hợp, ghi nhận BLOCKED cho lần kiểm thử chính xác câu trên và giữ nguyên dữ liệu có sẵn.

## Thói quen

| ID | Input và trích xuất | Trạng thái chờ và thực thi | Output, dữ liệu và kết nối lại |
|---|---|---|---|
| HAB-C | Nói “Hãy nhớ tôi thường đọc sách trước khi ngủ” trên tài khoản thử nghiệm chưa có mục đó. Giữ cụm thói quen và phân loại đúng nhóm. | Robot đọc lại “đọc sách trước khi ngủ” và hỏi đồng ý. Chỉ CREATE sau xác nhận cùng phiên. | Robot báo đã lưu sau xác nhận Backend. Kết nối lại rồi hỏi thói quen, đọc đúng mục mới và lưu ID làm bằng chứng. |
| HAB-R | Hỏi “Tôi thường làm gì?” sau khi có mục thử nghiệm. Nhận diện truy vấn thói quen. | Gọi đọc của đúng chủ thể. Số lượt ghi bằng 0. | Phản hồi đọc thói quen đã lưu. Sau kết nối lại, truy vấn trả đúng nội dung từ Backend. |
| HAB-U | Yêu cầu bổ sung chi tiết cho thói quen đọc sách thử nghiệm. Giữ giá trị gốc và phần mới thành hai nội dung riêng khi trích xuất. | Chọn đúng mục và chế độ bổ sung. Xác minh nội dung trước/sau rồi xin đồng ý trước UPDATE. | Readback xác minh nội dung cũ và chi tiết mới của mục thử nghiệm. Kết nối lại, nghe robot đọc nội dung đã bổ sung. |
| HAB-D | Nói xóa đúng thói quen thử nghiệm theo nội dung đã lưu. Giữ phạm vi là một mục. | Robot đọc lại thói quen được chọn. Chỉ DELETE sau xác nhận đúng ID của lần thử nghiệm. | Robot báo xóa sau khi Backend xác minh. Kết nối lại, hỏi thói quen và xác minh mục đã xóa không còn xuất hiện. |
