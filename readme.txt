AIVA-IoT | HƯỚNG DẪN CÀI ĐẶT VÀ BÀN GIAO MÃ NGUỒN
===================================================

1. Phạm vi và thứ tự cài đặt

AIVA-IoT là trợ lý cá nhân tiếng Việt cho robot ESP32-S3. Robot gửi âm thanh
qua WebSocket. AI Server nhận dạng lời nói, gọi mô hình ngôn ngữ, tổng hợp
giọng nói và gọi API nghiệp vụ của Backend. Website cho phép quản lý robot,
hội thoại, kế hoạch, công việc, ghi nhớ, lịch và nhắc nhở.

Bắt đầu với một máy Windows. Cài công cụ ở mục 2, chọn MỘT phương án MySQL
ở mục 3, cài thư viện, tạo các file cấu hình, tải model, sau đó chạy run.bat.
Các lệnh dưới đây dùng PowerShell tại thư mục chứa run.bat, trừ khi có ghi khác.
Không chạy từ bên trong file nén. Nên dùng đường dẫn ngắn, tránh dấu ! và %.

  BE/                  NestJS 11, truy vấn SQL qua mysql2/promise
  AI_SERVER/           Python, FastAPI, STT, LLM, TTS và gateway
  frontend/next-app/   Next.js 16.4.6, React 19.3.1, giao diện chính
  frontend/            Giao diện Python Streamlit và tài nguyên robot
  xiaozhi-esp32/       Firmware, cấu hình bo mạch, tài liệu, hai bộ nạp gốc
  database/            Compose, DDL 40 bảng, seed và công cụ MySQL Docker
  database_schema.sql  SQL gộp tương ứng để cài mới bằng MySQL bên ngoài
  run.bat              Điểm khởi chạy ứng dụng trên Windows

2. Chuẩn bị máy

Windows 11 x64, SSD có chỗ trống cho thư viện, bộ nhớ đệm và model.
Khuyến nghị 16 GB RAM trở lên, 32 GB nếu chạy nhiều dịch vụ cùng lúc.
VRAM phụ thuộc model, lượng tử hóa và độ dài ngữ cảnh. CPU có thể chậm.
Robot cần đúng bo ESP32-S3, cáp USB truyền dữ liệu, micro, loa và Wi-Fi.
Đây là cấu hình gợi ý, chưa đo cấu hình tối thiểu trên mọi thiết bị.

Cài Node.js 22 LTS hoặc 24 LTS kèm npm, Python 3.12 x64 kèm py launcher
và pip, MySQL hoặc Docker nếu cần. Mở lại terminal sau cài đặt.
  https://nodejs.org/en/download
  https://www.python.org/downloads/windows/
  https://dev.mysql.com/downloads/mysql/
  https://docs.docker.com/desktop/setup/install/windows-install/
  https://learn.microsoft.com/windows/wsl/install
  https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/get-started/
Kiểm tra bằng node --version, npm.cmd --version, py -3.12 --version.
Nếu cần biên dịch module native Windows, cài Visual Studio Build Tools
với Desktop development with C++ từ https://visualstudio.microsoft.com/downloads/

3. MySQL – chọn A hoặc B

Tên database mà Backend chấp nhận là aiva_iot. Dùng InnoDB, utf8mb4, UTC.
Không nhập file SQL lên database đang có dữ liệu. Không gửi file data,
mật khẩu, Docker volume hoặc image cùng mã nguồn.

A. MySQL bên ngoài hoặc MySQL cài trực tiếp

Nếu quản trị viên đã chuẩn bị aiva_iot, lấy địa chỉ, port, tài khoản và
quyền truy cập, bỏ qua toàn bộ bước tạo mới. Dùng kết nối riêng hoặc
tunnel bảo mật cho máy chủ từ xa. Không mở cổng 3306 ra Internet.

Chỉ trên instance mới, do người cài đặt quản lý, mở MySQL client tại thư
mục gốc bằng tài khoản có quyền tạo schema. Ví dụ máy cục bộ cổng 3306:
  mysql --default-character-set=utf8mb4 -h 127.0.0.1 -P 3306 -u root -p
