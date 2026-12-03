import pytest
import asyncio
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from app.n16r8_local import authorized, CpuSTTSettings, create_app, N16R8OllamaAdapter, select_model
from app.core.local_stt_config import LocalSTTSettings

def test_failed_voice_turn_closes_transport_instead_of_leaving_device_listening():
    from app.n16r8_local import close_failed_voice_turn
    class Socket:
        closed = None
        async def close(self, code, reason):
            self.closed = (code, reason)
    socket=Socket()
    asyncio.run(close_failed_voice_turn(socket))
    assert socket.closed == (1011, 'voice_turn_failed')


def test_private_token_and_network_are_both_required():
    token = "a" * 43
    assert authorized("192.168.1.20", "Bearer " + token, token, "192.168.1.0/24")
    assert not authorized("192.168.1.20", "Bearer wrong", token, "192.168.1.0/24")
    assert not authorized("8.8.8.8", "Bearer " + token, token, "192.168.1.0/24")
    assert not authorized("not-an-ip", "Bearer " + token, token, "192.168.1.0/24")


def test_cpu_profile_does_not_change_existing_cuda_defaults():
    assert CpuSTTSettings().device == "cpu"
    assert CpuSTTSettings().compute_type == "int8"
    assert LocalSTTSettings().device == "cuda"
    with pytest.raises(ValueError):
        LocalSTTSettings(device="cpu")


def test_tunnel_loopback_still_requires_token_and_explicit_opt_in():
    token = "a" * 43
    assert not authorized("127.0.0.1", "Bearer " + token, token, "192.168.1.0/24")
    assert authorized("127.0.0.1", "Bearer " + token, token, "192.168.1.0/24", True)
    assert not authorized("127.0.0.1", "Bearer wrong", token, "192.168.1.0/24", True)
    assert not authorized("8.8.8.8", "Bearer " + token, token, "192.168.1.0/24", True)


def test_server_denies_unauthorized_socket_before_accept(monkeypatch, tmp_path):
    from app.clients.local.llama import LlamaServerAdapter
    from app.clients.local.stt import LocalSTTAdapter
    from app.clients.local.voice import LocalTTSAdapter
    async def loaded(*args):
        return "llama3.2:latest"
    monkeypatch.setenv("N16R8_DEVICE_TOKEN", "a" * 43)
    monkeypatch.setenv("N16R8_MODELS_DIR", str(tmp_path))
    monkeypatch.setenv("N16R8_ALLOWED_NETWORK", "192.168.1.0/24")
    monkeypatch.setattr(N16R8OllamaAdapter, "discover_model", loaded)
    monkeypatch.setattr(LocalSTTAdapter, "load", loaded)
    monkeypatch.setattr(LocalTTSAdapter, "load", loaded)
    with TestClient(create_app()) as client:
        assert client.get("/ready").json()["ready"] is True
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/dev-robot"):
                pass


def test_explicit_model_survives_adding_another_ollama_model():
    models = [{"id": "gemma4:12b"}, {"id": "llama3.2:latest"}]
    assert select_model(models, "llama3.2:latest") == "llama3.2:latest"
    with pytest.raises(RuntimeError):
        select_model(models, "missing-model")
