"""Provider-neutral runner with bounded output, isolated history and half duplex."""

import asyncio
import difflib
import unicodedata
from collections import deque
from collections.abc import AsyncIterator
import os
import re
import logging
import time
import json
from dataclasses import replace
from datetime import datetime, timezone
from typing import Protocol

from app.core.llm_config import LLMSettings
from app.models.audio import AudioError, ErrorCode, TranscriptionResult, positive_int
from app.models.llm import (
    ConversationKey, LLMError, LLMErrorCode, LLMRequest, LLMResult, Message,
    ProviderDelta, ProviderDone, ProviderToolCall, TextChunk,
)
from app.services.audio_context import AudioContext
from app.services.turn_input import HalfDuplexTurn, TurnPhase
from app.core.logging import get_logger, log_event, trace_event

logger = get_logger("llm_runner")


class LLMAdapter(Protocol):
    def stream(self, request: LLMRequest, context: AudioContext) -> AsyncIterator[ProviderDelta | ProviderToolCall | ProviderDone]: ...


# ---------------------------------------------------------------------------
# Natural wording of a verified business reply.
#
# Workflows decide WHAT is said (proposal, receipt, answer) and stay the only
# authority for it. The model may only say the same verified text in its own
# words, so it also knows what it told the user. Anything that drops a fact,
# adds a number, changes a question into a statement (or back) or flips a
# negation is discarded and the original workflow text is spoken instead.
# ---------------------------------------------------------------------------
_REWORD_MAX_CHARS = 420
_REWORD_TIMEOUT_SECONDS = 9.0
# Words a template says around its facts; everything else (titles, names) must survive.
_TEMPLATE_WORDS = frozenset((
    'bạn tôi mình anh chị em có không đã được đúng muốn xác nhận lưu tạo đặt xóa xoá sửa đổi cập nhật nhắc nhở '
    'lịch kế hoạch công việc sở thích thói quen ghi nhớ thông tin yêu cầu hôm nay mai ngày tháng năm từ đến '
    'giờ phút lúc buổi sáng trưa chiều tối đêm vào của và là cho nhé nha chứ hay để giữ nguyên vẫn chưa độc '
    'lập trước sau còn tổng cộng hạn đang chờ ạ à ơi thì sẽ cần nào gì này đó rồi các những một hai ba bốn '
    'năm sáu bảy tám chín mười việc tên về với cũng nữa thêm bỏ hủy huỷ dời chuyển kết thúc bắt đầu đầu '
    'cuối tuần sự kiện nhiệm vụ mục tiêu tiến độ hoàn thành trong ngoài khi nếu hoặc thế vậy ra lại '
    'tìm thấy phù hợp hiện chưa kèm lên xuống bằng theo như mà cả chỉ rất quá lắm '
    'hãy nêu rõ vui lòng xong thời gian bị khác').split())
# A proposal must not come back sounding finished, nor a receipt sounding like a plan.
_DONE = re.compile(r'\b(?:đã|rồi|xong|hoàn tất)\b', re.I)
_NEGATION = re.compile(r'\b(?:không|chưa|chẳng|đừng)\b', re.I)
_LIST_MARK = re.compile(r'(?<![\w/.,-])\d{1,2}\.\s+(?=[a-zà-ỹ\[])', re.I)
_NO_REWORD = re.compile(r'xác minh|không thể|lỗi|thất bại|hết hạn|không còn hiệu lực|phiên|bản nháp', re.I)

_REWORD_INSTRUCTION = (
    'Hệ thống vừa xử lý yêu cầu của người dùng và có kết quả ĐÃ ĐƯỢC XÁC MINH bên dưới. '
    'Hãy nói lại đúng kết quả đó bằng một hoặc hai câu tiếng Việt tự nhiên, thân thiện như đang trò chuyện, '
    'đúng cách xưng hô của bạn, bằng lời của chính bạn: không chép lại nguyên văn câu kết quả. '
    'Giữ nguyên mọi con số, giờ, ngày, tên việc, tên người; không thêm thông tin, '
    'không hứa thêm, không đánh số danh sách. Nếu kết quả là một câu hỏi xác nhận có/không thì bạn vẫn hỏi '
    'đúng điều đó và kết thúc bằng đúng một câu hỏi; nếu không phải câu hỏi thì không hỏi gì thêm. '
    '{state} Chỉ trả lời nội dung câu nói, không giải thích.\n'
    'Người dùng nói: «{said}»\nKết quả đã xác minh: «{reply}»')
_STATE_DONE = 'Việc này ĐÃ hoàn tất.'
_STATE_NOT_DONE = ('Việc này CHƯA được thực hiện (chỉ là lời hỏi hoặc lời đề nghị), '
                   'tuyệt đối không dùng các từ “đã”, “rồi”, “xong”.')