Trong mysql> chạy từng dòng sau. Nếu aiva_iot đã tồn tại, dừng trước SOURCE.
  SHOW DATABASES LIKE 'aiva_iot';
  SOURCE database_schema.sql
  USE aiva_iot;
  SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE();
  SELECT code FROM roles;
  SELECT code FROM ai_providers;
Kỳ vọng 40 bảng, hai role ADMIN, USER và ba provider LOCAL, OPENAI, GEMINI.
Nếu SOURCE không tìm thấy file, dùng đường dẫn đầy đủ với dấu /.
Tạo riêng user ứng dụng với mật khẩu mới, thay phần trong dấu < >.
  CREATE USER 'aiva_runtime'@'localhost' IDENTIFIED BY '<mat_khau_moi>';
  GRANT SELECT,INSERT,UPDATE,DELETE ON aiva_iot.* TO 'aiva_runtime'@'localhost';
  EXIT
Điều chỉnh host theo máy Backend được phép truy cập nếu dùng máy khác.
Không dùng root trong BE/.env. Bản SQL gộp chỉ dùng một lần cho cài mới.

B. Docker Desktop trên Windows, Linux containers, Compose v2

Compose dùng image chính thức mysql:8.4.13, chỉ bind 127.0.0.1:13306
vào 3306, lưu dữ liệu trong named volume mysql_data. Kiểm tra docker version
và docker compose version. Công cụ manage.py dùng Docker Desktop Linux
Engine trên Windows, không dùng TCP hoặc BE/.env để khởi tạo.
  https://hub.docker.com/_/mysql

Tạo một lần mã instance và hai mật khẩu khác nhau. Lưu mã instance cùng
mật khẩu runtime trong trình quản lý mật khẩu, không lưu chúng trong source.
Đặt mật khẩu root là chuỗi ngẫu nhiên 32 byte dạng base64url không padding
trong file một dòng UTF-8 không BOM bên ngoài source, chỉ tài khoản cài đặt
được đọc. Ví dụ tạo file lần đầu, không ghi đè file đã tồn tại:
  $env:DB_MODE='docker'
  $env:AIVA_INSTANCE=[guid]::NewGuid().ToString('N')
  $env:AIVA_ROOT_FILE=Join-Path $HOME ("aiva-root-"+$env:AIVA_INSTANCE+".txt")
  if (Test-Path $env:AIVA_ROOT_FILE) { throw 'File da ton tai' }
  [IO.File]::WriteAllText($env:AIVA_ROOT_FILE,(node -p "require('crypto').randomBytes(32).toString('base64url')"),[Text.Encoding]::ASCII)
  $env:AIVA_RUNTIME_PASSWORD=node -p "require('crypto').randomBytes(32).toString('base64url')"
  $project="aiva_$env:AIVA_INSTANCE"
  docker compose -p $project -f database/compose.yaml config --quiet
  docker compose -p $project -f database/compose.yaml up -d --wait
  docker compose -p $project -f database/compose.yaml ps
  py -3.12 database/manage.py init-db
  py -3.12 database/manage.py verify-schema

Dùng chính giá trị AIVA_RUNTIME_PASSWORD làm DB_PASSWORD trong BE/.env,
DB_USER=aiva_runtime và DB_PORT=13306. Có thể chép giá trị nội bộ bằng
Set-Clipboard $env:AIVA_RUNTIME_PASSWORD rồi xóa clipboard sau khi dán.
Không đặt tài khoản root trong Backend. Không tạo lại mật khẩu khi dùng
volume cũ. Khi mở terminal mới, khôi phục DB_MODE, AIVA_INSTANCE, đường dẫn
AIVA_ROOT_FILE và $project theo đúng lần cài đầu. Khởi động lại bằng lệnh
up bên trên. Dừng bằng docker compose -p $project -f database/compose.yaml stop
Không dùng down -v nếu muốn giữ dữ liệu. Không chạy thêm SOURCE ở phương án B.

manage.py đọc database/schema/001_initial_schema.sql và
database/seeds/001_system_data.sql, ghi checksum vào schema_migrations.
Kết quả dự kiến là 40 bảng nghiệp vụ và một bảng lịch sử. Nếu khởi tạo dở,
checksum khác hoặc đối chiếu DDL thất bại, dừng và kiểm tra đúng instance.
Không sửa trực tiếp ledger hoặc chạy lại các migration lịch sử để bù lỗi.
BE/src/database/ giữ DBML, baseline V1.5 và migration cũ để tham khảo,
nâng cấp có kiểm soát. Không chạy npm run migration:run hoặc migration:calendar
trên schema 40 bảng. run.bat không tự tạo schema.

