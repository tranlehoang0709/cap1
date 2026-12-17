"""Authenticated LAN control plane. Media remains closed until contract readiness."""
import asyncio
import ipaddress
import logging
import os
import time
from urllib.parse import urlsplit
from uuid import uuid4
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from fastapi import APIRouter, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from app.api.robot_websocket import (LocalAutoSileroBoundary, parse_message, framing_header,
                                     validate_timestamp_order)
from app.api.xiaozhi_ota import device_proof
from app.clients.backend import BackendError
from app.models.backend import Telemetry
from app.services.audio_context import AudioContext
from app.services.device_auth import authorize_device
from app.services.orchestrator import Control, SessionState
from app.models.audio import AudioFrame
from app.protocol.audio_framing import FramingConfig, validate_audio_frame
from app.services.opus_codec import CodecError
from app.core.logging import get_logger, log_event, pa01_delete_diagnostic, pa01_voice_session_ref
from app.personal_assistant.tool_boundary import TrustedToolContext
from app.services.reminder_voice import NOTIFY_AUDIO_PATH, ReminderNotifyConsumer, take_notify_audio

router = APIRouter()
AUDIO_PARAMS = {"format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60}
HELLO_TIMEOUT_SECONDS = 5
IDLE_TIMEOUT_SECONDS = 45
# Quiet time after speech that ends a local turn without a listen.stop from the device.
END_OF_SPEECH_SILENCE_MS = 3000
logger = get_logger("lan_robot")


class NovaPreview(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    user_id: str = Field(pattern=r'^[1-9][0-9]{0,18}$')
    device_id: str = Field(pattern=r'^[1-9][0-9]{0,18}$')
    pose: Literal['wave', 'thinking', 'success']


@router.post('/internal/robot/nova-preview', include_in_schema=False)
async def nova_preview(request: Request, preview: NovaPreview):
    from app.api.local_chat import authorize_backend_service
    authorize_backend_service(request)
    state = request.app.state
    if state.runtime != 'local':
        return {'status': 'unavailable'}
    target = (preview.user_id, preview.device_id)
    previews = getattr(state, 'nova_previews', {})
    if target not in previews:
        return {'status': 'offline'}
    consumer = previews[target]
    if consumer is None:
        return {'status': 'unavailable'}
    phrases = {
        'wave': 'Xin chào bạn! Hôm nay mình có thể giúp gì cho bạn?',
        'thinking': 'Để mình suy nghĩ một chút nhé!',
        'success': 'Tuyệt vời quá! Chúng ta cùng bắt đầu nào!',
    }
    return {'status': await consumer.preview(phrases[preview.pose])}


@router.get(NOTIFY_AUDIO_PATH, include_in_schema=False)
async def reminder_audio(request: Request):
    keys = request.headers.getlist('x-aiva-notify-key')
    payload = take_notify_audio(keys[0]) if len(keys) == 1 and len(keys[0]) == 48 else None
    return Response(payload, status_code=200 if payload else 404,
                    media_type='audio/ogg' if payload else None,
                    headers={'Cache-Control': 'private, no-store'})


def create_live_robot(*args, **kwargs):
    """Lazy Cloud factory; keeps Cloud SDK modules out of the Local process."""
    from app.services.live_robot import create_live_robot as factory
    return factory(*args, **kwargs)


def create_local_robot(*args, **kwargs):
    from app.services.live_local import create_local_robot as factory
    return factory(*args, **kwargs)


def resolved_execution_runtime(config) -> str:
    code = config.provider.code
    if code == "GEMINI":
        return "cloud"
    if code == "LOCAL":
        return "local"
    raise ValueError("Unsupported robot AI provider")


@router.websocket("/ws/robot")
async def robot(ws: WebSocket):
    loopback_local_proxy = False
    try:
        loopback_local_proxy = (ws.app.state.runtime == "local"
            and ws.scope.get("scheme") == "ws" and ws.client is not None
            and ipaddress.ip_address(ws.client.host).is_loopback)
    except (ValueError, AttributeError):
        pass
    if ws.scope.get("scheme") != "wss" and not loopback_local_proxy:
        await ws.close(1008)
        return
    state = ws.app.state
    if state.backend_settings.mode == "development-mock":
        if (not state.robot_settings.enabled or state.robot_settings.ai_mode != "gemini"
            or not state.robot_settings.local_device_credentials):
            await ws.close(1008)
            return
        from app.api.robot_websocket import robot_endpoint
        await robot_endpoint(ws)
        return
    if state.backend_settings.mode != "integrated" or state.backend_client is None:
        await ws.close(1008)
        return
    session = None
    session_id = None
    codec = orch = None
    notify = notify_task = None
    preview_target = None
    heartbeat_task = None
    admitting = False
    acquired = False
    def context():
        return AudioContext(deadline=time.monotonic() + state.backend_settings.timeout_seconds)
    try:
        proof = device_proof(ws.headers)
        versions = ws.headers.getlist("protocol-version")
        if len(versions) != 1 or versions[0] not in ("1", "2", "3"):
            raise ValueError("Explicit protocol version required")
        if state.robot_slots.locked():
            await ws.close(1013)
            return
        await state.robot_slots.acquire()
        acquired = True
        session = await authorize_device(state.backend_client, proof, context())
        provider_id, model_id = state.gateway_routing.target_for(proof.deviceUid)
        await session.resolve(context(), provider_id=provider_id, model_id=model_id)
        initial_config = session.config
        execution_runtime = resolved_execution_runtime(initial_config)
        if ((state.runtime == "local" and execution_runtime != "local")
                or (state.runtime == "cloud" and execution_runtime != "cloud")):
            raise ValueError("Resolved provider does not match process runtime")
        log_event(logger, logging.INFO, "robot.config.resolved",
                  "Resolved Backend robot configuration",
                  credential_id=(initial_config.credentialReference.id
                                 if initial_config.credentialReference else None),
                  credential_scope=initial_config.credentialScope,
                  credential_source=initial_config.credentialSource,
                  provider=initial_config.provider.code,
                  model=initial_config.model.modelCode)
        await ws.accept()
        incoming = await asyncio.wait_for(ws.receive(), HELLO_TIMEOUT_SECONDS)
        text = incoming.get("text")
        if not isinstance(text, str) or len(text.encode()) > 4096:
            raise ValueError("Bounded text hello required")
        hello = parse_message(text)
        version = int(versions[0])
        if (hello.get("type") != "hello" or hello.get("transport") != "websocket"
                or type(hello.get("version")) is not int or hello["version"] != version
                or hello.get("audio_params") != AUDIO_PARAMS
                or any(type(hello["audio_params"].get(key)) is not int for key in ("sample_rate", "channels", "frame_duration"))
                or not isinstance(hello.get("features"), dict)
                or hello["features"].get("aiva_half_duplex_v1") is not True
                or hello["features"].get("aiva_lan_v1") is not True):
            raise ValueError("Unsupported hello")
        session_id = uuid4().hex
        log_event(logger, logging.INFO, "robot.ws.session_opened", "Robot session accepted",
                  session_id=session_id)
        if execution_runtime == "local":
            orch, codec, llm, output = create_local_robot(
                state, ws, session, session_id, version,
                enable_native_tools=os.getenv("LOCAL_NATIVE_TOOLS_ENABLED", "true").lower() == "true",
                native_tool_choice=os.getenv("LOCAL_NATIVE_TOOL_CHOICE", "required"),
            )
            orch.transcript_repair = True  # Gemma reads what a misheard user meant.
        else:
            orch, codec, llm, output = create_live_robot(state, ws, session, session_id, version)
        framing = FramingConfig(version, 4096-framing_header(version))
        last_timestamp = None
        mic_frames = mic_timestamp_gaps = 0
        mic_last_at = None
        had_admitted_turn = False
        end_of_speech = None

        async def recover_failed_turn():
            nonlocal last_timestamp, mic_frames, mic_timestamp_gaps, mic_last_at
            if orch.state != SessionState.ERROR:
                return False
            failed_turn_id = orch.turn.turn_id if orch.turn is not None else None
            if orch.task is not None and not orch.task.done():
                await orch.task
            if not orch.recover_after_turn_error():
                return False
            last_timestamp = None
            mic_frames = mic_timestamp_gaps = 0
            mic_last_at = None
            if failed_turn_id is not None:
                # Firmware's cancelled transition clears the old turn and audio
                # queues. Listening is exclusively an admission for a NEW turn.
                await ws.send_json({"type": "status", "state": "cancelled",
                    "session_id": session_id, "turn_id": failed_turn_id})
            return True
        features = {"aiva_half_duplex_v1": True, "aiva_lan_v1": True}
        output.progress_enabled = hello['features'].get('aiva_playback_progress_v1') is True
        if output.progress_enabled:
            features['aiva_playback_progress_v1'] = True
        origin = os.getenv('AIVA_NOTIFY_AUDIO_ORIGIN', '').rstrip('/')
        try:
            parsed_origin = urlsplit(origin)
        except ValueError:
            parsed_origin = urlsplit('')
        notify_capable = hello['features'].get('aiva_notify_ack_v1') is True
        valid_notify_origin = bool(
            parsed_origin.scheme == 'https' and parsed_origin.hostname and not parsed_origin.username
                and not parsed_origin.password and not parsed_origin.path
                and not parsed_origin.query and not parsed_origin.fragment)
        if execution_runtime != 'local':
            notify_reason = 'runtime_not_local'
        elif not notify_capable:
            notify_reason = 'capability_missing'
        elif not valid_notify_origin:
            notify_reason = 'origin_invalid' if origin else 'origin_missing'
        elif not orch.reminder_adapter.supports('reminder.delivery'):
            notify_reason = 'delivery_unsupported'
        else:
            notify_reason = 'ready'
            notify = ReminderNotifyConsumer(
                session, orch, output, TrustedToolContext(
                    session.key.user_id, session.key.session_id, session_id,
                    device_id=session.key.device_id, dialogue_ready=True), origin,
                lambda: not admitting and orch.state == SessionState.LISTENING
                and (orch.task is None or orch.task.done()))
            orch.reminder_adapter.reminder_notify_ready = True
            features['aiva_notify_ack_v1'] = True
        log_event(logger, logging.INFO, 'robot.reminder.admission',
                  'Evaluated reminder consumer for an authenticated robot session',
                  session_id=session_id, device_ref=session.key.device_id,
                  provider=execution_runtime, status='enabled' if notify is not None else 'disabled',
                  reason_code=notify_reason, notify_capable=notify_capable,
                  notify_origin_valid=valid_notify_origin)
        await ws.send_json({"type": "hello", "version": version, "transport": "websocket",
            "session_id": session_id, "features": features,
            "audio_params": AUDIO_PARAMS})
        if execution_runtime == 'local':
            if not hasattr(state, 'nova_previews'):
                state.nova_previews = {}
            preview_target = (session.key.user_id, session.key.device_id)
            state.nova_previews[preview_target] = notify
        if notify is not None:
            notify_task = asyncio.create_task(notify.run())
        # Ping/Pong is transport liveness, not device presence. Only direct
        # heartbeat events invoke BE and revalidate the credential/owner.
        async def record_heartbeat(telemetry, received_at):
            try:
                result = await session.heartbeat_received(context(), telemetry=telemetry, received_at=received_at)
            except BackendError as error:
                if not error.transient:
                    raise
                log_event(logger, logging.WARNING, 'robot.heartbeat.deferred',
                          'Heartbeat Backend temporarily unavailable; not accepted',
                          session_id=session_id, http_status=error.status,
                          reason=error.reason or error.code.value)
                return {'type':'heartbeat','session_id':session_id,'accepted':False}
            log_event(logger, logging.INFO, 'robot.heartbeat.result',
                      'Backend heartbeat result', session_id=session_id,
                      status='accepted' if result.accepted else 'not_accepted')
            return {'type':'heartbeat','session_id':session_id,'accepted':result.accepted}
        while True:
            if heartbeat_task is not None and heartbeat_task.done():
                heartbeat_reply = await heartbeat_task  # Authoritative denial is never swallowed.
                heartbeat_task = None
                await ws.send_json(heartbeat_reply)
            if orch.state == SessionState.ERROR:
                if await recover_failed_turn():
                    continue
                await ws.close(1013)
                return
            if orch.state == SessionState.CLOSED:
                break
            try:
                message = await asyncio.wait_for(ws.receive(), min(1, IDLE_TIMEOUT_SECONDS))
            except TimeoutError:
                # Conversation/inference/audio may be quiet longer than45s.
                # Transport ping/pong and explicit disconnect own liveness;
                # every business call still requires Backend authorization.
                continue
            if message["type"] == "websocket.disconnect":
                pa01_delete_diagnostic('playback.disconnect', session_ref=pa01_voice_session_ref(session_id),
                                       turn_ref=orch._ref(), close_code=message.get("code"),
                                       server_state=orch.state.value)
                log_event(logger, logging.INFO, "robot.ws.peer_disconnected", "ASGI disconnect received",
                          session_id=session_id, turn_ref=getattr(orch, "_ref", lambda: None)(),
                          close_code=message.get("code"), reason=message.get("reason"))
                return
            text = message.get("text")
            if message.get('bytes') is not None:
                if orch.turn is None:
                    if had_admitted_turn:
                        continue  # In-flight audio from a retired turn, no replay.
                    raise ValueError('Audio before admission')
                if not orch.accepting_input:
                    continue
                frame = validate_audio_frame(message['bytes'], framing)
                previous_timestamp = last_timestamp
                last_timestamp = validate_timestamp_order(version, frame, last_timestamp)
                if previous_timestamp is not None and last_timestamp is not None:
                    delta = (last_timestamp - previous_timestamp) & 0xffffffff
                    mic_timestamp_gaps += int(delta > AUDIO_PARAMS["frame_duration"])
                mic_frames += 1
                mic_last_at = time.monotonic()
                try:
                    pcm = codec.decode(frame.payload)
                except CodecError as error:
                    orch.fail_input(error, stage='opus_decode')
                    continue
                session.microphone(orch.turn.turn_id, AudioFrame(pcm))
                if end_of_speech is None or len(pcm) != 1920:
                    continue
                try:
                    ended = await end_of_speech.feed_pcm(pcm)
                except Exception as error:
                    # The device's own listen.stop still ends this turn.
                    end_of_speech = None
                    log_event(logger, logging.WARNING, 'robot.listen.auto.unavailable',
                              'End-of-speech detection failed', session_id=session_id,
                              error_type=type(error).__name__)
                    continue
                if ended:
                    end_of_speech = None
                    if orch.turn is not None and orch.stop_input(orch.turn.turn_id):
                        log_event(logger, logging.INFO, 'robot.listen.auto.stop',
                                  'Automatic silence boundary reached', session_id=session_id,
                                  turn_ref=orch._ref(), audio_frames=mic_frames)
                        await ws.send_json({"type": "status", "state": "processing",
                            "session_id": session_id, "turn_id": orch.turn.turn_id})
                continue
            if not isinstance(text, str) or len(text.encode()) > 4096:
                raise ValueError("Audio cannot precede admission")
            event = parse_message(text)
            if event.get("session_id") != session_id:
                raise ValueError("Wrong session")
            if event.get("type") == "heartbeat":
                telemetry = Telemetry.model_validate(event["telemetry"]) if "telemetry" in event else None
                if heartbeat_task is None:
                    from datetime import datetime, timezone
                    heartbeat_task = asyncio.create_task(record_heartbeat(telemetry, datetime.now(timezone.utc)))
            elif event.get('type') == 'notify_ack' and notify is not None:
                notify.acknowledge(event)
            elif event.get("type") == "listen" and event.get("state") == "start":
                admitting = True
                if notify is not None:
                    notify.conversation_started()
                if event.get('mode') != 'manual':
                    raise ValueError('Explicit stop boundary required')
                if orch.task is not None and (output.complete.is_set() or orch.state == SessionState.ERROR):
                    await orch.task
                await recover_failed_turn()
                if orch.state != SessionState.LISTENING or (orch.task is not None and not orch.task.done()):
                    raise ValueError('Busy turn')
                try:
                    await session.resolve(context(), include_credential=True,
                                          provider_id=provider_id, model_id=model_id)
                except BackendError as error:
                    if not error.transient:
                        raise
                    # No turn was admitted. Empty turn id matches only the
                    # device's pending admission, never an executing request.
                    admitting = False
                    log_event(logger, logging.WARNING, 'robot.turn.admission_deferred',
                              'Backend unavailable; turn not admitted, session retained',
                              session_id=session_id, http_status=error.status,
                              reason=error.reason or error.code.value)
                    await ws.send_json({'type':'status','state':'cancelled',
                                        'session_id':session_id,'turn_id':''})
                    continue
                if session.config != initial_config:
                    raise ValueError('Configuration changed; reconnect required')
                turn_id = uuid4().hex
                # Do not reserve monthly quota merely because the firmware
                # opened its microphone. QuotaLLMAdapter performs admission
                # after STT, immediately before the first LLM provider call.
                # This also lets a disconnect/empty-audio turn end without an
                # orphaned token reservation.
                session.start_turn(turn_id)
                had_admitted_turn = True
                end_of_speech = (LocalAutoSileroBoundary(silence_ms=END_OF_SPEECH_SILENCE_MS)
                                 if execution_runtime == 'local' else None)
                last_timestamp = None
                mic_frames = mic_timestamp_gaps = 0
                mic_last_at = None
                admitting = False
                await ws.send_json({"type": "status", "state": "listening",
                    "session_id": session_id, "turn_id": turn_id})
            elif event.get('type') == 'listen' and event.get('state') == 'stop':
                if (not orch.accepting_input or orch.turn is None
                        or ('turn_id' in event and event['turn_id'] != orch.turn.turn_id)):
                    log_event(logger, logging.INFO, 'robot.ws.listen_stop_ignored',
                              'Ignored stop outside the admitted input turn',
                              session_id=session_id, reason_code='stale_or_inactive_turn')
                    continue
                log_event(logger, logging.INFO, 'robot.ws.listen_stop', 'Received listen.stop',
                          session_id=session_id, turn_ref=orch._ref(), state=orch.state.value,
                          audio_frames=mic_frames, protocol_version=version,
                          timestamp_gaps=mic_timestamp_gaps if version == 2 else None,
                          last_frame_gap_ms=(time.monotonic() - mic_last_at) * 1000
                          if mic_last_at is not None else None)
                end_of_speech = None
                if orch.turn is not None and orch.stop_input(orch.turn.turn_id):
                    await ws.send_json({"type": "status", "state": "processing",
                        "session_id": session_id, "turn_id": orch.turn.turn_id})
            elif event.get('type') == 'playback':
                if (orch.turn is None or orch.task is None or orch.task.done()
                        or event.get('turn_id') != orch.turn.turn_id
                        or (event.get('state') == 'complete' and output.complete.is_set())):
                    continue  # A terminal/previous turn cannot complete a new one.
                accepted = False
                try:
                    accepted = output.acknowledge(event)
                finally:
                    pa01_delete_diagnostic('playback.ack_received', session_ref=pa01_voice_session_ref(session_id),
                                           turn_ref=orch._ref(), accepted=accepted,
                                           matching_generation=bool(output.scope and
                                               event.get("playback_id") == output.scope.generation),
                                           ack_state=event.get("state") if event.get("state") in
                                               ('ready', 'complete', 'failed') else 'unknown',
                                           audio_frames=event.get("audio_chunks") if
                                               type(event.get("audio_chunks")) is int else None)
                if accepted and event.get('state') in ('complete', 'failed') and orch.task is not None:
                    await orch.task
                    recovered = await recover_failed_turn()
                    if not recovered and event.get('state') == 'complete':
                        await ws.send_json({"type": "status", "state": "complete",
                            "session_id": session_id, "turn_id": event.get("turn_id")})
            elif event.get('type') == 'abort':
                turn_id = event.get('turn_id')
                if not isinstance(turn_id, str) or not turn_id:
                    raise ValueError("Turn-scoped abort required")
                accepted = await orch.control(Control.ABORT, key=orch.key, turn_id=turn_id)
                await ws.send_json({"type": "status", "state": "cancelled" if accepted else "abort_ignored",
                    "session_id": session_id, "turn_id": turn_id})
            else:
                raise ValueError("Unsupported control")
    except WebSocketDisconnect as error:
        log_event(logger, logging.INFO, "robot.ws.peer_disconnected", "WebSocket disconnected during I/O",
                  session_id=session_id, turn_ref=getattr(orch, "_ref", lambda: None)(),
                  close_code=error.code, reason=error.reason, exc_info=True)
    except BackendError as error:
        log_event(logger, logging.WARNING, "robot.turn.backend_denied",
                  f"Backend denied robot WebSocket operation: {error.code.value} status={error.status}",
                  backend_code=error.code.value, http_status=error.status,
                  reason=error.reason or "unspecified")
        await ws.close(1013 if error.status is None or error.status >= 500 or error.status == 429 else 1008)
    except (ValueError, ValidationError, TimeoutError, CodecError) as error:
        log_event(logger, logging.WARNING, "robot.turn.protocol_failed",
                  "Robot WebSocket protocol operation failed",
                  error_type=type(error).__name__, session_id=session_id,
                  turn_ref=getattr(orch, "_ref", lambda: None)(), close_code=1008, exc_info=True)
        await ws.close(1008)
    except Exception as error:
        log_event(logger, logging.ERROR, "robot.turn.internal_failed",
                  "Robot WebSocket operation failed",
                  error_type=type(error).__name__, session_id=session_id,
                  turn_ref=getattr(orch, "_ref", lambda: None)(), close_code=1011, exc_info=True)
        await ws.close(1011)
    finally:
        if preview_target and state.nova_previews.get(preview_target) is notify:
            state.nova_previews.pop(preview_target, None)
        if notify is not None:
            notify.conversation_started()
            if notify.current and not notify.current[2].done():
                notify.current[2].set_result('interrupted')
        import anyio
        try:
            with anyio.CancelScope(shield=True):
                if heartbeat_task is not None:
                    heartbeat_task.cancel()
                    await asyncio.gather(heartbeat_task, return_exceptions=True)
                if notify_task is not None:
                    notify_task.cancel()
                    await asyncio.gather(notify_task, return_exceptions=True)
                if session is not None:
                    await session.invalidate()
        finally:
            if codec is not None:
                codec.close()
            if acquired:
                state.robot_slots.release()