# A lookup or notice: read the data back as information, never turn it into an offer or a receipt.
_STATE_INFO = ('Đây là thông tin tra cứu hoặc thông báo, không phải đề nghị: kể lại các mục đó cho người dùng '
               'như đang nói chuyện, không hỏi có muốn làm gì, không nói là vừa lưu hay vừa ghi nhận.')


def _reword_state(original):
    if '?' in original:
        return _STATE_NOT_DONE
    return _STATE_DONE if _DONE.search(original) and not _NEGATION.search(original) else _STATE_INFO


def _reword_facts(text):
    text = _LIST_MARK.sub('', text)
    numbers = set(re.findall(r'\d+', text))
    words = {word for word in re.findall(r'[^\W\d_]+', text.casefold())
             if len(word) >= 2 and word not in _TEMPLATE_WORDS}
    return numbers, words


def reworded_keeps_facts(original, reworded, said=''):
    """True only when ``reworded`` says what ``original`` says, in other words.

    A number may be added only when the user just said it ("ngày 21 tháng 12 của năm nào?")."""
    if not isinstance(reworded, str):
        return False
    reworded = reworded.strip()
    if (not reworded or len(reworded) > max(160, 2 * len(original)) or re.search(r'[\n*#`_]|«|»', reworded)
            or re.search(r'(?<![\w/.,-])\d{1,2}\.\s', reworded)):
        return False
    numbers, words = _reword_facts(original)
    new_numbers, new_words = _reword_facts(reworded)
    if not numbers <= new_numbers or not new_numbers - numbers <= _reword_facts(said or '')[0]:
        return False
    missing = words - new_words
    if len(missing) > (0 if len(words) <= 8 else len(words) // 10):
        return False
    asks = '?' in original
    # The same questions, no extra ones; it ends on a question when the workflow's text does.
    if (asks != ('?' in reworded) or (original.rstrip().endswith('?') and not reworded.endswith('?'))
            or reworded.count('?') > max(1, original.count('?'))):
        return False
    # "Chưa tìm thấy ... đã ghi nhớ" is not a receipt: the negation rule below guards it.
    # A closing "... không?"/"... chưa?" only asks; it negates nothing.
    negated = _NEGATION.search(re.sub(r'\b(?:không|chưa)\s*\?', '?', original, flags=re.I))
    done, now_done = bool(_DONE.search(original)), bool(_DONE.search(reworded))
    # Never sound finished when the workflow did not finish; a receipt must still sound finished.
    if not negated and done != now_done:
        return False
    return bool(_NEGATION.search(original)) == bool(_NEGATION.search(reworded)) or asks


async def _side_text(adapter, request, context, timeout):
    """One short text answer from the model, without tools; (complete, text)."""
    stream = None
    parts = []
    try:
        stream = getattr(adapter, 'reword_adapter', adapter).stream(request, context)

        async def collect():
            async for event in stream:
                if isinstance(event, ProviderDelta):
                    parts.append(event.text)
                elif isinstance(event, ProviderDone):
                    return event.complete
                else:
                    return False
            return False
        complete = await asyncio.wait_for(collect(), timeout)
    except asyncio.CancelledError:
        raise
    except Exception:
        complete = False
    finally:
        if stream is not None:
            try:
                await stream.aclose()
            except Exception:
                pass
    return complete, ''.join(parts).strip().strip('"“”')


async def reword_verified_reply(adapter, request, original, context, said):
    """The workflow's reply in the model's own words, or ``original`` unchanged."""
    if (os.getenv('AIVA_NATURAL_BUSINESS_REPLY', 'true').lower() == 'false' or not isinstance(original, str)
            or not original.strip() or len(original) > _REWORD_MAX_CHARS or _NO_REWORD.search(original)):
        return original
    asked = replace(request, transcript=_REWORD_INSTRUCTION.format(
                        said=(said or '').strip()[:300], reply=original,
                        state=_reword_state(original)),
                    history=(), tools=(), tool_choice='auto', continuation=False, pending_context=None)
    started = time.monotonic()
    complete, reworded = await _side_text(adapter, asked, context, _REWORD_TIMEOUT_SECONDS)
    kept = bool(complete) and reworded_keeps_facts(original, reworded, said)
    log_event(logger, logging.INFO, 'llm.reword', 'Verified reply reworded' if kept else 'Verified reply kept',
              kept=kept, latency_ms=(time.monotonic() - started) * 1000, stage='llm')
    return reworded if kept else original


# ---------------------------------------------------------------------------
# What the user meant, when the speech recogniser misheard it.
#
# The model reads the heard words with the last turns of this conversation and
# writes the sentence the user most likely said ("Giờ lịch học nhóm sang ngày
# 24" -> "Dời lịch ..."). The result is only a corrected transcript: the same
# workflows, proposals and confirmations still decide everything. It may not
# add a number the user did not say, drop a negation, or grow into a new
# request; on any doubt or delay the heard words are used unchanged.
# ---------------------------------------------------------------------------
_REPAIR_TIMEOUT_SECONDS = 3.0
_REPAIR_MAX_CHARS = 220
_REPAIR_SYSTEM = ('Bạn sửa lỗi nhận dạng giọng nói tiếng Việt cho trợ lý quản lý lịch, nhắc nhở, '
                  'công việc, kế hoạch và ghi nhớ. Chỉ in ra đúng một câu đã sửa.')
_REPAIR_INSTRUCTION = (
    'Máy vừa nghe người dùng nói câu trong «Máy nghe được». Máy hay nghe nhầm âm tiếng Việt '
    '(ví dụ “Dời” thành “Giờ”, “Đồng ý” thành “Hở ý”, “hủy” thành “hỷ”, “lịch” thành “địch”). '
    'Dựa vào hội thoại gần nhất, viết lại đúng câu người dùng thực sự muốn nói.\n'
    'Quy tắc: chỉ thay chữ bị nghe nhầm bằng chữ đúng, giữ nguyên ý và độ dài câu của người dùng; '
    'hội thoại chỉ để hiểu ngữ cảnh, tuyệt đối không chép chữ, ngày, giờ hay tên từ hội thoại vào câu; '
    'nếu người dùng đang trả lời câu trợ lý vừa hỏi thì giữ nguyên câu trả lời ngắn, '
    'không biến nó thành lệnh mới, không thêm “Tạo lịch”, “Đặt lịch” hay động từ ra lệnh nào; '
    'không trả lời, không thêm yêu cầu mới; '
    'bỏ hẳn lời gọi robot ở đầu câu (như “Hello AIVA”, “Hây lô ai va”, “Hé lô hai ba”), không thay bằng lời chào; '
    'nếu không chắc người dùng muốn nói gì thì in lại nguyên câu; '
    'số đọc rời liền nhau như “2 hai” hay “2 2” là một số (22); '
    'giữ mọi chữ phủ định (không, chưa, đừng); '
    'nếu câu đã đúng thì in lại nguyên câu.\n'
    'Từ hay dùng: đồng ý, ok, được, hủy, thôi hủy đi, hủy đề xuất, lưu dù trùng, sửa, dời, đổi, xóa, tạo lịch, '
    'nhắc nhở, công việc, kế hoạch, hạn, ngày, tháng, năm, giờ, phút, rưỡi, sáng, trưa, chiều, tối.\n'
    '{history}Máy nghe được: «{heard}»\nCâu đúng:')
_REPAIR_DIGITS = {'không': '0', 'một': '1', 'mốt': '1', 'hai': '2', 'ba': '3', 'bốn': '4', 'tư': '4',
                  'năm': '5', 'lăm': '5', 'sáu': '6', 'bảy': '7', 'tám': '8', 'chín': '9', 'mười': '10'}
_REPAIR_NEGATION = re.compile(r'\b(?:không|chưa|chẳng|đừng)\b', re.I)
# Words that are already understood: no model call, no added delay.
_REPAIR_CLEAR = re.compile(
    r'\s*(?:đồng ý(?: lưu)?|ok|okay|được|có|lưu đi|thôi hủy đi(?: nha| nhé)?|hủy(?: đi| đề xuất)?|không)[.!]?\s*', re.I)


_REPAIR_COMMANDS = frozenset('tạo đặt thêm dời đổi sửa xóa xoá hủy huỷ nhắc lập'.split())
_REPAIR_FILLERS = frozenset('nhé nha nhá nhe đi ạ á à ạ thôi nhỉ mà đó ấy ơ ờ ừ ừm thì luôn với cái'.split())


_REPAIR_MIN_SOUND = 0.45


def _repair_words(text):
    return re.findall(r'\w+', text.casefold())


def _repair_sound(text):
    """Letters without tone marks: how close two Vietnamese phrases sound."""
    text = unicodedata.normalize('NFD', text.casefold()).replace('đ', 'd')
    text = ''.join(char for char in text if unicodedata.category(char) != 'Mn')
    return ' '.join(re.findall(r'\w+', text))


def _repair_numbers(heard):
    """Numbers the user said, and numbers formed by saying them one after another."""
    tokens = []
    for word in re.findall(r'\d+|[^\W\d_]+', heard.casefold()):
        tokens.append(word if word.isdigit() else _REPAIR_DIGITS.get(word))
    allowed = set()
    for start in range(len(tokens)):
        joined = ''
        for token in tokens[start:start + 3]:
            if token is None:
                break
            joined += token
            allowed.add(joined.lstrip('0') or '0')
    return allowed


def _repair_drops_words(heard_words, repaired_words):
    """True when words go from the middle of the sentence (a name, a date), not a call, a cut-off end or a filler."""
    folded_heard = [_repair_sound(word) for word in heard_words]
    folded_repaired = [_repair_sound(word) for word in repaired_words]
    matcher = difflib.SequenceMatcher(None, folded_heard, folded_repaired, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        lost = heard_words[i1:i2]
        if (tag in ('delete', 'replace') and (i2 - i1) - (j2 - j1) >= 2
                and 0 < i1 and i2 < len(heard_words)):
            if not all(word in _REPAIR_FILLERS for word in lost[(j2 - j1):]):
                return True
    return False


def repaired_transcript_ok(heard, repaired, history=()):
    """True when ``repaired`` only corrects what was misheard in ``heard``."""
    if not isinstance(repaired, str):
        return False
    repaired = repaired.strip()
    if (not repaired or '\n' in repaired or len(repaired) > max(40, 2 * len(heard) + 20)
            or re.search(r'[*#`«»]', repaired)):
        return False
    heard_words, repaired_words = _repair_words(heard), _repair_words(repaired)
    if not repaired_words or len(repaired_words) > len(heard_words) + 1:
        return False
    # Only the robot's name at the start or a filler may go; a dropped name or date changes the request.
    if _repair_drops_words(heard_words, repaired_words):
        return False
    # An earlier sentence of the user is not what was just said.
    plain_said = _repair_sound(' '.join(repaired_words))
    if plain_said != _repair_sound(' '.join(heard_words)) and any(
            getattr(message, 'role', None) == 'user'
            and _repair_sound(' '.join(_repair_words(message.text or ''))) == plain_said
            for message in history):
        return False
    # A short answer never becomes a new command: a command word only replaces a misheard one.
    if (sum(word in _REPAIR_COMMANDS for word in repaired_words)
            > sum(word in _REPAIR_COMMANDS for word in heard_words)
            and len(repaired_words) > len(heard_words)):
        return False
    allowed = _repair_numbers(heard)
    if any((number.lstrip('0') or '0') not in allowed for number in re.findall(r'\d+', repaired)):
        return False
    # The corrected words must still sound like what was heard: a guess ("Sao đi" -> "Đồng ý") is not a correction.
    plain_heard, plain_repaired = _repair_sound(heard), _repair_sound(repaired)
    matcher = difflib.SequenceMatcher(None, plain_heard, plain_repaired, autojunk=False)
    if sum(block.size for block in matcher.get_matching_blocks()) < _REPAIR_MIN_SOUND * len(plain_repaired):
        return False
    # A refusal never turns into consent.
    return not (_REPAIR_NEGATION.search(heard) and not _REPAIR_NEGATION.search(repaired))


def _repair_history(history):
    lines = []
    for message in history[-6:]:
        if message.role not in ('user', 'assistant') or not message.text.strip():
            continue
        who = 'Người dùng' if message.role == 'user' else 'Trợ lý'
        lines.append(f'{who}: {message.text.strip()[:240]}')
    lines = lines[-4:]
    return ('Hội thoại gần nhất:\n' + '\n'.join(lines) + '\n') if lines else ''


async def repair_transcript(adapter, request, context):
    """The sentence the user meant, or ``request.transcript`` unchanged."""
    heard = request.transcript
    if (os.getenv('AIVA_TRANSCRIPT_REPAIR', 'true').lower() == 'false' or not isinstance(heard, str)
            or not heard.strip() or len(heard) > _REPAIR_MAX_CHARS or _REPAIR_CLEAR.fullmatch(heard)):
        return heard
    asked = replace(request, system_prompt=_REPAIR_SYSTEM,
                    transcript=_REPAIR_INSTRUCTION.format(history=_repair_history(request.history),
                                                          heard=heard.strip()),
                    history=(), tools=(), tool_choice='auto', continuation=False, pending_context=None)
    started = time.monotonic()
    complete, repaired = await _side_text(adapter, asked, context, _REPAIR_TIMEOUT_SECONDS)
    repaired = repaired.split('\n')[0].strip().strip('"“”«»').strip()
    kept = bool(complete) and repaired_transcript_ok(heard, repaired, request.history)
    log_event(logger, logging.INFO, 'stt.repair', 'Transcript repaired' if kept and repaired != heard.strip()
              else 'Transcript kept', changed=kept and repaired != heard.strip(),
              latency_ms=(time.monotonic() - started) * 1000, stage='llm')
    return repaired if kept else heard


class _BoundedTurnIds:
    """Bounded duplicate-turn tracker so long-running sessions never leak memory."""
    def __init__(self, max_size: int = 4096):
        self._max_size = max_size
        self._order: deque[str] = deque()
        self._seen: set[str] = set()

    def __contains__(self, item: str) -> bool:
        return item in self._seen

    def __len__(self) -> int:
        return len(self._seen)

    def add(self, item: str) -> None:
        if item in self._seen:
            return
        if len(self._order) >= self._max_size:
            evicted = self._order.popleft()
            self._seen.discard(evicted)
        self._order.append(item)
        self._seen.add(item)


def _message_chars(item: Message) -> int:
    return len(item.text) + sum(len(c.arguments) for c in item.tool_calls)


def _split_history_turns(history: tuple[Message, ...]) -> list[tuple[Message, ...]]:
    """Group messages into atomic turns starting at each user message."""
    turns: list[tuple[Message, ...]] = []
    current: list[Message] = []
    for item in history:
        if item.role == "user" and current:
            turns.append(tuple(current))
            current = [item]
        else:
            current.append(item)
    if current:
        turns.append(tuple(current))
    return turns


def _trim_history_window(history: tuple[Message, ...], *, max_turns: int, max_chars: int) -> tuple[Message, ...]:
    """Keep the most recent complete turns fitting within turn and character budgets."""
    if not history or max_chars <= 0:
        return ()
    turns = _split_history_turns(history)
    if len(turns) > max_turns:
        turns = turns[-max_turns:]
    total = sum(_message_chars(m) for t in turns for m in t)
    while turns and total > max_chars:
        dropped = turns.pop(0)
        total -= sum(_message_chars(m) for m in dropped)
    return tuple(m for t in turns for m in t)


class Conversation:
    """One trusted User/Session/Device scope, never a global shared chat history.

    Retention budgets define the sliding history window (not a hard session
    termination cap). Single-turn inputs exceeding the budget still reject.
    """
    def __init__(self, key: ConversationKey, *, max_turns: int, max_history_chars: int):
        if not isinstance(key, ConversationKey) or not positive_int(max_turns) or not positive_int(max_history_chars):
            raise LLMError(LLMErrorCode.INVALID_INPUT)
        self._key = key
        self.max_turns, self.max_history_chars = max_turns, max_history_chars
        self._history: tuple[Message, ...] = ()
        self._attempted = _BoundedTurnIds()
        self._turn: HalfDuplexTurn | None = None
        self._pending: dict[str, tuple[LLMRequest, LLMResult | None]] = {}
        self._tool_history: dict[str, tuple[Message, ...]] = {}

    @property
    def key(self):
        return self._key

    @property
    def history(self):
        return self._history

    def restore_history(self, key, history):
        if key!=self.key or self._turn is not None or self._history:
            raise LLMError(LLMErrorCode.INVALID_INPUT)
        self._history=_trim_history_window(tuple(history),max_turns=self.max_turns,max_chars=self.max_history_chars)

    def claim(self, key: ConversationKey, turn: HalfDuplexTurn, transcript: TranscriptionResult,
              prompt: str, config: LLMSettings) -> LLMRequest:
        if key != self.key or not isinstance(transcript, TranscriptionResult) or not transcript.is_final:
            raise LLMError(LLMErrorCode.INVALID_INPUT)
        if not transcript.text.strip() or not isinstance(prompt, str):
            raise LLMError(LLMErrorCode.INVALID_INPUT)
        if turn.phase != TurnPhase.PROCESSING or self._turn is not None or turn.turn_id in self._attempted:
            raise LLMError(LLMErrorCode.SESSION_BUSY)
        reserved = len(transcript.text) + config.max_output_chars
        if reserved > self.max_history_chars:
            raise LLMError(LLMErrorCode.CONTEXT_LIMIT)
        # Apply sliding window so long sessions trim oldest turns instead of failing.
        self._history = _trim_history_window(
            self._history, max_turns=self.max_turns, max_chars=self.max_history_chars - reserved,
        )
        self._turn = turn
        self._attempted.add(turn.turn_id)
        request = LLMRequest(key, turn.turn_id, transcript.text, prompt, self.history, config)
        self._pending[turn.turn_id] = (request, None)
        return request

    def commit(self, request: LLMRequest, result: LLMResult) -> None:
        pending = self._pending.get(request.turn_id)
        if pending is None or pending[0] != request:
            raise LLMError(LLMErrorCode.SESSION_BUSY)
        self._pending[request.turn_id] = (request, result if result.complete else None)

    def stage_tools(self, request, messages):
        if self._pending.get(request.turn_id, (None,))[0] != request:
            raise LLMError(LLMErrorCode.SESSION_BUSY)
        reserved = sum(_message_chars(m) for m in messages) + len(request.transcript) + request.config.max_output_chars
        if reserved > self.max_history_chars:
            raise LLMError(LLMErrorCode.CONTEXT_LIMIT)
        self._history = _trim_history_window(
            self._history, max_turns=self.max_turns, max_chars=self.max_history_chars - reserved,
        )
        self._tool_history[request.turn_id] = messages

    def release(self, turn: HalfDuplexTurn, *, interrupted: bool = False) -> None:
        """Only release after explicit close; never reopen during SPEAKING."""
        if self._turn is not turn:
            return
        if turn.phase != TurnPhase.CLOSED:
            raise LLMError(LLMErrorCode.SESSION_BUSY)
        pending = self._pending.pop(turn.turn_id, None)
        tool_history = self._tool_history.pop(turn.turn_id, ())
        if pending is not None:
            request, result = pending
            if interrupted:
                self._history += (Message("user", request.transcript),
                                  Message("assistant", "[response interrupted]"))
            elif result is not None:
                self._history += (Message("user", request.transcript),) + tool_history + (Message("assistant", result.text),)
            self._history = _trim_history_window(
                self._history, max_turns=self.max_turns, max_chars=self.max_history_chars,
            )
        self._turn = None


class SentenceOutput:
    # Wait for whitespace after punctuation; decimals split across deltas remain pending.
    _boundary = re.compile(r'[.!?…]+[”’"\)\]]*(?=\s)')
    _ending = re.compile(r'[.!?…]+[”’"\)\]]*$')

    def __init__(self, limit: int, *, complete_sentences_only=False):
        self.limit = limit
        self.pending = ""
        self.parts: list[str] = []
        self.length = 0
        self.limited = False
        self.complete_sentences_only = complete_sentences_only
        self.unfinished_tail = False

    def push(self, text: str) -> list[TextChunk]:
        if not isinstance(text, str):
            raise LLMError(LLMErrorCode.INVALID_STREAM)
        self.pending += text
        chunks = []
        search_from = 0
        while (match := self._boundary.search(self.pending, search_from)) is not None:
            sentence = self.pending[:match.end()]
            if self.complete_sentences_only and re.search(
                    r'(?i)(?:\b(?:tp|ts|ths|gs|pgs|bs|vd)\.|^\s*\d+\.)$', sentence):
                search_from = match.end()
                continue
            if self.length + len(sentence) > self.limit:
                self.limited = True
                self.pending = ""
                return chunks
            self.pending = self.pending[match.end():]
            chunks.append(self._append(sentence, True))
            search_from = 0
        if self.length + len(self.pending) > self.limit:
            self.limited = True
            self.pending = ""
        return chunks

    def finish(self, complete: bool, *, allow_nonterminal: bool = False) -> list[TextChunk]:
        tail = self.pending
        self.pending = ""
        if not tail.strip():
            return []
        # On incomplete/capped generation no unfinished tail can reach TTS.
        if (not complete or (self.complete_sentences_only and not allow_nonterminal)) and self._ending.search(tail.rstrip()) is None:
            self.unfinished_tail = True
            return []
        return [self._append(tail, complete or allow_nonterminal or self._ending.search(tail.rstrip()) is not None)]

    def _append(self, text: str, safe: bool) -> TextChunk:
        chunk = TextChunk(len(self.parts), text, safe)
        self.parts.append(text)
        self.length += len(text)
        return chunk


class LLMRunner:
    def __init__(self, config: LLMSettings):
        self.config = config
        self._slots = asyncio.Semaphore(config.max_concurrent_requests)

    async def stream(self, adapter: LLMAdapter, conversation: Conversation, key: ConversationKey,
                     turn: HalfDuplexTurn, transcript: TranscriptionResult, system_prompt: str,
                     context: AudioContext, *, tools=(), tool_handler=None,
                     max_tool_rounds=2, tool_choice='auto', pending_context=None) -> AsyncIterator[TextChunk | LLMResult]:
        stream = None
        acquired = False
        output = None
        rounds = 0
        try:
            context.check()
            if context is not turn.audio.context:
                raise LLMError(LLMErrorCode.INVALID_INPUT)
            slot_started = time.monotonic()
            trace_event("llm.slot_wait", "START", started_at=slot_started,
                        request_id=turn.turn_id, context=key)
            if self._slots.locked():
                trace_event("llm.slot_wait", "ERROR", started_at=slot_started,
                            request_id=turn.turn_id, context=key, status="capacity_full")
                raise LLMError(LLMErrorCode.OVERLOADED)
            # acquire doesn't suspend when a slot is available; no waiting queue.
            await self._slots.acquire()
            acquired = True
            trace_event("llm.slot_wait", "END", started_at=slot_started,
                        request_id=turn.turn_id, context=key, status="acquired")
            request = conversation.claim(key, turn, transcript, system_prompt, self.config)
            if tools and (tool_handler is None or type(max_tool_rounds) is not int or not 1 <= max_tool_rounds <= 3):
                raise LLMError(LLMErrorCode.INVALID_INPUT)
            base_request = request
            reference_time = datetime.now(timezone.utc) if tools else None
            request = replace(request, tools=tuple(tools), reference_time=reference_time, tool_choice=tool_choice,
                              pending_context=pending_context)
            tool_history = ()
            executed = {}
            tool_ids = set()
            rounds = 0
            output = SentenceOutput(self.config.max_output_chars,
                                    complete_sentences_only=self.config.voice_chat_streaming)
            # Auto tool choice has no text-only commitment before stream end.
            # Keep bounded sentence chunks private until the entire native
            # response is validated; ordinary chat keeps incremental delivery.
            native_chunks = []
            stream = adapter.stream(request, context)
            done = None
            calls = []
            terminal_tool_reply = False
            while True:
                try:
                    event = await context.run(lambda: anext(stream))
                except StopAsyncIteration:
                    break
                if turn.phase not in (TurnPhase.PROCESSING, TurnPhase.SPEAKING):
                    raise LLMError(LLMErrorCode.CANCELLED)
                if done is not None:
                    raise LLMError(LLMErrorCode.INVALID_STREAM)
                if isinstance(event, ProviderDelta):
                    for chunk in output.push(event.text):
                        if tools:
                            native_chunks.append(chunk)
                        else:
                            yield chunk
                    if output.limited:
                        done = ProviderDone(False, "output_limit")
                        break
                elif isinstance(event, ProviderDone) and type(event.complete) is bool:
                    done = event
                    if request.tool_choice == 'required' and done.reason != 'tool_calls':
                        raise LLMError(LLMErrorCode.INVALID_STREAM)
                    if done.reason == 'tool_calls':
                        if (not done.complete or not calls or rounds >= max_tool_rounds
                                or output.parts or output.pending):
                            raise LLMError(LLMErrorCode.INVALID_STREAM)
                        await stream.aclose()
                        stream = None
                        rounds += 1
                        if len({c.id for c in calls}) != len(calls) or tool_ids.intersection(c.id for c in calls):
                            raise LLMError(LLMErrorCode.INVALID_STREAM)
                        allowed = {t['function']['name'] for t in tools}
                        if any(call.name not in allowed for call in calls):
                            raise LLMError(LLMErrorCode.INVALID_INPUT)
                        results = []
                        for call in calls:
                            fingerprint = (call.name, json.dumps(json.loads(call.arguments), sort_keys=True))
                            if fingerprint not in executed:
                                value = await context.run(lambda: tool_handler(request, (call,), context))
                                if (not isinstance(value, (tuple, list)) or len(value) != 1
                                        or not isinstance(value[0], dict)
                                        or not isinstance(value[0].get('reply'), str)
                                        or not isinstance(value[0].get('status'), str)
                                        or len(json.dumps(value[0], ensure_ascii=False)) > 12000
                                        or ('terminal' in value[0] and type(value[0]['terminal']) is not bool)):
                                    raise LLMError(LLMErrorCode.INVALID_STREAM)
                                executed[fingerprint] = value[0]
                            results.append(executed[fingerprint])
                            if executed[fingerprint].get('terminal') and len(calls) > 1:
                                if executed[fingerprint].get('status') == 'workflow_proposal':
                                    # A proposal owns the existing pending slot. Do
                                    # not prepare another write behind that consent.
                                    for skipped in calls[len(results):]:
                                        results.append({'status': 'not_executed', 'terminal': True,
                                            'reply': 'Hãy hoàn tất yêu cầu đang chờ trước khi xử lý phần tiếp theo.'})
                                else:
                                    for skipped in calls[len(results):]:
                                        results.append({'status': 'not_executed', 'terminal': True, 'reply': ''})
                                break
                        tool_ids.update(call.id for call in calls)
                        tool_history += (Message('assistant', '', tool_calls=tuple(calls)),) + tuple(
                            Message('tool', json.dumps(value, ensure_ascii=False), tool_call_id=call.id)
                            for call, value in zip(calls, results))
                        conversation.stage_tools(base_request, tool_history)
                        if any(value.get('terminal') for value in results):
                            # Only the workflow may voice a proposal/uncertain write result.
                            terminal_tool_reply = True
                            spoken = ' '.join(value['reply'] for value in results)
                            if len(results) == 1 and results[0].get('status') in (
                                    'workflow_proposal', 'workflow_pending_result', 'validation_error'):
                                # Same verified words, said naturally; the workflow text on any doubt.
                                spoken = await reword_verified_reply(
                                    adapter, base_request, spoken, context, base_request.transcript)
                            for chunk in output.push(spoken):
                                native_chunks.append(chunk)
                            done = ProviderDone(True, 'completed', done.usage)
                            break
                        request = replace(base_request, tools=tuple(tools), continuation=True,
                            reference_time=reference_time,
                            history=base_request.history + (Message('user', base_request.transcript),) + tool_history)
                        calls = []
                        done = None
                        stream = adapter.stream(request, context)
                elif isinstance(event, ProviderToolCall):
                    if not tools or len(calls) >= 4:
                        raise LLMError(LLMErrorCode.INVALID_STREAM)
                    calls.append(event.call)
                else:
                    raise LLMError(LLMErrorCode.INVALID_STREAM)
            if done is None:
                raise LLMError(LLMErrorCode.INVALID_STREAM)
            for chunk in output.finish(done.complete, allow_nonterminal=terminal_tool_reply):
                if tools:
                    native_chunks.append(chunk)
                else:
                    yield chunk
            if done.complete and self.config.voice_chat_streaming and output.unfinished_tail:
                done = ProviderDone(False, 'unfinished_tail', done.usage)
            if tools and not done.complete:
                # Truncated native content may still be an unfinished tool
                # decision. It has no publishable text or executable call.
                raise LLMError(LLMErrorCode.INVALID_STREAM)
            text = "".join(output.parts)
            if done.complete and not text.strip():
                raise LLMError(LLMErrorCode.EMPTY_RESPONSE)
            result = LLMResult(text, done.complete, done.reason, done.usage)
            # Close remote HTTP/client before committing history or final delivery.
            if stream is not None:
                await stream.aclose()
            stream = None
            context.check()
            conversation.commit(base_request, result)
            for chunk in native_chunks:
                yield chunk
            yield result
        except LLMError as error:
            log_event(logger, logging.WARNING, "llm.runner_error", "LLM runner failed",
                      error_code=error.code.value, stage="llm")
            if (error.code == LLMErrorCode.CONTEXT_LIMIT and rounds == 0
                    and output is not None and not output.parts):
                text = 'Tôi chưa xử lý được lượt này vì giới hạn ngữ cảnh. Bản nháp chưa được xác nhận vẫn được giữ; bạn có thể tiếp tục hoặc hủy yêu cầu.'
                yield TextChunk(0, text, True)
                yield LLMResult(text, True, 'completed', None)
                return
            raise
        except AudioError as error:
            raise LLMError(LLMErrorCode.CANCELLED if error.code == ErrorCode.CANCELLED else LLMErrorCode.TIMEOUT) from None
        except Exception as error:
            backend_code = getattr(getattr(error, "code", None), "value", None)
            backend_status = getattr(error, "status", None)
            if backend_code is not None:
                log_event(logger, logging.WARNING, "llm.backend_error",
                          "Backend operation failed after LLM stream",
                          error_code=backend_code, http_status=backend_status,
                          stage="backend")
            if (backend_code == 'backend_resource_limit' and rounds == 0
                    and (output is None or not output.parts)):
                text = 'Tôi chưa xử lý được lượt này vì giới hạn tài nguyên. Chưa xác minh có thay đổi dữ liệu; bản nháp vẫn được giữ. Bạn có thể tiếp tục sau.'
                yield TextChunk(0, text, True)
                yield LLMResult(text, True, 'completed', None)
                return
            log_event(logger, logging.WARNING, "llm.runner_error", "LLM runner unexpected failure",
                      error_code="PROVIDER_ERROR", error_type=type(error).__name__, stage="llm")
            raise LLMError(LLMErrorCode.PROVIDER_ERROR) from None
        finally:
            try:
                if stream is not None:
                    try:
                        await stream.aclose()
                    except Exception:
                        raise LLMError(LLMErrorCode.PROVIDER_ERROR) from None
            finally:
                if acquired:
                    self._slots.release()
                    trace_event("llm.slot_release", "END", request_id=turn.turn_id,
                                context=key, status="released")