4. Cài thư viện

  npm.cmd ci --prefix BE
  npm.cmd ci --prefix frontend/next-app
  py -3.12 -m venv AI_SERVER\.venv
  .\AI_SERVER\.venv\Scripts\python.exe -m pip install -U pip
  .\AI_SERVER\.venv\Scripts\python.exe -m pip install -r AI_SERVER\requirements-windows.txt

requirements-windows.txt tham chiếu requirements-dev.txt và requirements.txt.
Các phiên bản được khai báo gồm FastAPI 0.159.1, Uvicorn 0.54.0,
faster-whisper 1.2.1, piper-tts 1.8.0. Giữ nguyên lockfile khi dùng npm ci.
Nếu dùng Streamlit, cài môi trường riêng:
  py -3.12 -m venv frontend\.venv
  .\frontend\.venv\Scripts\python.exe -m pip install -r frontend\requirements.txt

5. Tạo cấu hình riêng của máy

Tạo file văn bản UTF-8 đúng tên, tránh phần mở rộng .txt bị ẩn. Mỗi dòng
là TEN_BIEN=gia_tri. Tự thay tất cả phần <...>. Không commit các file này.
Tạo chuỗi bí mật độc lập bằng cách chạy lại lệnh sau cho từng khóa:
  node -p "require('crypto').randomBytes(32).toString('base64url')"
Kết quả 43 ký tự. Không dùng cùng một giá trị cho JWT, mã hóa và các dịch vụ.
Chỉ sao chép cùng giá trị giữa hai đầu của đúng một kết nối.

5.1. BE/.env

  NODE_ENV=development
  HOST=127.0.0.1
  PORT=3000
  DB_HOST=127.0.0.1
  DB_PORT=3306
  DB_NAME=aiva_iot
  DB_USER=aiva_runtime
  DB_PASSWORD=<mat_khau_runtime>
  DB_CONNECTION_LIMIT=10
  JWT_ACCESS_SECRET=<khoa_1>
  JWT_REFRESH_SECRET=<khoa_2>
  APP_ENCRYPTION_KEY=<khoa_3>
  ACCESS_TOKEN_TTL_SECONDS=900
  REFRESH_TOKEN_TTL_SECONDS=2592000
  CORS_ORIGINS=http://127.0.0.1:3100,http://localhost:3100,http://localhost:8501
  ADMIN_SEED_ENABLED=false
  DEVICE_AUTH_CONTRACT_APPROVED=true
  AI_CONFIG_CONTRACT_APPROVED=true
  AI_QUOTA_CONTRACT_APPROVED=true
  AI_DEVICE_SERVICE_TOKEN=<khoa_4>
  AI_CONFIG_SERVICE_TOKEN=<khoa_5>
  AI_QUOTA_SERVICE_TOKEN=<khoa_6>
  AI_TOOL_SERVICE_TOKEN=<khoa_7>
  AI_SERVER_WEB_TOKEN=<khoa_8>
  VOICE_MUTATION_SECRET=<khoa_9>
  AI_SERVER_LOCAL_URL=http://127.0.0.1:8002
  AI_SERVER_URL=http://127.0.0.1:8000
  CALENDAR_WRITES_ENABLED=false
  WEB_CHAT_REQUIRED_TOOLS=false

Đổi DB_PORT thành 13306 nếu dùng Docker. Chỉ bật ghi lịch và công cụ AI
khi đã cấu hình quyền, token và luồng xác nhận tương ứng.
Lần đầu trên DB mới, đặt ADMIN_SEED_ENABLED=true, thêm ADMIN_EMAIL,
ADMIN_PASSWORD và ADMIN_DISPLAY_NAME do người triển khai chọn. Khởi động
Backend, kiểm tra tài khoản, sau đó tắt seed, bỏ ba giá trị và khởi động lại.
Không có mật khẩu Admin dùng chung. Không đổi APP_ENCRYPTION_KEY tùy tiện.
Để gửi OTP, cấu hình SMTP_HOST, SMTP_PORT, SMTP_SECURE, SMTP_USER,
SMTP_PASS và SMTP_FROM theo nhà cung cấp thư. Không dùng tài khoản demo
của giao diện Streamlit làm thông tin xác thực cho Backend.

