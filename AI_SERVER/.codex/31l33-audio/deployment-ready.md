# FULL_SYSTEM_READY — 31L.33 bản thường

Đã triển khai theo duyệt11/12/2026. Không build hoặc chạy lại test; không mở rộng điều tra/công cụ. Không sửa BE/FE, model hoặc nghiệp vụ.

- App thường33 đã backup/flash/verify tại ota_0,0x20000. Hash `3a65064714394a8cdf1287cac8e7de88192f90250e094446f499fbfd57c028b2` đúng artifact đã build PASS.
- Backup firmware cũ: `C:/Users/troc/AppData/Local/AIVA-IoT/firmware-backups/v9-31l33-20261211-223936/ota_0.bin`.
- Hash mọi vùng ngoài application giữ nguyên, gồm assets/NVS/otadata. Không erase-all, không đổi WiFi/credential/endpoint. `deployment-result.json` ghi bằng chứng.
- Reload AI Cloud8000 và Local8002 đúng process cap1, dùng run.bat start cũ bảo đảm toàn stack hoạt động. Các service khác giữ process vì không đổi source trong33.
- MySQL3306 PID5824, aiva_iot37bảng; Backend3000 PID18840; Frontend3100 PID4840; Cloud8000 PID1152; Gemma8001 PID3776; Local8002 PID10288; Gateway8081 PID10412.
- Backend/Website/CloudHTTPS/Local đều HTTP200. Local báo VOICE/STT/TTS/LLM READY, model giữ nguyên. Cloud kiểm tra qua IP LAN có trong certificate, không tắt TLS validation.
- Xiaozhi owner2/device3 online, pairing approved; session_ref mới `a72455eece929132` sau reload. Backend heartbeat accepted liên tiếp, kiểm tra freshness; không dùng session trước flash làm bằng chứng.
- UART observer hiện có PID11632, log cập nhật thật; bốn giờ từ22:40:41 đến khoảng02:40:41 UTC+7. Business capture hiện có vẫn scoped device3; không có stop flag. Giữ capture timing từngframe/p95, VAD/STT/WAV, Gemma/tool/workflow, pre-TTS, ACK, heartbeat và WebSocket.
- **Không dùng profile UDP.** App thường build với AudioDebugger OFF; không có UDP8000 collector. Không bật thêm firewall hoặc source chẩn đoán mới trong bước triển khai.

```powershell
Get-Content -LiteralPath 'E:/learn/AI_Project/cap1/AI_SERVER/logs/ai_server.log' -Tail 30 -Wait
Get-Content -LiteralPath 'C:/Users/troc/AppData/Local/AIVA-IoT/firmware-backups/v9-31l33-20261211-223936/uart-live.log' -Tail 30 -Wait
```

Website: http://localhost:3100/login

Sẵn sàng để người dùng trực tiếp nghiệm thu micro, loa và nghiệp vụ. Readiness không đồng nghĩa đã PASS chất lượng âm thanh/30lượt hoặc hết panic. Không tự tạo dữ liệu hoặc confirmation thay người dùng; chỉ tiếp tục điều tra nếu thực tế còn lỗi.
