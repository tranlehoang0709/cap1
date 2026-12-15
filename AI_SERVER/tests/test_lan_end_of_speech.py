"""The LAN robot path ends a local turn after 3 s of quiet that follows speech."""
from app.api.lan_robot import END_OF_SPEECH_SILENCE_MS
from app.api.robot_websocket import LocalAutoListenBoundary

FRAME_MS = 32  # Silero window used by LocalAutoSileroBoundary


def boundary():
    return LocalAutoListenBoundary(silence_ms=END_OF_SPEECH_SILENCE_MS, frame_ms=FRAME_MS)


def feed(item, active, milliseconds):
    return any([item.feed(active) for _ in range(milliseconds // FRAME_MS)])


def test_quiet_without_speech_never_ends_the_turn():
    assert not feed(boundary(), False, 60_000)


def test_ends_only_after_three_seconds_of_quiet_after_speech():
    item = boundary()
    assert not feed(item, True, 1_000)
    assert not feed(item, False, 2_900)
    assert feed(item, False, 200)


def test_a_pause_shorter_than_three_seconds_keeps_the_turn_open():
    item = boundary()
    for _ in range(20):  # far longer than the former 15 s turn
        assert not feed(item, True, 1_000)
        assert not feed(item, False, 2_500)
    assert feed(item, False, 600)