5.2. frontend/next-app/.env.local

  AIVA_BACKEND_URL=http://127.0.0.1:3000

AIVA_CHAT_PROVIDER_ID chỉ đặt khi có ID provider hợp lệ. Nếu triển khai
sau proxy HTTPS, cấu hình AIVA_PUBLIC_ORIGIN và AIVA_COOKIE_SECURE tương ứng.

5.3. AI_SERVER/.env và AI_SERVER/.env.local

Ghi khối kết nối này vào cả hai file. Dùng đúng khóa tương ứng từ BE/.env.
  AI_SERVER_BACKEND_MODE=integrated
  AI_SERVER_BACKEND_URL=http://127.0.0.1:3000
  AI_SERVER_BACKEND_ALLOW_LOCAL_HTTP=true
  AI_SERVER_BACKEND_DEVICE_TOKEN=<khoa_4>
  AI_SERVER_BACKEND_CONFIG_TOKEN=<khoa_5>
  AI_SERVER_BACKEND_QUOTA_TOKEN=<khoa_6>
  AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN=<khoa_7>
  AI_SERVER_WEB_TOKEN=<khoa_8>
  AI_SERVER_MEMORY_CONFIRMATION_SECRET=<khoa_9>

Thêm vào AI_SERVER/.env cho dịch vụ 8000 và gateway:
  AI_SERVER_HOST=127.0.0.1
  AI_SERVER_PORT=8000
  AI_SERVER_RELOAD=false
  AI_SERVER_LOG_LEVEL=info
  AI_SERVER_GATEWAY_PUBLIC_HOST=<ten_mien_gateway_cua_ban>

Dùng tên DNS không có https:// hoặc đường dẫn. Khi chưa triển khai robot,
có thể dùng gateway.example.invalid làm tên tạm. Không dùng địa chỉ máy
của nhóm còn trong mã firmware. Nếu dùng OpenAI hoặc Gemini ngoài luồng
local, cần tự cấu hình OPENAI_API_KEY hoặc GEMINI_API_KEY và model phù hợp.
Không cần cấp khóa cloud để tải các model local.

Thêm vào AI_SERVER/.env.local cho dịch vụ 8002:
  AI_RUNTIME=local
  LOCAL_LLM_BASE_URL=http://127.0.0.1:8001/v1
  LOCAL_LLM_API_KEY=<khoa_10>
  LOCAL_LLM_TIMEOUT_SECONDS=90
  LOCAL_LLM_CONNECT_TIMEOUT_SECONDS=5
  LOCAL_LLM_MAX_RETRIES=1
  LOCAL_LLM_MAX_OUTPUT_CHARS=8000
  LOCAL_LLM_MAX_CONTEXT_TOKENS=8192
  LOCAL_STT_ENGINE=faster-whisper
  LOCAL_STT_MODEL=Systran/faster-whisper-small
  LOCAL_STT_LANGUAGE=vi
  LOCAL_STT_DEVICE=cpu
  LOCAL_STT_COMPUTE_TYPE=int8
  LOCAL_STT_TIMEOUT_SECONDS=30
  LOCAL_STT_VAD_MIN_SILENCE_MS=2000
  LOCAL_NATIVE_TOOLS_ENABLED=true
  LOCAL_NATIVE_TOOL_CHOICE=required
  CALENDAR_VOICE_WRITES_ENABLED=false
  AI_SERVER_ROBOT_ENABLED=true
  AI_SERVER_ROBOT_AI_MODE=local
  AI_SERVER_ROBOT_ENERGY_THRESHOLD=300
  AI_SERVER_ROBOT_ALLOWED_NETWORKS=["127.0.0.0/8","::1/128"]
  AI_SERVER_ROBOT_TOKEN=<khoa_11>

