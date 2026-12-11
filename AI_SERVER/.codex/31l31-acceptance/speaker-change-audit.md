# Speaker distortion: audit of recent fixes

Requested during ongoing acceptance. Read-only comparison and ELF decoding only. No code/config/volume changes, new synthesis, service restart, reset or flash in this audit. The user's reported noise is on the speaker output.

## What changed and could influence playback

|Change|Verified implementation|Potential audible effect / evidence limit|
|---|---|---|
|31L.28 STT alignment/hallucination handling|Input transcription options only|No direct speaker PCM/volume change. Do not blame microphone processing for speaker crackle without separate evidence.|
|31L.28 failed-ACK recovery|Cancels a bound failed playback and invokes existing queue/turn recovery|Can terminate a broken utterance; not proof of continuous waveform distortion.|
|31L.28 heartbeat in non-idle states|application.cc:377–386 now sends heartbeat with an open channel outside Idle|Adds concurrent network work during playback. Existing timer is 1 Hz and SendDeviceHeartbeat has no separate throttle. This can affect scheduling/traffic, but no A/B proves it caused distortion.|
|31L.29 Hello AIVA and BOOT GPIO0|Wake command registration/G2P and physical input assignment|No DSP/amp settings changed. Activation can affect state transitions; compiled build changes alone do not prove the acoustic path is identical to the old flashed binary.|
|31L.30 per-output main-loop event|application.cc:143 sets MAIN_EVENT_PLAYBACK_DRAINED after every voice output callback, in addition to actual queue-drain events|Additional main-loop wakeups. It does not itself alter samples, but cannot be dismissed as having zero timing cost.|
|31L.30 progress/log/send|application.cc:1733–1746 and VoicePlaybackGuard::Poll:69–71|Synchronous UART log and WebSocket progress messages run on the main task after stop while output still drains. Progress is emitted only after stopped_, not throughout the whole utterance; it is a candidate for tail timing contention, not a proven explanation of crackle throughout speech.|
|31L.30 BOOT interruption|application.cc:1164–1175 calls AbortActiveLanTurn then fresh listening|Pressing BOOT while Speaking intentionally stops active output/reset decoder queues. An abrupt cut can sound like a pop. No contemporaneous button trace establishes this as the cause of the reported general noise.|
|31L.30 Server ACK budget|RobotAudioOutput waits for remaining media/progress, capped by parent deadline|Changes completion waiting, not PCM synthesis. Timeout/cancellation can still truncate an utterance.|

## Unchanged signal-processing sources

Text-normalized comparison against tichhopv9 HEAD confirms these seven files are unchanged: LocalTTSAdapter voice.py, opus_codec.py, playback.py, audio_service.cc, audio_codec.cc, no_audio_codec.cc, i2s_tx_drain_fence.h. Hash evidence: speaker-source-comparison.json. Thus no recent source change to Piper signal generation, resampling algorithm, decoder implementation, I2S sample format, software-volume conversion or DMA drain fence was found. This does not rule out a runtime scheduling regression in the modified orchestration layer, an existing software defect, saved volume/config data or hardware distortion.

The current path is Piper 22050 Hz -> transport Opus 16000 Hz -> ESP resampling/output 24000 Hz. No rate/volume change was made for this audit. The previous two offline reference WAVs remain comparison aids; their perceptual quality has not been confirmed by the user and their tiny endpoint-sample counts do not prove clean audio.

## New physical reboot evidence

UART captured a real panic at **19:45:30 UTC+7, 11 December 2026**:

```
Guru Meditation Error: Core 0 panic'ed (IllegalInstruction)
PC 0x400358ef
rst:0xc (RTC_SW_CPU_RST)
```

ELF identity verified: flashed application and UART boot/panic show ELF SHA prefix 86ea46ab2; full current ELF SHA256 is 86ea46ab2e7c8d6c48c5e87974b818d5459a34192c8650e5c8949559cda91a82. Decoded stack in panic-194530-decoded.txt:

regi2c_ctrl_write_reg_mask -> temperature_sensor_ll_set_range -> temperature_sensor_hal_init -> temperature_sensor_power_acquire -> phy_set_tsens_power -> phy_wakeup_init -> esp_phy_enable -> esp_phy_enable_wrapper -> pm_dream / pm_tx_data_process / pm_on_data_tx -> ieee80211_output_process / ppTask.

This proves a panic/reset with a Wi-Fi PHY/power-management call stack, rather than just a WebSocket reconnect. It does not by itself prove the originating bug, a heartbeat regression, heap corruption, hardware power fault or the cause of speaker distortion. No Opus/I2S function appears in the captured stack. The most recent logged playback failed at 19:45:01; speaker output was disabled at 19:45:04, approximately 26 seconds before the panic, so the panic was not captured inside an active speaker write.

The pre-31L.29 backed-up application also identifies ESP-IDF v6.0.3. Therefore an assumed upgrade from 6.0.2 to 6.0.3 is not supported by these image metadata.

Several playbacks completed with queue_idle=1/output_drained=1; other logged playbacks failed (including 19:43:47, 19:44:06 and 19:45:01). Completion ACK is not perceptual quality evidence. The terminal log's played=0 is the Event default for non-progress events, not proof that zero samples played.

## Conclusion and next authorized diagnostic

Recent fixes do touch playback scheduling/control and must remain candidates. Do not declare the amplifier/speaker broken, or declare all recent patches acoustically harmless. No matched physical pre/post A/B has been performed. Separate (1) waveform distortion, (2) interruption/queue starvation/pop and (3) the proven Wi-Fi/PHY panic.

After the user authorizes a fix/diagnostic stage, use one unchanged reference utterance and fixed saved volume to compare actual ESP output, observe TX underrun/queue starvation and main-task timing, and A/B the added progress/log/network work while preserving all completion/authorization safeguards. Decode the proven panic against this exact ELF before proposing any power-management change. Do not rollback unrelated business fixes or change mic/STT gain to address speaker noise. Physical source/transport comparison and electrical supply/amplifier checks remain necessary if the digital path is clean.

No final system PASS/FAIL matrix is closed here; acceptance remains ongoing.
