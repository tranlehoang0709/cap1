# New-machine N16R8 local voice setup

This is a separate, explicit private-LAN development runtime. Existing S3,
Backend-authorized gateways and Cloud startup behavior are unchanged.

```text
N16R8 (INMP441 / MAX98357A)
  -> ws://192.168.1.136:8002/ws/dev-robot (device bearer token)
  -> faster-whisper small, Vietnamese, CPU/int8
  -> Ollama llama3.2:latest at http://127.0.0.1:11434/v1
  -> Piper vi_VN-vais1000-medium -> 16-kHz mono Opus -> device speaker
```

Ollama provides text generation, not microphone recognition or synthesized speech.
The ESP must connect to AI_SERVER, not to Ollama's REST endpoint. Port 11434
stays on loopback; only port 8002 needs LAN access. This development runtime
uses its own token and CIDR allowlist and does not impersonate a Backend user.
No production quota/history/ownership acceptance is claimed.

## Start on this machine

Start Ollama first. The discovered installation is `F:\ollama\App\ollama.exe`
and the existing model directory is `F:\ollama\Data\.ollama\models`.

```powershell
$env:OLLAMA_MODELS = 'F:\ollama\Data\.ollama\models'
$env:OLLAMA_HOST = '127.0.0.1:11434'
& 'F:\ollama\App\ollama.exe' serve
```

If Ollama is already serving 11434, use that process instead of starting another.
In a second terminal:

```powershell
cd F:\codecapstone\tichhopv1\AI_SERVER
.\run_n16r8_local.cmd
```

Readiness: `http://127.0.0.1:8002/ready`. The models are loaded before accepting
connections. This entrypoint loads `.env.n16r8`, not the Cloud `.env`.
One voice session is admitted at a time. Input is bounded to roughly 14 seconds;
the development server ends a turn after about 2 seconds of detected silence.
This energy threshold needs validation with the actual mic and room noise.

## Provision the ESP

Connect to AP `Xiaozhi-B57D` using the password shown on its screen. Open
`http://192.168.4.1` and select a 2.4-GHz Wi-Fi on the same LAN as this PC.
The PC must remain reachable at `192.168.1.136`. Use a DHCP reservation or
regenerate `local_connection.h` with the correct URL if the PC address changes.

In PlatformIO choose **n16r8-local**, then Upload. The generated private
`config.local.json` selects the unchanged common development voice transport
and TX-drain experiment; the new board sets its private URL/token/version in
NVS. The normal `n16r8-ili9341` profile and all old board variants remain separate.
Local profile wake phrase is **hello**. After boot and Wi-Fi connection, say
"hello", ask a short question, then pause. Real microphone/speaker behavior
and DMA playback completion still require physical acceptance.

This workspace's new board directory is `custom/esp32-s3-n16r8`; its reported
type remains `esp32-s3-n16r8-tft-inmp441-max98357a` to preserve identity.

## Windows firewall

Creating the following narrow rule was denied by Windows (administrator rights
were unavailable). If ESP connections fail, run this once in **PowerShell as
Administrator**. It permits only this PC's port 8002 from the local /24:

```powershell
New-NetFirewallRule -DisplayName 'N16R8 Local AI 8002 LAN' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8002 -LocalAddress 192.168.1.136 -RemoteAddress 192.168.1.0/24 -Profile Any
```

Do not disable the firewall. Adapt addresses if the LAN changes.

## Recreate private setup

Python 3.11 environment `.venv` is separate from the firmware SDK environment.
Requirements were installed from `requirements-windows.txt` without changing
the pinned versions. Run once after creating the environment:

```powershell
.\.venv\Scripts\python.exe scripts\setup_n16r8_local.py
```

This downloads Whisper/Piper into `../xiaozhi-esp32/.cache/n16r8-models`, outside
AI_SERVER. It creates `.env.n16r8` once, retaining an existing token on reruns,
and generates board-local ignored `local_connection.h` / `config.local.json`.
These files contain the private device token; do not publish them. Models,
venv, generated private configuration and n16r8 logs are ignored by Git.

## Evidence and remaining acceptance

- Ollama OpenAI-compatible models and text completion: live PASS.
- Whisper/Piper load and `/ready`: live PASS.
- 32 targeted server tests: PASS (new runtime + existing STT/TTS, local chat,
  runtime and routing guards). Existing app import tests require process-local
  `AI_SERVER_BACKEND_MODE=development-mock`; no runtime default was changed.
- Synthetic speech -> STT -> Ollama -> Piper -> Opus: live PASS. Output WAV:
  `.test-artifacts/n16r8-local-reply.wav`. Client playback ACK is simulated and
  is not evidence of physical speaker/DMA completion.
- New local firmware build, COM4 app/assets flash and hash verification: PASS.
- ESP boot log: reached `wifi_configuring`; no router credentials were configured
  at that observation. Real Wi-Fi/server/voice conversation remains pending.
- Firewall rule creation: NOT COMPLETED, Windows Access Denied.

Relevant logs: `logs/n16r8-*` and firmware
`.cache/n16r8-validation/local-voice-{build,flash,boot}.log`.

Existing user edits to Wi-Fi manager, GPIOs and local workspace files were
preserved. No commit, push or schema change was performed.

## Recheck: multiple Ollama models

The machine now has both gemma4:12b and llama3.2:latest. The N16R8-only
adapter explicitly selects N16R8_OLLAMA_MODEL (default llama3.2:latest),
verifies it exists, and never silently switches models. The original
LlamaServerAdapter model-discovery behavior is unchanged. Four runtime tests
PASS, including multiple-model selection and missing-model rejection.
The device recheck log still showed no Wi-Fi NVS namespace and entered
wifi_configuring. Physical voice acceptance remains pending router provisioning.
Evidence: firmware .cache/n16r8-validation/recheck-voice-boot.log.