Không thêm khoảng trắng trước tên biến. Dùng khóa local dạng base64url
không có dấu nháy hoặc dấu = đệm để run.bat đọc được. Token robot phục vụ
cấu hình local, không thay thế thông tin xác thực riêng của từng thiết bị.

6. Model và cấu hình phần cứng

Đặt mọi model, binary và cache ngoài thư mục nộp. Tải llama.cpp cho
Windows x64 từ https://github.com/ggml-org/llama.cpp/releases
Giải nén đủ DLL đi kèm, ví dụ vào C:\AIVA-tools\llama. Chọn đúng bản
CPU, CUDA hoặc Vulkan cho máy. Không đổi tên model khác để giả lập model cũ.

STT dùng https://huggingface.co/Systran/faster-whisper-small
Cho phép tải ở lần đầu có mạng hoặc tải trước vào cache bằng lệnh:
  .\AI_SERVER\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-small')"
Nếu dùng thư mục cache riêng, khai báo LOCAL_STT_CACHE_DIR trong .env.local.

TTS dùng Piper tiếng Việt, tải cả hai file sau:
  https://huggingface.co/rhasspy/piper-voices/resolve/main/vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx
  https://huggingface.co/rhasspy/piper-voices/resolve/main/vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx.json
Tạo thư mục và lưu đúng tên vào:
  $HOME\.cache\aiva-iot\piper\
Nếu lưu nơi khác, đặt LOCAL_TTS_MODEL_PATH và LOCAL_TTS_CONFIG_PATH bằng
đường dẫn đầy đủ trong AI_SERVER/.env.local. Không dùng $HOME trong file env.

LLM mặc định của launcher một máy:
  https://huggingface.co/ggml-org/gemma-4-E4B-it-GGUF/tree/main
Chọn gemma-4-E4B-it-Q4_0.gguf, không chọn file mtp. Đọc điều kiện sử dụng
của từng model. Ví dụ trong PowerShell, đặt biến tại cửa sổ sẽ chạy run.bat:
  $env:AIVA_LLAMA_SERVER='C:\AIVA-tools\llama\llama-server.exe'
  $env:AIVA_GGUF_MODEL='C:\AIVA-models\gemma-4-E4B-it-Q4_0.gguf'
  $env:AIVA_CONTEXT='16384'

CPU: dùng llama.cpp CPU, đặt $env:AIVA_GPU_LAYERS='0'. Giữ STT cpu/int8.
NVIDIA: dùng llama.cpp CUDA và driver phù hợp, đặt $env:AIVA_GPU_LAYERS='99'.
Đổi LOCAL_STT_DEVICE=cuda và LOCAL_STT_COMPUTE_TYPE=float16 khi có CUDA,
cuBLAS, cuDNN phù hợp phiên bản CTranslate2. Xem hướng dẫn tại
https://github.com/SYSTRAN/faster-whisper và https://developer.nvidia.com/cuda-downloads
Có thể giữ STT trên CPU nếu muốn dành VRAM cho LLM.

Intel Arc B580: dùng bản Vulkan và driver Intel từ
https://www.intel.com/content/www/us/en/download-center/home.html
Cấu hình B580 gốc dùng GGUF gemma4-12b-q4_k_m.gguf. Chưa xác định chính xác
repository và revision của file này. Cần lấy đúng file hoặc link gốc từ
người quản lý model trước khi tái hiện cấu hình 12B. Không có model trong
bản nộp. Khi đã có đúng file, đặt:
  $env:AIVA_LLAMA_SERVER='C:\AIVA-tools\llama-vulkan\llama-server.exe'
  $env:AIVA_GGUF_MODEL='C:\AIVA-models\gemma4-12b-q4_k_m.gguf'
  $env:AIVA_CONTEXT='8192'
  $env:AIVA_GPU_LAYERS='999'
  $env:AIVA_MODEL_ALIAS='gemma4-12b-q4_k_m'
Giữ STT cpu/int8 và Piper CPU. Đặt lại các biến nếu đổi profile.
Các đường dẫn trên là ví dụ. Các profile chưa được chạy thử toàn bộ trong
bản bàn giao. Nếu thiếu bộ nhớ, giảm số lớp GPU hoặc ngữ cảnh và chỉnh
LOCAL_LLM_MAX_CONTEXT_TOKENS tương ứng.

