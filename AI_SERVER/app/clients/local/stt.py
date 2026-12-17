"""In-memory Vietnamese STT using one faster-whisper model (CUDA or CPU) per process."""
import asyncio
import math
import re
import struct
import threading
from collections.abc import AsyncIterator, Callable

from app.core.local_stt_config import LocalSTTSettings
from app.models.audio import AudioError, ErrorCode, TranscriptionResult
from app.services.audio_context import AudioContext
from app.services.opus_codec import CodecError, OpusCodec, resample_pcm16
from app.core.logging import capture_stt_pcm

_models: dict[tuple[str, str, str, str], object] = {}
_model_lock = threading.Lock()


def _model_key(settings: LocalSTTSettings) -> tuple[str, str, str, str]:
    return (settings.model, str(settings.cache_dir), settings.device, settings.compute_type)


class LocalSTTAdapter:
    def __init__(self, settings: LocalSTTSettings | None = None, *,
                 model_factory: Callable[..., object] | None = None,
                 opus_factory: Callable[[int, int], object] = OpusCodec):
        self.settings = settings or LocalSTTSettings()
        self._model_factory = model_factory
        self._opus_factory = opus_factory

    def __repr__(self):
        return (f"LocalSTTAdapter(model={self.settings.model!r}, "
                f"device={self.settings.device!r}, compute_type={self.settings.compute_type!r})")

    async def load(self, context: AudioContext | None = None) -> None:
        operation = asyncio.to_thread(self._load_sync)
        if context is None:
            await asyncio.wait_for(operation, self.settings.timeout_seconds)
        else:
            await context.run(lambda: operation)

    def _load_sync(self):
        key = _model_key(self.settings)
        with _model_lock:
            if key not in _models:
                factory = self._model_factory
                if factory is None:
                    from faster_whisper import WhisperModel
                    factory = WhisperModel
                _models[key] = factory(
                    self.settings.model, device=self.settings.device,
                    compute_type=self.settings.compute_type,
                    download_root=str(self.settings.cache_dir), local_files_only=True)
        return _models[key]

    async def transcribe(self, audio, context: AudioContext) -> AsyncIterator[TranscriptionResult]:
        metadata = audio.metadata
        codec = metadata.codec.lower()
        if (metadata.channels != 1 or codec not in ("opus", "pcm", "pcm_s16le")
                or metadata.sample_rate_hz not in (8000, 12000, 16000, 24000, 48000)
                or (codec == "opus" and metadata.frame_duration_ms not in (10, 20, 40, 60))
                or (codec in ("pcm", "pcm_s16le") and metadata.sample_format != "s16le")):
            raise AudioError(ErrorCode.INVALID_METADATA)
        pcm = bytearray()
        input_bytes = 0
        opus = None
        try:
            while True:
                frame = await context.run(audio.read)
                if frame is None:
                    break
                payload = frame.payload
                input_bytes += len(payload)
                if input_bytes > self.settings.max_audio_bytes:
                    raise AudioError(ErrorCode.AUDIO_TOO_LARGE)
                if codec == "opus":
                    if opus is None:
                        try:
                            opus = self._opus_factory(metadata.sample_rate_hz,
                                                      int(metadata.frame_duration_ms))
                        except CodecError:
                            raise AudioError(ErrorCode.CODEC_UNAVAILABLE) from None
                    try:
                        decoded = opus.decode(payload)
                    except Exception:
                        raise AudioError(ErrorCode.INVALID_AUDIO) from None
                else:
                    if len(payload) % 2:
                        raise AudioError(ErrorCode.INVALID_AUDIO)
                    decoded = payload
                if metadata.sample_rate_hz != 16000:
                    try:
                        decoded = resample_pcm16(decoded, metadata.sample_rate_hz, 16000)
                    except CodecError:
                        raise AudioError(ErrorCode.INVALID_AUDIO) from None
                pcm.extend(decoded)
                if len(pcm) > self.settings.pcm_input_limit_bytes:
                    raise AudioError(ErrorCode.AUDIO_TOO_LARGE)
            if input_bytes == 0:
                raise AudioError(ErrorCode.EMPTY_AUDIO)
            if not pcm or len(pcm) % 2:
                raise AudioError(ErrorCode.INVALID_AUDIO)
            samples = struct.unpack("<" + "h" * (len(pcm) // 2), pcm)
            rms = math.sqrt(sum(value * value for value in samples) / len(samples))
            if rms < self.settings.silence_rms_threshold:
                yield TranscriptionResult("", True, self.settings.language)
                return
            pcm_bytes = bytes(pcm)
            pcm.clear()
            capture_stt_pcm(pcm_bytes)
            text = await context.run(lambda: asyncio.to_thread(self._transcribe_sync, pcm_bytes))
            context.check()
            yield TranscriptionResult(text, True, self.settings.language)
        except AudioError:
            raise
        except (TimeoutError, asyncio.TimeoutError):
            raise AudioError(ErrorCode.DEADLINE_EXCEEDED) from None
        except Exception:
            raise AudioError(ErrorCode.PROVIDER_FAILED) from None
        finally:
            pcm.clear()
            if opus is not None:
                try:
                    opus.close()
                except Exception:
                    pass

    def _transcribe_sync(self, pcm: bytes) -> str:
        import numpy as np
        model = self._load_sync()
        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        vietnamese = self.settings.vietnamese_checkpoint
        # PhoWhisper was trained without timestamps; asking it for them makes it invent text.
        timing = {"without_timestamps": True} if vietnamese else {
            "word_timestamps": True,
            "hallucination_silence_threshold": self.settings.vad_min_silence_ms / 1000}
        segments, _ = model.transcribe(
            samples, language=self.settings.language, task="transcribe",
            beam_size=self.settings.beam_size, vad_filter=True,
            vad_parameters={"min_silence_duration_ms": self.settings.vad_min_silence_ms},
            condition_on_previous_text=False, **timing)
        text = " ".join(
            segment.text.strip() for segment in segments
            if isinstance(segment.text, str) and segment.text.strip()).strip()
        if vietnamese:
            # It writes lower case and spells numbers out; the handlers read digits.
            text = spoken_numbers_to_digits(text)
            text = text[:1].upper() + text[1:]
        return restore_session_word(text)


# How faster-whisper often writes "buổi" and the other words of a planning request.
_SESSION_WORD = r'(?:bụi|búi|bùi|bui|bồi|bối|buội|buỗi|buối|bủi|bổi|buồi)'
_SESSION_COUNT = r'(?:\d{1,3}|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười)'
_NOT_A_SESSION = r'(?!\s+(?:hoa|cỏ|cây|tre|chuối))'


def restore_session_word(text: str) -> str:
    """Write the planning words back; any other sentence is returned unchanged."""
    # Heard on the board: "Xóa lịch" as "Só lịch/lệch", "ngày chín" as "ngày chiến",
    # and a lone "số một" as "số mẫu/mực".
    for pattern, spelled in (
            # "Hê lô AIVA" is heard as "Hê lô hai bà/ai bạ/bai ba": the greeting says nothing else.
            (r'^\s*(?:hê\s*lô|hello|a\s*lô)\s+(?:hai|ai|bai|bài|hay|ây)\s+(?:bà|ba|bạ|bả|và)\b[\s,.!?]*(?=\S)', ''),
            (r'^(\s*)(?:só|xó)\s+(?:lịch|lệch)\b', r'\1Xóa lịch'),
            (r'\bngày\s+chiến(?=\s+tháng\s+\d)', 'ngày 9'),
            # "2027" also arrives as "2002 bảy", and "lịch họp phụ huynh" as "lịch hoặc/hộp phụ huynh".
            (r'\bnăm\s+200([23])\s+(một|mốt|hai|ba|bốn|tư|lăm|sáu|bảy|bẩy|tám|chín)\b',
             lambda found: f'năm 20{found[1]}{_UNIT[found[2].lower()]}'),
            (r'\b(lịch)\s+(?:hoặc|hộp)(?=\s+(?:phụ huynh|nhóm|lớp|công ty|khoa|tổ|dự án)\b)', r'\1 họp'),
            (r'^(\s*)số\s+(?:mẫu|mực)(?=\s*[.!]?\s*$)', r'\1Số 1'),
            # "nhắc mình ... giờ" arrives as "nhắt/nhất mình", "giúp mình" as "sức mình".
            (r'(^\s*|\bquên\s+|\bmà\s+|,\s*)(?:nhắt|nhấp|nhất)(?=\s+(?:mình|tôi)\b[^.?!]*\b(?:giờ|phút)\b)', r'\1nhắc'),
            (r'\b(tạo|lập|đặt)\s+(?:sức|suốt)(?=\s+(?:mình|tôi)\b)', r'\1 giúp'),
            # "Hủy đi" on its own arrives as "Thuê đi/Gởi đi"; cancelling never changes data.
            (r'^(\s*)(?:thuê|gởi|khuỳ|thuỷ|thủy)\s+đi(?=\s*[.!]?\s*$)', r'\1Hủy đi'),
            # Board 18/12: "Hủy bản nháp" arrives as "Khuỷ bản nháp".
            (r'^(\s*)(?:khuỷ|khuỳ|khủy|thuỷ|thủy|quỷ)\s+(?=(?:bản|lịch)\s+nháp\s*[.!]?\s*$)', r'\1Hủy '),
            # Board 18/12: "Dời buổi một của kế hoạch … sang …" arrives twice as "Giờ buổi …".
            (r'^(\s*)giờ\s+(?=buổi\s+\S+\s+(?:của\s+)?kế\s+hoạch\s.*\bsang\b)', r'\1Dời '),
            # "Xóa lịch" as "xóa ly", "8 giờ rưỡi sáng" as "giờ giữ sáng", "nhớ là mình" as "nhớ là bình".
            (r'^(\s*(?:xóa|xoá|hủy|huỷ)\s+)ly\b(?!\s+(?:cà|nước|trà|sữa|rượu|bia))', r'\1lịch'),
            (r'(\d\s*giờ)\s+(?:giữ|giới)(?=\s+(?:sáng|trưa|chiều|tối)|\s+tôi(?:\s+(?:nhé|nha|nhá|đi))?\s*[.!]?\s*$)', r'\1 rưỡi'),
            (r'^(\s*hãy\s+nhớ(?:\s+là)?\s+)bình(?=\s+(?:thích|ghét|dị ứng|tên|hay|thường))', r'\1mình'),
            # Heard while testing: "Tạo lịch đi chợ" as "Đạo lịch bi chợ", "nửa tiếng" as "nửa tiền".
            (r'^(\s*)đạo(?=\s+lịch\b)', r'\1Tạo'),
            (r'\b(lịch)\s+bi\b(?![\s-]*a\b)', r'\1 đi'),
            (r'\b(nửa|một|\d+)\s+tiền(?=\s+nữa\b)', r'\1 tiếng'),
            (r'\b(\d{1,2}|sáu|bảy|tám|chín)\s+sở(?=\s+(?:gọi|nhắc)\b)', r'\1 giờ'),
            (r'\bbáo\s+thước\b', 'báo thức'),
            # "9am đến 10am" is spoken English for 9 giờ sáng đến 10 giờ sáng.
            (r'\b(\d{1,2})\s*a\.?m\b\.?', r'\1 giờ sáng'),
            (r'\b(\d{1,2})\s*p\.?m\b\.?', lambda found: f"{found[1]} giờ " + ('trưa' if int(found[1]) == 12 else 'chiều' if int(found[1]) < 6 else 'tối')),
            (r'\b(kế hoạch\s+của)\s+bình\b', r'\1 mình'),
            # "mình" and "quên" heard as "bình" and "quân" before a question or a removal.
            (r'\bbình(?=\s+(?:có|còn)\s+(?:lịch|bận|rảnh|học|họp|gì)\b)', 'mình'),
            (r'^(\s*)quân(?=\s+(?:tên|chuyện)\b)', r'\1Quên'),
            (r'\bnhấp\s+nhở\b', 'nhắc nhở'),
            (r'(\b(?:giờ|nay|mai|nữa)\s+)(?:nhớ\s+)?(?:nhắt|nhấp|nhất)(?=\s+(?:mình|tôi)\s)', r'\1nhắc'),
            # "30 phút nữa" heard as "30 phút nữ" before the verb of the reminder.
            (r'\b(phút|tiếng)\s+nữ(?=\s+(?:nhắc|gọi|báo)\b)', r'\1 nữa'),
            (r'^(\s*)(?:anh |ê )?(?:hấp|áp)(?=\s+(?:mình|tôi)\s+\d+\s+(?:phút|tiếng|giờ)\b)', r'\1nhắc'),
            (r'^(\s*)anh(?=\s+nhắc\s+(?:mình|tôi)\s+\d+\s+(?:phút|tiếng)\s+nữa\b)', r'\1Ê'),
            (r'^(\s*)rời(?=\s+lịch\b[^.?!]*\b(?:sang|đến|tới)\b)', r'\1Dời'),
            (r'^(\s*)toán(?=\s+lịch\b[^.?!]*\bđi\b)', r'\1Xóa'),
            (r'^(\s*)chủ\s+nghĩa(?=\s+(?:mình|tôi)\s+(?:có|bận|rảnh)\b)', r'\1Chủ nhật'),
            (r'^(\s*(?:hãy\s+nhớ|quên)\s+tên\s+)bình(?=\s+(?:là|đi)\b)', r'\1mình'),
            (r'^(\s*)(?:só|sóa|xó)(?=\s+(?:nhắc nhở|kế hoạch)\b)', r'\1Xóa'),
            (r'\b(phút|tiếng)\s+đữa\b', r'\1 nữa'),
            # Simulated voice runs: "Ờ/Ừm" before a command, "hai mươi", "bảy giờ", "sáu giờ rưỡi",
            # "chắc tầm" and "Thôi hủy đi nha" (the last one only ever drops a draft).
            (r'^\s*(?:cường|cương|cờ|cơ|gương|ta|ờ|ừm)\s+(?:mà\s+)?(?=(?:tạo|đặt|cạo)\s+(?:lịch|cho)\b)', ''),
            (r'^(\s*)(?:cạo|thạo)(?=\s+lịch\b)', r'\1Tạo'),
            # Sim 17/12: 'lịch' heard as 'chị/luật' after the verb, 'ừm' as 'cơm', 'chiều' as 'triệu/chiêu'.
            (r'^(\s*(?:[^\W\d_]+\s+)?(?:tạo|đặt))\s+(?:chị|luật)\b', r'\1 lịch'),
            (r'^(\s*)(?:cơm|hơm|ơm)\s+(?=(?:tầm|khoảng|chắc|\d))', r'\1'),
            (r'(\d\s*giờ(?:\s+(?:rưỡi|\d{1,2}(?:\s+phút)?))?)\s+(?:triệu|chiêu)\b', r'\1 chiều'),
            # Sim 17/12 tasks and edits: "Dời hạn" as "Giới hạn", "nộp" as "mục/đột", "hạn" as "hạng",
            # "Xóa" as "Phá", "Đổi nhắc đi đổ rác" as "Đồ nhắc đi đồ giắt", "hai mươi sáu" as "20 gió".
            (r'\bcông\s+việt\b', 'công việc'),
            (r'^(\s*)giới(?=\s+hạn\s+(?:công việc|việc)\b)', r'\1Dời'),
            (r'^(\s*)giời(?=\s+(?:lịch|hạn)\b)', r'\1Dời'),
            (r'^(\s*)đội(?=\s+nhắc\b)', r'\1Đổi'),
            (r'\b(?:mục|đột|nột)(?=\s+(?:báo cáo|bài tập|hồ sơ|đơn)\b)', 'nộp'),
            (r'\bhạng(?=\s+(?:ngày|vào|đến|chót)\b)', 'hạn'),
            (r'^(\s*)(?:phá|phó|giá)(?=\s+(?:công việc|lịch|nhắc nhở|nhắc|kế hoạch)\b)', r'\1Xóa'),
            (r'\b(việc)\s+một(?=\s+(?:báo cáo|bài tập|hồ sơ|đơn)\b)', r'\1 nộp'),
            (r'^(\s*)đồ(?=\s+nhắc\b)', r'\1Đổi'),
            (r'\bđồ\s+(?:giắt|rác|dác)\b', 'đổ rác'),
            (r'\bngày\s+([123])0\s+(?:gió|sáu|giáu)(?=\s+tháng\b)', lambda found: f'ngày {found[1]}6'),
            (r'(\d\s*(?:phút|tiếng))\s+(?:hời|thời|thơi)(?=(?:\s+(?:nha|nhé|nhá|nhà|nga|na|nà))?\s*[.!]?\s*$)', r'\1 thôi'),
            (r'\blúc\s+bao(?=\s+giờ\s+(?:sáng|chiều)\b)', 'lúc 3'),
            # "10 giờ tối nhé" heard as "10 sợ tôi nhé", "tháng mười hai" as "tháng 10 hài".
            (r'\b(\d{1,2})\s+(?:sợ|sờ|sở)(?=\s+(?:sáng|trưa|chiều|tối)\b|\s+tôi(?:\s+(?:nhé|nha|nhá|đi))?\s*[.!]?\s*$)', r'\1 giờ'),
            (r'\btháng\s+10\s+hài\b(?!\s+(?:kịch|hước))', 'tháng 12'),
            (r'(\d\s*giờ(?:\s+rưỡi)?)\s+tôi(?=(?:\s+(?:nhé|nha|nhá|đi))?\s*[.!]?\s*$)', r'\1 tối'),
            (r'^(\s*)đặc\s+(?:liệt|lịch)(?=\s)', r'\1Đặt lịch'),
            (r'\b(lịch|đi)\s+cách(?=\s+tóc\b)', r'\1 cắt'),
            (r'\bngày\s+hay\s+mươi(?:\s+([1-9]))?(?=\s+tháng\b)', lambda found: f"ngày {20 + int(found[1] or 0)}"),
            (r'\btháng\s+(?:người|mười)\s+hai\b', 'tháng 12'),
            (r'\b(đến|tới|lúc|từ)\s+bả(?=\s+giờ\b)', r'\1 7'),
            (r'\bsau(?=\s+giờ\s+(?:rưỡi|dưới|sáng|chiều|tối|\d))', '6'),
            (r'(\d\s*(?:giờ|tiếng))\s+(?:dưới|giữ)\b', r'\1 rưỡi'),
            (r'^(\s*)(?:chất|chắc)\s+(?:đầm|tầm)(?=\s+\d)', r'\1Chắc tầm'),
            (r'^(\s*)(?:tôi|thơi|thời|thôi|hơi)\s+(?:hủy|huỷ|quỷ)\s+đi(?:\s+(?:nhà|nha|nga|na|nà|nào|nhá|né|nhạc))?(?=\s*[.!]?\s*$)',
             r'\1Thôi hủy đi nha')):
        text = re.sub(pattern, spelled, text, flags=re.I)
    planning = (rf'kế hoạch|mỗi\s+{_SESSION_WORD}\s+\d+\s*(?:phút|tiếng)'
                rf'|tổng(?:\s+(?:cộng|còn|số))?\s+{_SESSION_COUNT}\s+{_SESSION_WORD}\b')
    if not re.search(planning, text, re.I):
        return text
    for pattern, spelled in (
            (rf'\b({_SESSION_COUNT}|mỗi)(\s+){_SESSION_WORD}\b{_NOT_A_SESSION}', r'\1\2buổi'),
            (rf'\b{_SESSION_WORD}(?=\s+(?:sáng|trưa|chiều|tối)\b)', 'buổi'),
            (r'^(\s*)(?:đập|tập|lặp|lạp)(?=\s+kế hoạch\b)', r'\1Lập'),
            # "Dời hạn kế hoạch X đến ngày ..." is heard as "Giới hạn ...", on the board too.
            (r'^(\s*)giới(?=\s+hạn\s+kế hoạch\b.*\bngày\b)', r'\1Dời'),
            (r'\b(thay đổi|đổi|dời|chỉnh|gia)\s+hạt(?=\s+kế hoạch\b.*\bngày\b)', r'\1 hạn'),
            (r'(?<=\d)(\s+)(?:để|đế)(?=\s+ngày\s+\d)', r'\1đến'),
            (r'(tháng\s+\d{1,2})\s*,\s*(?=20\d\d\b)', r'\1 năm ')):
        text = re.sub(pattern, spelled, text, flags=re.I)
    return text


_UNIT = {'một': 1, 'mốt': 1, 'hai': 2, 'ba': 3, 'bốn': 4, 'tư': 4, 'năm': 5, 'lăm': 5, 'nhăm': 5,
         'sáu': 6, 'bảy': 7, 'bẩy': 7, 'tám': 8, 'chín': 9}
_DIGIT = {**_UNIT, 'không': 0}
_QUANTITY_BEFORE = frozenset('ngày tháng lúc số mùng mồng'.split())
_QUANTITY_AFTER = rf'giờ|phút|giây|tiếng|buổi|ngày|tuần|tháng|năm|lịch|{_SESSION_WORD}'
# After these, "năm" is the year itself ("sang năm", "mỗi năm"), not five.
_YEAR_BEFORE = frozenset('sang qua cuối đầu mỗi hằng hàng từng'.split())


def _below_hundred(words: list[str], at: int) -> tuple[int, int]:
    """Value and word count of a number under 100 starting at words[at]; (0, 0) if none."""
    first = words[at] if at < len(words) else ''
    second = words[at + 1] if at + 1 < len(words) else ''
    if first == 'mười':
        # "mười năm" is ten years, "mười lăm" is fifteen.
        if second in _UNIT and second not in ('năm', 'mốt'):
            return 10 + _UNIT[second], 2
        return 10, 1
    if first not in _UNIT:
        return 0, 0
    if second == 'mươi':
        third = words[at + 2] if at + 2 < len(words) else ''
        if third in _UNIT and third != 'năm':
            return _UNIT[first] * 10 + _UNIT[third], 3
        return _UNIT[first] * 10, 2
    if second in ('mốt', 'lăm', 'nhăm'):
        return _UNIT[first] * 10 + _UNIT[second], 2
    return _UNIT[first], 1


def _below_thousand(words: list[str], at: int) -> tuple[int, int]:
    first = words[at] if at < len(words) else ''
    if (first in _DIGIT) and words[at + 1:at + 2] == ['trăm']:
        value, used = _DIGIT[first] * 100, 2
        if words[at + 2:at + 3] in (['linh'], ['lẻ']) and words[at + 3:at + 4] and words[at + 3] in _UNIT:
            return value + _UNIT[words[at + 3]], 4
        rest, more = _below_hundred(words, at + 2)
        return value + rest, used + more
    return _below_hundred(words, at)


def _spoken_number(words: list[str], at: int) -> tuple[int, int]:
    digits = words[at:at + 4]
    # A year read digit by digit: "hai không hai bảy".
    if len(digits) == 4 and digits[:2] == ['hai', 'không'] and all(word in _DIGIT for word in digits):
        return int(''.join(str(_DIGIT[word]) for word in digits)), 4
    # "năm hai nghìn hai bảy" is the year 2027, not "2002 bảy".
    if (words[at - 1:at] == ['năm'] and words[at:at + 1] == ['hai'] and words[at + 1:at + 2] in (['nghìn'], ['ngàn'])
            and words[at + 2:at + 3] in (['hai'], ['ba']) and words[at + 3:at + 4]
            and words[at + 3] in _UNIT and words[at + 3] != 'năm'):
        return 2000 + _UNIT[words[at + 2]] * 10 + _UNIT[words[at + 3]], 4
    # A day said without "mươi": "ngày hai tám tháng hai" is the 28th, not "2 8".
    if (words[at - 1:at] and words[at - 1] in ('ngày', 'mùng', 'mồng') and words[at:at + 1] in (['hai'], ['ba'])
            and words[at + 2:at + 3] == ['tháng'] and words[at + 1] in _UNIT and words[at + 1] != 'năm'):
        day = _UNIT[words[at]] * 10 + _UNIT[words[at + 1]]
        if day <= 31:
            return day, 2
    value, used = _below_thousand(words, at)
    if used and words[at + used:at + used + 1] in (['nghìn'], ['ngàn']):
        rest, more = _below_thousand(words, at + used + 1)
        return value * 1000 + rest, used + 1 + more
    return value, used


def spoken_numbers_to_digits(text: str) -> str:
    """Write spoken Vietnamese quantities as digits; ordinary words that sound alike stay."""
    spans = [match.span() for match in re.finditer(r'\w+', text)]
    lower = [text[start:end].lower() for start, end in spans]
    # Punctuation ends a number: each word is only joined to the next across plain spaces.
    joined = [text[spans[i][1]:spans[i + 1][0]].isspace() for i in range(len(spans) - 1)] + [False]
    pieces, copied, at = [], 0, 0
    while at < len(spans):
        reach = at
        while joined[reach]:
            reach += 1
        words = lower[:reach + 1]
        value, used = _spoken_number(words, at)
        before = lower[at - 1] if at else ''
        after = words[at + 1] if at + 1 < len(words) else ''
        if used == 1 and words[at] != 'mười':
            word = words[at]
            year_word = word == 'năm' and before not in _QUANTITY_BEFORE and (
                before in _YEAR_BEFORE or after in _UNIT or after == 'mười')
            quantity = before in _QUANTITY_BEFORE or re.fullmatch(_QUANTITY_AFTER, after)
            if (year_word or not quantity or before == 'thứ'
                    or (word == 'một' and re.fullmatch(rf'buổi|lần|{_SESSION_WORD}', before))):
                used = 0
        if not used or before == 'thứ':
            at += 1
            continue
        pieces += [text[copied:spans[at][0]], str(value)]
        copied, at = spans[at + used - 1][1], at + used
    return ''.join(pieces) + text[copied:]
