# Prompt 31L.10A.5.1 ? Reconnect authorization

## K?t qu?

READY_FOR_NATURAL_CREATE_TEST l?c 08:40 ng?y 05/12/2026 (UTC+7). Grant gi? nguy?n h?n 09:09:47; kh?ng t? gia h?n. Owner 9/device 6; ch? Calendar CREATE, t?i ?a 10 CREATE th?nh c?ng trong 60 ph?t. Quota hi?n 0/10.

## Nguy?n nh?n v? s?a

1. AuthorizedSession.calendar_delegation ch? g?i expected_owner cho Task/Reminder. HTTP guard development y?u c?u expected_owner cho event.create n?n ph?t PermissionError tr??c Backend. ?? g?i owner v? ki?m tra binding c?a delegation cho m?i scope.
2. Natural grant c? so s?nh sessionId c? ??nh. ?? t?i s? d?ng device credential delegation ?? bind session m?i sau ki?m tra credential, owner v? account; ch? b?t v?i allowReconnect=true trong grant c?ch ly ?ang c?n hi?u l?c. Session c? b? ??nh d?u retired v? kh?ng th? t? k?ch ho?t l?i trong c?ng grant.
3. Controller ki?m tra active session c? khi s? d?ng token ?? k?. AI guard ch? gi? session x?c th?c m?i nh?t. Kh?ng chuy?n draft, pending ho?c proof sang session m?i.
4. Quota v?n kh?a user row trong transaction, nh?ng ??m CREATE theo owner/device trong 60 ph?t, kh?ng l?c session. Replay tr? tr??c quota count. Kh?ng thay b?ng/c?t/migration.

## B?ng ch?ng

- Backend targeted: 20 PASS; build Nest th?nh c?ng.
- Python targeted: 61 PASS; 3 strict safety xfail gi? nguy?n. Bao g?m Backend client, draft prepare failure, admission v? delegation binding.
- Runtime th?t: session c? 2fc85f491d95425e9da9743989ba868a ? m?i d7d2d1057a114505abe61055e139916f. Session m?i delegation HTTP 200; xin l?i delegation session c? HTTP 403; sai owner/device UID HTTP 401.
- Python AuthorizedSession ? HTTP guard ? Backend th?t tr?n session m?i: PASS, kh?ng g?i Gemma.
- Request proof c? ? sai v??t qua grant v? d?ng v?i HTTP 403 Confirmation proof mismatch. Kh?ng c? CREATE ???c th?c thi.
- MySQL readback: 37 b?ng, quota 0/10, 0 event c? receipt device 6. Kh?ng t? t?o l?ch thay ng??i d?ng.

## Runtime

| Th?nh ph?n | Port | PID | Tr?ng th?i |
|---|---:|---:|---|
| AI development |48002|7952|READY, handshake th?t|
| Backend development |43000|20944|health ok|
| Gateway |48081|17252|gi? nguy?n, WebSocket k?t n?i|
| MySQL |43316|13688|readback th?nh c?ng|

Capture m?i: active-capture.json t?i th? m?c prompt31l9b2-evidence; PID 7952, 20 l??t/60 ph?t, retention 24 gi?. Origin VOICE h?p l? qua Funnel 8443; reminder delivery v?n disabled do delivery_unsupported theo read-only adapter, kh?ng m? nghi?p v? Reminder.

## File/h?m/d?ng thay ??i ri?ng prompt n?y

| Lo?i | File | Th?m/x?a | Hunk |
|---|---|---:|---|
|production|AI_SERVER/app/services/device_auth.py|+2/-3|@@ -84,11 +84,10 @@|
|development configuration|AI_SERVER/.codex/prompt31l9b2-evidence/start_isolated.py|+2/-1|@@ -166,6 +166,7 @@; @@ -195,7 +196,7 @@|
|production|BE/src/modules/devices/devices.service.ts|+34/-0|@@ -4,9 +4,43 @@|
|production|BE/src/modules/auth/auth.service.ts|+10/-2|@@ -17,7 +17,7 @@; @@ -407,7 +407,15 @@|
|production|BE/src/modules/calendar/tool-execution.controller.ts|+13/-7|@@ -12,7 +12,7 @@; @@ -804,7 +804,12 @@; @@ -824,11 +829,12 @@|
|production|BE/src/modules/calendar/voice-mutation.ts|+2/-2|@@ -251,8 +251,8 @@|
|test|BE/test/calendar-natural-create-quota.spec.ts|+5/-2|@@ -12,11 +12,14 @@|
|test|BE/test/reconnect-authorization.spec.ts|+57/-0|@@ -0,0 +1,57 @@|
|test|AI_SERVER/tests/test_reconnect_authorization_31l10a51.py|+25/-0|@@ -0,0 +1,25 @@|

H?m: AuthorizedSession.calendar_delegation; isolatedDeviceGrant; DevicesService.activateToolSession/assertToolSession; AuthService.issueDeviceToolDelegation; ToolExecutionController.authorize/assertCalendarWriteAllowed; executeVoiceMutation; native_factory.

Production +61/-14; test +87/-2; development launcher +2/-1. Snapshot tr??c s?a: ../prompt31l10a51-before; diff ri?ng: changes.diff. Config grant v? c?c probe ch?n ?o?n ???c l?u c?ng th? m?c evidence, kh?ng ph?i production source.

## Gi?i h?n

- Ch?a c? CREATE SUCCESS m?i t? Xiaozhi trong ??t n?y. Ch? x?c minh authorization/reconnect th?t; mutation receipt/readback/replay ???c b?o to?n v? targeted regression, kh?ng tuy?n b? PASS_RUNTIME CREATE.
- Ba safety xfail text-only ngo?i workflow ch?a gi?i quy?t; kh?ng b?o ??m m?i v?n b?n t? do c?a Gemma.
- Active-session binding n?m trong DevicesService c?a Backend ??n ti?n tr?nh hi?n t?i. Backend restart l?m m?t binding v? y?u c?u x?c th?c l?i; kh?ng chuy?n pending/proof ho?c t? kh?i ph?c quy?n t? token c?. Ch?a ki?m th? nhi?u Backend instance.
- Kh?ng s?a model/prompt/audio/firmware, kh?ng m? UPDATE/DELETE ho?c ghi nghi?p v? kh?c; kh?ng restart production.

## Ki?m th? tr?c ti?p

Ng??i d?ng c? th? y?u c?u t?o m?t l?ch ??n, ho?c l?ch h?ng ng?y ?? ng?y b?t ??u/k?t th?c v? kho?ng gi?. Ki?m tra proposal r?i t? x?c nh?n/t? ch?i. Th?nh c?ng ch? ???c nghi?m thu khi c? receipt v? readback th?t. Grant t? h?t h?n 09:09:47; reconnect kh?ng ??i m?c n?y.