7. Khởi chạy, kiểm tra và dừng

Khởi động MySQL trước. Tại thư mục gốc, trong PowerShell đã khai báo biến:
  .\run.bat dry-run
  .\run.bat start
  .\run.bat status
dry-run kiểm tra một số file và in lệnh. status chỉ cho biết cổng đang
lắng nghe. Cần xem log từng cửa sổ và đợi model tải xong.
  Backend          http://127.0.0.1:3000/health
  Website          http://127.0.0.1:3100/login
  AI Cloud         http://127.0.0.1:8000/health (HTTPS nếu bật TLS)
  AI Local         http://127.0.0.1:8002/ready
  llama.cpp        http://127.0.0.1:8001/v1/models (cần Bearer token local)
  Robot gateway    127.0.0.1:8081 (đích proxy, không phải trang web)

Lệnh tương đương để chẩn đoán từng thành phần, mở riêng từng terminal
ở thư mục gốc. Không chạy trùng với run.bat:
  npm.cmd --prefix BE run start:dev
  npm.cmd --prefix frontend/next-app run dev -- --webpack
  .\run.bat _llama
  .\AI_SERVER\.venv\Scripts\python.exe AI_SERVER\scripts\run_dev.py
  .\AI_SERVER\.venv\Scripts\python.exe AI_SERVER\scripts\run_local.py
  .\AI_SERVER\.venv\Scripts\python.exe AI_SERVER\scripts\run_robot_gateway.py
Để biên dịch Backend và Next.js:
  npm.cmd --prefix BE run build
  npm.cmd --prefix frontend/next-app run build
Streamlit là giao diện riêng, không tự mở khi chạy run.bat:
  $env:AIVA_DATA_MODE='API'
  $env:AIVA_BACKEND_URL='http://127.0.0.1:3000'
  $env:AIVA_BACKEND_BASE_URL=$env:AIVA_BACKEND_URL
  Push-Location frontend
  .\.venv\Scripts\python.exe -m streamlit run app.py
  Pop-Location
Truy cập http://localhost:8501. Kiểm tra đăng nhập, tạo dữ liệu thử trên
database cài mới, tải lại trang và kiểm tra dữ liệu của chính tài khoản đó.
Kiểm tra âm thanh sau khi đã kết nối robot.

Dừng bằng Ctrl+C trong cửa sổ từng dịch vụ hoặc .\run.bat stop đối với
các cửa sổ do launcher mở. Kiểm tra lại bằng .\run.bat status. Nếu Windows
không cấp quyền đọc tiến trình hoặc còn cửa sổ, dùng Ctrl+C tại đúng cửa sổ.
MySQL, dịch vụ tunnel và Streamlit khởi chạy riêng cần dừng riêng.

8. Hai máy, gateway và ESP32

Tùy chọn hai máy: chạy MySQL, BE và website trên laptop. Chạy llama.cpp,
AI Local và gateway trên PC B580 đã cài riêng source và dependencies.
Tự tạo file cấu hình ở từng máy, chỉ chia sẻ khóa tương ứng qua kênh an toàn.
Có thể dùng SSH với tài khoản và khóa do người quản trị cấp. Ví dụ mở
tunnel từ laptop, dùng tên máy PC thật thay cho pc-b580:
  ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8002:127.0.0.1:8002 -R 127.0.0.1:3000:127.0.0.1:3000 user@pc-b580
PC cần SSH server cho phép forwarding, cổng 3000 trên PC và 8002 trên
laptop phải trống. Giữ terminal SSH mở. Địa chỉ loopback Backend nhìn từ
PC lúc này đi qua tunnel. Chạy lệnh từng thành phần ở mục 7 thay vì start
trên cả hai máy. Nếu cần AI Cloud, chạy riêng trên laptop. Không chuyển
database hoặc sao chép file .env tự động.

Gateway chỉ nghe loopback. Cần tên miền và HTTPS/WSS hợp lệ, proxy hỗ trợ
WebSocket, chuyển đúng Host và thông tin forwarded tới 127.0.0.1:8081.
Luồng gốc dùng Tailscale Funnel, xem https://tailscale.com/kb/1223/funnel
Đặt AI_SERVER_GATEWAY_PUBLIC_HOST cùng tên miền đã cấp, sau đó khởi động
lại gateway. Trước khi mở truy cập, kiểm tra xác thực thiết bị và quyền
truy cập. Không công khai cổng MySQL, llama.cpp hoặc API nội bộ.
  OTA       https://<ten_mien>/xiaozhi/ota/
  WebSocket wss://<ten_mien>/ws/robot
