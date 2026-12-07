# Tester verify: BOOT hold 5s (static) - 2026-12-04
Read-only. No build/flash/Git write. Board file = esp32_s3_n16r8_tft_board.cc (B), dir main/boards/custom/esp32-s3-n16r8.
- BOOT-S01 PASS: git diff --stat touches only B (+README) for Coder; websocket_protocol.cc, ai_server.log are pre-existing. No application/audio/common change.
- BOOT-S02 PASS: single Button at B:32 `Button boot_button_{GPIO_NUM_0,false,5000}`; grep Button in B shows only this one. Ctor sig button.h:14 (gpio,active_high,long_press_time,...) matches. 
- BOOT-S03 PASS: OnClick still calls Application::ToggleChatState() (B:~165) after an added held>=1500ms ignore guard; ToggleChatState exists application.h:101. Note: guard is extra to design; behavior = holds 1.5s+ do not toggle.
- BOOT-S04 PASS: OnLongPress (button.h:19, button.cc:74-78 BUTTON_LONG_PRESS_START) guarded by app.GetDeviceState()!=kDeviceStateIdle (application.h:73); then app.Schedule (application.h:85, application.cc:1617 queues to main_tasks_) -> EnterWifiConfigMode() (wifi_board.h:61). Callback runs in iot_button timer context, not main task, so Schedule is the correct hand-off (reasoned from the Schedule impl; iot_button task context not source-verified).
- BOOT-S05 PASS: PressDown (button.h:17) only stores esp_timer_get_time(); grep -i StartListening/erase/nvs_ in B = no matches.
- Member init order PASS: boot_button_ (B:32) then boot_press_start_us_ = 0 (B:33) then display_; lambdas capture this, registered in ctor-body after members. `#include <esp_timer.h>` at B:2 present.
- PROV-S01 PASS: git diff --stat shows no wifi_board.cc/esp-wifi-connect change; InitializeDisplay/GetAudioCodec/pins/StartNetwork body untouched in B diff (only user's pre-existing RegisterLocalTimeSync + local_time_sync.h include, not Coder's).
- NVS-S01 PASS: no Settings/nvs erase in diff or B.
- REG-S01 PASS (static): sdkconfig*/Kconfig absent from git diff --stat; config.h/usb_provision.h not in diff.
- TLS-S01 PASS: diff contains no TLS/cert/watchdog config.
- REG-S02 NOT RUN (python unittest not requested for this change; no host test touches B).
- Syntax compile NOT RUN: no xtensa/g++ toolchain on PATH, IDF_PATH not usable; (a find / probe timed out). Compile risk low but unverified.
- Residual: runtime semantics (no click after LONG_PRESS_START; 4s hold = click ignored by 1.5s guard) and all hardware tests BOOT-H*/PROV-H* = BLOCKED/NOT RUN (no flash).
