# AIVA-IoT Platform (Release V6)

AIVA-IoT monorepo consisting of:
- `BE/` — NestJS 11 REST API + MySQL (`mysql2/promise`)
- `frontend/next-app/` — Official Next.js 16 App Router Frontend + BFF
- `AI_SERVER/` — FastAPI AI Runtime (Cloud `:8000`, Local `:8002`, Robot Gateway `:8081`)
- `xiaozhi-esp32/` — ESP32-S3 Firmware (ESP-IDF)

## 1. Prerequisites
- **Node.js**: `>= 20.19.0` (tested on Node `24.13.1`, npm `11.8.0`)
- **MySQL**: `8.0+` running on `127.0.0.1:3306`
- **Python**: `3.11+` (for `AI_SERVER`, tested on Python `3.12`/`3.14`)

## 2. Clone Branch `v6`
```bash
git clone --single-branch --branch v6 https://github.com/tranlehoang0709/cap1.git
cd cap1
```

## 3. Configure Environment Files (Never Commit Real `.env`)

### Backend (`BE/.env`)
Copy `BE/.env.example` to `BE/.env` and fill in local values:
- `PORT=3000` (default)
- `DB_HOST=127.0.0.1`, `DB_PORT=3306`, `DB_USER`, `DB_PASSWORD`, `DB_NAME=aiva_iot`
- `JWT_ACCESS_SECRET`, `JWT_REFRESH_SECRET` (independent random strings, `>= 32` chars)
- `APP_ENCRYPTION_KEY` (32-byte base64url key)
- `AI_TOOL_SERVICE_TOKEN` (independent base64url token)
- `CORS_ORIGINS=http://127.0.0.1:3100,http://localhost:3100`
- **SMTP (Email OTP)**: `SMTP_HOST`, `SMTP_PORT=587`, `SMTP_SECURE=false`, `SMTP_USER`, `SMTP_PASS` (App Password), `SMTP_FROM`

> **Isolated test database note**: Backend restricts `DB_NAME` to `aiva_iot` in normal mode. To use an isolated test DB (`aiva_iot_test_*`), set `NODE_ENV=test` and `MYSQL_INTEGRATION_TESTS=true`.

### Frontend (`frontend/next-app/.env.local`)
Copy `frontend/next-app/.env.example` to `frontend/next-app/.env.local`:
- `AIVA_BACKEND_URL=http://127.0.0.1:3000` (must match Backend `PORT`)

### AI_SERVER (`AI_SERVER/.env` / `AI_SERVER/.env.local`)
Copy `AI_SERVER/.env.example` or `AI_SERVER/.env.local.example` and configure provider keys, Backend URL, and internal service tokens.

## 4. Database Setup & Migrations (`aiva_iot`, 38 tables)
- **Existing `aiva_iot` database**: Point `BE/.env` to `DB_NAME=aiva_iot`. Do not run baseline reset scripts on existing data.
- **Fresh MySQL database**:
  ```bash
  cd BE
  npm run migration:run
  ```
  Then apply additive idempotent PA migrations (`src/database/migrations/20261115_pa10_subtasks.cjs`, `20261115_group_i.cjs`, `20261117_pa04_pa06_pa08.cjs`, `20261117_auth_email_otps.cjs`) if starting from the raw V1.5 SQL baseline.

## 5. Install Dependencies & Start Services

### Backend (Default Port `3000`)
```bash
cd BE
npm ci
npm run build
node dist/main.js
# Health check: http://127.0.0.1:3000/health -> {"status":"ok"}
```

### Frontend (Default Port `3100`)
```bash
cd frontend/next-app
npm ci
npm run dev
# Login page: http://127.0.0.1:3100/login
```

### AI_SERVER (Optional — requires local LLM/STT/TTS or Cloud API keys)
```bash
cd AI_SERVER
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```
- Local AI (`:8002`) requires `llama-server.exe` + Gemma 4 GGUF on `:8001`, `faster-whisper` (STT), and `piper-tts` (TTS).
- Robot Gateway (`:8081`) requires an ESP32-S3 device provisioned with Xiaozhi firmware.

## 6. Troubleshooting Common Startup Errors
- **`Missing required environment variables`**: Check `BE/.env` against `BE/.env.example`.
- **`DB_NAME must be aiva_iot`**: Keep `DB_NAME=aiva_iot` (or set `NODE_ENV=test` + `MYSQL_INTEGRATION_TESTS=true` for `aiva_iot_test_*`).
- **SMTP OTP 503**: Verify `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS` (Gmail requires an App Password), and `SMTP_FROM` in `BE/.env`.