Nếu định tuyến local theo thiết bị, khai báo đồng thời
AI_SERVER_GATEWAY_LOCAL_DEVICE_UIDS (phân cách bằng dấu phẩy),
AI_SERVER_GATEWAY_LOCAL_PROVIDER_ID và AI_SERVER_GATEWAY_LOCAL_MODEL_ID
trong AI_SERVER/.env theo ID thực tế của hệ thống. Seed chỉ tạo danh mục
provider và vai trò. Cấu hình model, hạn mức và thiết bị theo môi trường.

Firmware được giữ nguyên. Kiểm tra xiaozhi-esp32/main/aiva_connection_mode.h
và cấu hình board trước khi nạp. Firmware có thể trỏ tới host cũ. Khi triển
khai trên hạ tầng mới, đặt endpoint của bạn trong bản build riêng và nạp lại.
Mở terminal ESP-IDF 6.0.2, nối USB, xác định cổng COM và chọn đúng board:
  cd xiaozhi-esp32
  idf.py --version
  python scripts/build.py --list-boards
Ví dụ chỉ cho bo ST7789 của dự án:
  python scripts/build.py custom/aiva-iot-s3-st7789 --name aiva-iot-s3-st7789 --language vi-VN --wake-word disabled
  idf.py -p COM3 -b 115200 flash monitor
Thay COM3 bằng cổng thực. Đối với N16R8, đọc
main/boards/custom/esp32-s3-n16r8/README.md và chọn đúng biến thể phần cứng.
Không dùng offset hoặc bộ .bin của bo khác. Các thư mục build-*-wifi-noenc
là bản firmware gốc được giữ theo yêu cầu, không bảo đảm đúng host triển khai.
Kết nối Wi-Fi cấu hình của robot, nhập mạng sử dụng, cấu hình endpoint nếu
firmware hỗ trợ, ghép nối ở mục Robot của tôi và duyệt trên trang quản trị.

9. Lỗi thường gặp và giới hạn

- Port busy: kiểm tra run.bat status, đóng đúng chương trình đang chiếm
  cổng. Không dừng hàng loạt tiến trình theo tên.
- Không kết nối DB: kiểm tra 3306/13306, quyền user, DB_NAME và trạng thái
  MySQL. Docker cần Linux containers và đúng instance ID. Nếu dùng MySQL
  bên ngoài, bỏ qua hoàn toàn compose và manage.py.
- Lỗi 401/403: đối chiếu từng cặp token, quyền thiết bị và provider.
  Kiểm tra CORS, SMTP và trạng thái tài khoản. Không gửi khóa trong log.
- Lỗi model: kiểm tra file GGUF, API key, DLL cạnh llama-server, đường dẫn
  hai file Piper, kết nối tải Whisper và dung lượng RAM/VRAM.
- Robot không kết nối: kiểm tra đúng board, địa chỉ DNS, chứng chỉ, đường
  dẫn OTA/WebSocket, proxy, quyền thiết bị và gateway.
- Schema 40 bảng đã khởi tạo được trên MySQL 8.0.46 biệt lập. Docker MySQL
  8.4 chưa được chạy thử. Cấu hình Compose mới kiểm tra tĩnh.
- Giữ nghiệp vụ phiên bản gốc. Cập nhật và lọc sự kiện theo plan_id có
  thể lỗi hoặc thiếu kết quả. step_order và session_number chưa thống nhất.
  Web Chat có thể không đọc được ghi nhớ trên schema 40 bảng. Baseline
  V1.5 thiếu cột title của personal_reminders cho luồng nhắc hạn.
- Chưa xác nhận triển khai sạch đầu cuối, Admin lần đầu, các profile GPU,
  mô hình hai máy hoặc robot vật lý. Không dùng tài khoản và dữ liệu thật
  để thử nghiệm. Không đưa file cấu hình, cache hay dữ liệu phát sinh lên Git.
