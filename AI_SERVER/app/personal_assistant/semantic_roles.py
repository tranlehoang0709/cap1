"""Internal evidence-grounded representation; contains no execution authority."""
import re
import unicodedata
from collections import Counter
from typing import Literal
from pydantic import Field
from app.core.logging import trace_event
from app.personal_assistant.schema import StrictModel, CalendarUpdateProposal, CalendarDeleteProposal


def grounded_native_value(value, source, *, independent=False, approximate_title=False,
                          candidate=None, annotation_validator=None):
    """Locate evidence without granting authority to a normalized model value."""
    from app.personal_assistant.understanding import quoted_span, UnderstandingError
    from app.personal_assistant.semantic_algorithms import levenshtein_distance
    def words(text):
        return ''.join(' ' if unicodedata.category(c).startswith(('P','Z')) else c.casefold()
                       for c in unicodedata.normalize('NFC', text)).split()
    try:
        quote = quoted_span(value, source)
        if quote.casefold() == value.casefold():
            return quote
    except UnderstandingError:
        pass
    requested, available = words(value), words(source)
    if independent and requested and not (Counter(requested) - Counter(available)):
        # Caller uses the original transcript for temporal parsing. Reordered
        # evidence is not converted into an authoritative new date/time string.
        return None
    if approximate_title and len(requested) >= 3:
        candidates = []
        for index in range(len(available)-len(requested)+1):
            window = available[index:index+len(requested)]
            edits = [levenshtein_distance(a,b) for a,b in zip(requested,window)]
            if sum(edits) == 1 and sum(a==b for a,b in zip(requested,window)) >= len(requested)-1:
                candidates.append(window)
        if len(candidates) == 1:
            # Return the actual words, not a guessed correction or a model title.
            return quoted_span(' '.join(candidates[0]), source)
    if candidate and annotation_validator:
        # Projection is allowed only when a unique quoted base and independently
        # verified annotation account for the entire generated value.
        base = grounded_native_value(candidate, source, approximate_title=approximate_title)
        normalized = unicodedata.normalize('NFC', value).casefold()
        selector = unicodedata.normalize('NFC', candidate).casefold()
        if normalized.count(selector) <= 1 and source.casefold().count(base.casefold()) == 1:
            annotation = normalized.replace(selector, '', 1)
            if annotation_validator(annotation, source):
                return base
            error = UnderstandingError('ungrounded_native_annotation')
            error.grounded_value = base
            raise error
    raise UnderstandingError('ungrounded_native_value')


_SEMANTIC_STOP_WORDS = frozenset({
    'la', 'gi', 'nao', 'dau', 'khong', 'cua', 'toi', 'minh', 'giup', 'cho',
    'voi', 've', 'nay', 'do', 'the', 'sao', 'mot', 'nhung', 'cac', 'hay',
    'vui', 'long', 'thong', 'tin', 'xin', 'hoi', 'co', 'duoc', 'a', 'nhe',
})


def grounded_semantic_span(value, source):
    """Ground a slightly paraphrased native argument against verbatim source tokens.

    Never invents words not present in source; returns the verbatim source span
    covering the matched content tokens.
    """
    from app.personal_assistant.understanding import quoted_span, UnderstandingError
    if not isinstance(value, str) or not value.strip() or not isinstance(source, str) or not source.strip():
        raise UnderstandingError('ungrounded_semantic_span')
    try:
        quote = quoted_span(value, source)
        if quote.casefold() == value.casefold():
            return quote
    except UnderstandingError:
        pass
    import re
    src_nfc = unicodedata.normalize('NFC', source)
    val_nfc = unicodedata.normalize('NFC', value)
    token_re = re.compile(r'[^\W_]+', re.UNICODE)
    src_tokens = [(m.start(), m.end(), m.group(0).casefold()) for m in token_re.finditer(src_nfc)]
    val_words = [m.group(0).casefold() for m in token_re.finditer(val_nfc)]
    content_words = [w for w in val_words if w not in _SEMANTIC_STOP_WORDS]
    if not content_words:
        raise UnderstandingError('ungrounded_semantic_span')
    src_set = {w for _, _, w in src_tokens}
    if not all(w in src_set for w in content_words):
        raise UnderstandingError('ungrounded_semantic_span')
    # Find the shortest contiguous window in src_tokens covering all unique content_words.
    needed = set(content_words)
    best = None
    for i in range(len(src_tokens)):
        seen = set()
        for j in range(i, len(src_tokens)):
            w = src_tokens[j][2]
            if w in needed:
                seen.add(w)
            if len(seen) == len(needed):
                end_j = j
                while end_j + 1 < len(src_tokens) and src_tokens[end_j + 1][2] in val_words:
                    end_j += 1
                span_len = end_j - i
                if best is None or span_len < best[0]:
                    best = (span_len, src_tokens[i][0], src_tokens[end_j][1])
                break
    if best is None or best[0] > max(12, len(content_words) * 4):
        raise UnderstandingError('ungrounded_semantic_span')
    return quoted_span(src_nfc[best[1]:best[2]], source)


def grounded_selector_span(value, source):
    """Extract the longest verbatim token run in source matching value (for search targets)."""
    from app.personal_assistant.understanding import quoted_span, UnderstandingError
    try:
        return grounded_semantic_span(value, source)
    except UnderstandingError:
        pass
    import re
    src_nfc = unicodedata.normalize('NFC', source)
    val_nfc = unicodedata.normalize('NFC', value)
    token_re = re.compile(r'[^\W_]+', re.UNICODE)
    src_tokens = [(m.start(), m.end(), m.group(0).casefold()) for m in token_re.finditer(src_nfc)]
    val_words = {m.group(0).casefold() for m in token_re.finditer(val_nfc)}
    best = None  # (content_count, total_len, start, end)
    i = 0
    while i < len(src_tokens):
        if src_tokens[i][2] not in val_words:
            i += 1
            continue
        j = i
        while j + 1 < len(src_tokens) and src_tokens[j + 1][2] in val_words:
            j += 1
        content_count = sum(1 for k in range(i, j + 1) if src_tokens[k][2] not in _SEMANTIC_STOP_WORDS)
        if content_count > 0:
            cand = (content_count, j - i + 1, src_tokens[i][0], src_tokens[j][1])
            if best is None or (cand[0], cand[1], cand[2]) >= (best[0], best[1], best[2]):
                best = cand
        i = j + 1
    if best is None:
        raise UnderstandingError('ungrounded_semantic_span')
    return quoted_span(src_nfc[best[2]:best[3]], source)

class SemanticRole(StrictModel):
    role: Literal['INTENT', 'ACTION', 'TARGET_ENTITY', 'SOURCE_DATE', 'SOURCE_TIME',
                  'REPLACEMENT_DATE', 'REPLACEMENT_TIME', 'REPLACEMENT_TITLE',
                  'REPLACEMENT_LOCATION', 'REPLACEMENT_DESCRIPTION', 'UPDATE_SCOPE',
                  'REPLACEMENT_CONTENT', 'SUBJECT', 'OBJECT', 'SPEAKER',
                  'THIRD_PARTY', 'MODIFIER', 'REFERENCE', 'AMBIGUITY',
                  'MODALITY', 'BUSINESS_ACTION', 'OBJECT_TYPE',
                  'TEMPORAL_REFERENCE', 'TEMPORAL_CONNECTOR', 'BENEFICIARY',
                  'CONTEXT_REFERENCE', 'NEGATION']
    text: str = Field(min_length=1, max_length=255)
    source: Literal['current', 'context']
    slot: Literal['none', 'start', 'end', 'shift', 'duration']

class SemanticRepresentation(StrictModel):
    intent: Literal['calendar.create', 'calendar.query', 'calendar.update', 'calendar.delete',
                    'cancel', 'non_update', 'unknown']
    roles: list[SemanticRole] = Field(max_length=24)

def normalize_utterance(text):
    return unicodedata.normalize('NFC', text)


def has_explicit_question_or_conditional_form(utterance):
    """Structural safety veto for clear questions and conditional clauses."""
    normalized = normalize_utterance(str(utterance)).strip()
    if re.search(r'[?\uff1f]\s*$', normalized):
        return True
    folded = unicodedata.normalize('NFD', normalized.casefold())
    folded = ''.join(char for char in folded if unicodedata.category(char) != 'Mn')
    return re.search(r'\bneu\b[^\n]{1,180}\bthi\b', folded) is not None


def evidence_is_quoted(utterance, evidence_text=None):
    """Return true when grounded evidence occurs inside explicit quotation marks."""
    source = normalize_utterance(str(utterance))
    evidence = normalize_utterance(str(evidence_text))
    evidence_spans = []
    cursor = 0
    while evidence:
        left = source.find(evidence, cursor)
        if left < 0:
            break
        evidence_spans.append((left, left + len(evidence)))
        cursor = left + 1
    quote_pairs = (("\"", "\""), ("'", "'"), ('\u201c', '\u201d'),
                   ('\u00ab', '\u00bb'), ('\u2018', '\u2019'))
    for opening, closing in quote_pairs:
        start = 0
        while True:
            left = source.find(opening, start)
            if left < 0:
                break
            right = source.find(closing, left + len(opening))
            if right < 0:
                break
            quote_start, quote_end = left + len(opening), right
            if evidence_text is None and quote_end > quote_start:
                return True
            if any(span_start < quote_end and span_end > quote_start
                   for span_start, span_end in evidence_spans):
                return True
            start = right + len(closing)
    return False

def extract_semantic_roles(raw):
    return SemanticRepresentation.model_validate_json(raw)

def validate_role_evidence(representation, utterance, contexts=()):
    for item in representation.roles:
        sources = (utterance,) if item.source == 'current' else contexts
        if not any(item.text in source for source in sources):
            raise ValueError('Ungrounded semantic role')


_CALENDAR_GREETING = r'(?:hello|xin chào|alo)[\s,.!?:-]+'
_CALENDAR_SUBJECT = r'(?:tôi|mình|bạn|tao|toi|minh|ban)'
# Spoken lead-ins that are never part of an event name.
_CALENDAR_FILLER = r'à|ừ|ờ|này|mà|thôi|vậy|ê|ơ|ừm|ok|bạn\s+ơi|(?:mệt|chán|buồn)\s+quá'
_CALENDAR_NEGATION = r'(?:không|đừng|chưa|khong|dung|chua)(?:\s+(?:muốn|cần|nên|muon|can|nen))?'
_CALENDAR_OBJECT = r'(?:lịch|sự kiện|lich|su kien)'
_CALENDAR_ACTIONS = {
    'create': r'(?:tạo|đặt|thêm|lên|sắp xếp|tao|dat|them|len|sap xep)',
    'update': r'(?:cập nhật(?: lại)?|sửa|đổi(?: giờ| ngày| tên)?|chuyển|dời|cap nhat(?: lai)?|sua|doi(?: gio| ngay| ten)?|chuyen|doi)',
    'delete': r'(?:xóa|xoá|hủy|huỷ|bỏ|xoa|huy|bo)',
    'query': r'(?:có|xem|kiểm tra|liệt kê|tìm|co|kiem tra|liet ke|tim)',
}
_CALENDAR_BENEFICIARY = r'(?:cho|giúp|giup|giùm|gium|hộ)\s+(?:tôi|mình|tao|toi|minh)'
_CALENDAR_NAMING = re.compile(r'\b(?:có tên(?: là)?|đặt tên là|tên lịch là|co ten(?: la)?|dat ten la|ten lich la)(?=\W|$)\s*', re.I)
_CALENDAR_SHORT_NAMING = re.compile(r'\b(?:tên là|ten la)(?=\W|$)\s*', re.I)
_DELETE_ALL = r'(?:tất cả|toàn bộ|tat ca|toan bo)'
_DELETE_MULTIPLE = r'(?:hai|ba|nhiều|nhieu|[2-9]\d*)'
_CLOCK_BOUNDARY = r'(?=\d{1,2}[ \t,]*(?::|giờ|gio|h)(?=\W|\d|$))'
_NAME_TIME_BOUNDARY = re.compile(
    rf'\s+(?:(?:vào|vao)\s+(?=(?:ngày|ngay|hôm|hom|mai)\b)|'
    rf'(?:(?:vào|vao)\s+(?:lúc|luc)|từ|tu|lúc|luc)\s+{_CLOCK_BOUNDARY}'
    rf'(?=[^,.!?;]{{1,50}}\b(?:đến|den|tới|toi)\s+\d)|'
    rf'(?:lúc|luc)\s+{_CLOCK_BOUNDARY}(?=[^,.!?;]{{1,50}}\b(?:trong|kéo dài|keo dai)\s+\d))', re.I)
_NAME_TRAILING_DATE = re.compile(r'\s+(?:cho\s+)?(?:ngày mai|ngay mai|hôm nay|hom nay|ngày kia|ngay kia|'
                                 r'(?:ngày|ngay)\s+\d{1,2}(?:/|\s+(?:tháng|thang)\s+)\d{1,2})$', re.I)


def calendar_named_title(utterance, *, separate_temporal_tail=False):
    """A naming clause explicitly assigns the name, including meaningful date words."""
    actions = '|'.join(_CALENDAR_ACTIONS.values())
    opening = re.search(rf'\b(?:{actions})\s+{_CALENDAR_OBJECT}(?=\W|$)\s*', utterance, re.I)
    start = opening.end() if opening else 0
    marker = _CALENDAR_NAMING.match(utterance, start)
    if not marker and opening:
        marker = _CALENDAR_SHORT_NAMING.match(utterance, start)
    marker_span = marker.span() if marker else (start, start)
    if marker:
        start = marker.end()
    quoted = re.match(r'(?:"([^"]+)"|“([^”]+)”|«([^»]+)»)', utterance[start:])
    if quoted:
        a, b = quoted.span(next(i for i in range(1, 4) if quoted[i] is not None))
        return marker_span, (start + a, start + b), (start, start + quoted.end())
    if not marker:
        return None
    if separate_temporal_tail:
        tail = _NAME_TIME_BOUNDARY.search(utterance, start + 1)
        if tail:
            preceding_date = _NAME_TRAILING_DATE.search(utterance[start:tail.start()])
            boundary = start + preceding_date.start() if preceding_date else tail.start()
            end = len(utterance[:boundary].rstrip(' \t\r\n,.!?;'))
            if start < end:
                return marker_span, (start, end), (start, boundary)
    end = len(utterance.rstrip(' \t\r\n,.!?;'))
    return marker_span, (start, max(start, end)), (start, len(utterance))


def calendar_evidence_projection(utterance, spans):
    """Preserve source offsets while isolating grammatical regions."""
    chars = list(utterance)
    for start, end in spans:
        chars[start:end] = ' ' * (end - start)
    return ''.join(chars)


_CALENDAR_WHEN = (r'(?:(?:l[u\u00fa]c|v[a\u00e0]o)\s+)?'
                  r'(?:(?:khi|l[u\u00fa]c|v[a\u00e0]o|bu[o\u1ed5]i)\s+n[a\u00e0]o|'
                  r'(?:m[a\u1ea5]y|bao)\s+gi[o\u1edd])')
_CALENDAR_QUERY_TAIL = re.compile(
    rf'(?<!\S)(?:(?P<duration>(?:k[e\u00e9]o\s+d[a\u00e0]i\s+)?bao\s+l[a\u00e2]u|'
    rf'th[o\u1edd]i\s+l[u\u01b0][o\u1ee3]ng\s+bao\s+nhi[e\u00ea]u)'
    rf'|(?P<start>b[a\u1eaf]t\s+[d\u0111][a\u1ea7]u)\s+{_CALENDAR_WHEN}'
    rf'|(?P<end>k[e\u1ebf]t\s+th[u\u00fa]c)\s+{_CALENDAR_WHEN}'
    rf'|(?P<slot>{_CALENDAR_WHEN}))(?:\s+[a\u1ea1])?\s*[?!.,]*$', re.I)


_CALENDAR_QUERY_HEAD = re.compile(
    rf'^\s*(?:{_CALENDAR_GREETING})?(?P<slot>{_CALENDAR_WHEN})(?:\s*[,;:]\s*|\s+)', re.I)


def calendar_query_tail(text):
    return _CALENDAR_QUERY_TAIL.search(text) or _CALENDAR_QUERY_HEAD.match(text)


def calendar_activity_question(utterance):
    """Identify a timing question about a first-person activity."""
    return bool(calendar_query_tail(utterance)
                and re.search(rf'\b{_CALENDAR_SUBJECT}\s+(?:(?:sẽ|se)\s+)?'
                              r'(?:học|hoc|họp|hop|tập|tap|làm|lam|đi|di)\s+\w', utterance, re.I)
                and not re.search(r'\b(?:thường|thuong|thói quen|thoi quen|sở thích|so thich|'
                                  r'muốn|muon|cần|can|nên|nen|có thể|co the)\b', utterance, re.I))


def extract_calendar_roles(utterance, operation, temporal_spans=(), named=None):
    """Cover one contiguous target using positional grammatical evidence."""
    roles = []
    occupied = []

    def add(role, span):
        start, end = span
        if start < end:
            text = utterance[start:end]
            occupied.append(span)
            if len(text) <= 255:
                roles.append(SemanticRole(role=role, text=text, source='current', slot='none'))

    for span in temporal_spans:
        start, end = span
        if operation in ('query', 'update', 'delete'):
            connector = re.search(r'\s+(?:của|cua|vào|vao)\s*$', utterance[:start], re.I)
            if connector:
                add('TEMPORAL_CONNECTOR', connector.span())
        connector = re.match(
            r'(?:(?:vào|vao)\s+(?:lúc|luc)|vào|lúc|từ|đến|tới|trong|cho|vao|luc|tu|den|toi)\s+',
            utterance[start:end], re.I)
        if connector:
            add('TEMPORAL_CONNECTOR', (start, start + connector.end()))
            start += connector.end()
        add('TEMPORAL_REFERENCE', (start, end))
    if named:
        marker, title, enclosed = named
        add('MODIFIER', marker)
        occupied.append(enclosed)
    else:
        title = None

    if operation == 'create' and not named:
        for start, _ in temporal_spans:
            beneficiary = re.search(
                rf'\s+({_CALENDAR_BENEFICIARY})(?:[\s,.;:!?]+(?:và|va)\b)?[\s,.;:!?]*$',
                utterance[:start], re.I)
            if beneficiary:
                add('BENEFICIARY', beneficiary.span(1))
                add('TEMPORAL_CONNECTOR', (beneficiary.end(1), start))

    projection = calendar_evidence_projection(utterance, occupied)
    if operation == 'query':
        time_question = calendar_query_tail(projection)
        if time_question:
            add('MODIFIER', time_question.span())
            projection = calendar_evidence_projection(utterance, occupied)
    if operation == 'query' and not named and calendar_activity_question(utterance):
        subject = re.match(rf'^[\s,.;:!?-]*(?:{_CALENDAR_GREETING})?[\s,.;:!?-]*'
                           rf'(?:(?:thì|thi)\s+)?{_CALENDAR_SUBJECT}\s+(?:(?:sẽ|se)\s+)?',
                           projection, re.I)
        if subject:
            add('SUBJECT', subject.span())
            projection = calendar_evidence_projection(utterance, occupied)
    if operation in _CALENDAR_ACTIONS:
        scope = (rf'(?:(?P<scope>{_DELETE_ALL}|{_DELETE_MULTIPLE})\s+)?'
                 if operation == 'delete' else '')
        object_pattern = (_CALENDAR_OBJECT if operation in ('query', 'create')
                          else rf'(?:{_CALENDAR_OBJECT}|buổi|buoi)')
        grammar = re.compile(
            rf'^[\s,;:!-]*(?:{_CALENDAR_GREETING})?'
            rf'(?P<filler>(?:(?:{_CALENDAR_FILLER})(?=\W)[\s,.!]*)+)?'
            rf'(?:(?P<leading_beneficiary>{_CALENDAR_BENEFICIARY})\s+)?'
            rf'(?:(?P<subject>{_CALENDAR_SUBJECT})\s+)?'
            rf'(?:(?P<negation>{_CALENDAR_NEGATION})(?=\W|$)\s*)?'
            r'(?:(?P<modality>muốn|cần|sẽ|hãy|muon|can|se|hay)\s+)?'
            rf'(?:(?P<predicate_negation>{_CALENDAR_NEGATION})(?=\W|$)\s*)?'
            rf'(?:(?P<action>{_CALENDAR_ACTIONS[operation]})\s+(?:vào\s+)?'
            rf'(?:(?P<inner_beneficiary>{_CALENDAR_BENEFICIARY})\s+)?(?:(?:một\s+)?cái\s+)?'
            rf'{scope}(?P<object>{object_pattern})(?=\W|$)'
            rf'(?:\s+(?P<post_beneficiary>{_CALENDAR_BENEFICIARY})(?=\W|$))?)?',
            re.I)
        header = grammar.match(projection)
        for field, role in (
            ('filler', 'MODIFIER'), ('leading_beneficiary', 'BENEFICIARY'), ('inner_beneficiary', 'BENEFICIARY'),
            ('subject', 'SUBJECT'), ('post_beneficiary', 'BENEFICIARY'),
            ('negation', 'NEGATION'), ('modality', 'MODALITY'), ('predicate_negation', 'NEGATION'),
            ('action', 'BUSINESS_ACTION'), ('object', 'OBJECT_TYPE'),
        ):
            if header[field]:
                add(role, header.span(field))
        occupied.append(header.span())
        projection = calendar_evidence_projection(utterance, occupied)
        if operation == 'delete':
            if header['scope']:
                add('MODIFIER', header.span('scope'))
            if not header['action']:
                # A preference clause is evidence of the activity, while only an
                # affirmative, separate removal clause grants an action span.
                postposed = re.fullmatch(
                    rf'\s*(?:(?:{_CALENDAR_SUBJECT}\s+)?(?:không muốn|khong muon)\s+'
                    rf'(?P<activity>.+?)\s+(?:nữa|nua)|(?P<object>{_CALENDAR_OBJECT})\s+(?P<target>.+?))\s*[,;]\s*'
                    rf'(?:hãy|hay)\s+(?P<action>{_CALENDAR_ACTIONS["delete"]})\s+(?:đi|di)\W*',
                    calendar_evidence_projection(utterance, temporal_spans), re.I)
                if postposed and not named:
                    title = postposed.span('target' if postposed['object'] else 'activity')
                    add('BUSINESS_ACTION', postposed.span('action'))
                    if postposed['object']:
                        add('OBJECT_TYPE', postposed.span('object'))
                    else:
                        add('OBJECT', (0, postposed.start('action')))
                    roles = [r for r in roles if r.role != 'NEGATION']
                else:
                    add('AMBIGUITY', (0, min(len(utterance), 255)))
            suffix = re.search(r'\s+(?:(?:của|cua)\s+(?:tôi|mình|toi|minh)\s*(?:(?:đi|di)\b)?|(?:đi|di)\b)\s*[,.!?;]*$', projection, re.I)
            if suffix:
                add('BENEFICIARY', suffix.span())
        # "... nhé" closes the request and is never part of the name.
        if operation != 'query':
            closing = re.search(r'(?:\s+(?:nhé|nha|nhá|nghen))+\s*[,.!?;]*$', projection, re.I)
            if closing:
                add('MODIFIER', closing.span())
                projection = calendar_evidence_projection(utterance, occupied + [closing.span()])
        # A postposed beneficiary is grammatical only at a clause boundary.
        suffix = re.search(rf'\s+(?P<beneficiary>{_CALENDAR_BENEFICIARY})\s*[,.!?;]*$', projection, re.I)
        if suffix:
            add('BENEFICIARY', suffix.span('beneficiary'))
        if operation == 'query':
            if not header['object']:
                noun = re.match(
                    rf'\s*(?:(?:{_CALENDAR_SUBJECT})\s+)?(?:(?:c[o\u00f3])\s+)?'
                    rf'(?:(?:nh[u\u1eef]ng|c[a\u00e1]c|m[a\u1ea5]y)\s+)?'
                    rf'(?P<object>{_CALENDAR_OBJECT}|l[i\u1ecb]ch\s+tr[i\u00ec]nh|c[o\u00f4]ng\s+vi[e\u1ec7]c|vi[e\u1ec7]c)(?=\W|$)',
                    projection, re.I)
                if noun:
                    add('OBJECT_TYPE', noun.span('object'))
                    add('MODIFIER', (noun.start(), noun.start('object')))
            question = re.search(
                r'\s+(?:(?:có|co)\s+)?(?:(?:bận|ban|rảnh|ranh)(?:\s+(?:rỗi|roi))?(?:\s+(?:gì|gi))?(?:\s+(?:không|khong))?|'
                r'gì(?:\s+không)?|nào(?:\s+không)?|không|gi(?:\s+khong)?|nao(?:\s+khong)?|khong)\s*[?!.,]*$',
                projection, re.I)
            if not time_question and question:
                add('MODIFIER', question.span())
        elif operation == 'update' and not header['action']:
            add('AMBIGUITY', (0, len(utterance)))

    if title is None:
        projection = calendar_evidence_projection(utterance, occupied)
        # A section must originate from one continuous piece of adjudicated evidence.
        # Remaining text on both sides of structural material cannot be joined into a name.
        merged = []
        for start, end in sorted(occupied):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        candidates = []
        for start, end in zip([0] + [span[1] for span in merged],
                              [span[0] for span in merged] + [len(utterance)]):
            section = projection[start:end]
            stripped = section.strip(' \t\r\n,.!?;:-')
            if stripped:
                offset = section.index(stripped)
                candidates.append((start + offset, start + offset + len(stripped)))
        if len(candidates) == 1:
            title = candidates[0]
        elif candidates:
            for span in candidates:
                add('AMBIGUITY', span)
    if title:
        candidate = utterance[slice(*title)]
        if operation == 'delete' and not named:
            if re.fullmatch(rf'(?:{_DELETE_ALL}|{_DELETE_MULTIPLE})', candidate, re.I):
                add('MODIFIER', title)
                add('AMBIGUITY', title)
            list_join = re.search(r'\s+(?:và|hoặc|va|hoac|cùng với|cung voi)\s+', candidate, re.I)
            if list_join:
                add('MODIFIER', (title[0] + list_join.start(), title[0] + list_join.end()))
                add('AMBIGUITY', title)
        if not named and re.fullmatch(r'(?:đó|này|ấy|vừa nói|như cũ|do|nay|ay|vua noi|nhu cu)', candidate, re.I):
            add('CONTEXT_REFERENCE', title)
        elif not named and operation in _CALENDAR_ACTIONS and re.search(
                r'(?:^|\s)(?:vào|lúc|từ|đến|tới|vao|luc|tu|den|toi)$', candidate, re.I):
            add('AMBIGUITY', title)
        else:
            add('TARGET_ENTITY', title)
    return SemanticRepresentation(intent=f'calendar.{operation}' if operation in _CALENDAR_ACTIONS else 'unknown',
                                  roles=roles[:24])


def grounded_calendar_title(representation, utterance):
    """Accept only a unique evidenced title and block unresolved role conflicts."""
    validate_role_evidence(representation, utterance)
    if any(r.role in ('NEGATION', 'CONTEXT_REFERENCE', 'AMBIGUITY') for r in representation.roles):
        return None
    selector, _, issues = map_semantic_fields(representation)
    return None if issues else selector.get('title')

def clarification_proposal(utterance):
    """Fail closed using genuine input evidence rather than fabricated model spans."""
    evidence = utterance.strip()[:255]
    if not evidence:
        raise ValueError('Empty utterance')
    return CalendarUpdateProposal.model_validate(dict(
        intent='unknown', entities={}, target_selector={}, changes={},
        ambiguities=[{'field': 'intent', 'evidence': evidence}], evidence=[evidence]))

def resolve_temporal_roles(representation):
    """Role labels determine destination; lexical time words never change titles."""
    return [r for r in representation.roles if r.role in
            ('SOURCE_DATE', 'SOURCE_TIME', 'REPLACEMENT_DATE', 'REPLACEMENT_TIME')]

def map_semantic_fields(representation):
    selector, changes, issues = {}, {}, []
    destinations = {'TARGET_ENTITY': (selector, 'title'), 'SOURCE_DATE': (selector, 'date_text'),
                    'SOURCE_TIME': (selector, 'time_text'),
                    'REPLACEMENT_DATE': (changes, 'date_text'),
                    'REPLACEMENT_TITLE': (changes, 'title'),
                    'REPLACEMENT_LOCATION': (changes, 'location'),
                    'REPLACEMENT_DESCRIPTION': (changes, 'description'),
                    'UPDATE_SCOPE': (changes, 'scope_text')}
    for item in representation.roles:
        destination = destinations.get(item.role)
        if item.role == 'REPLACEMENT_TIME':
            destination = (changes, {'start': 'start_text', 'end': 'end_text',
                                     'shift': 'shift_text', 'duration': 'duration_text'}.get(item.slot, ''))
        if destination:
            target, field = destination
            if not field or (field in target and target[field] != item.text):
                issues.append(item.text)
            else:
                target[field] = item.text
        if item.role in ('AMBIGUITY', 'REPLACEMENT_CONTENT', 'REFERENCE'):
            issues.append(item.text)
    return selector, changes, issues

def validate_semantic_consistency(representation, selector, changes, issues):
    # Identity roles describe language; they never grant authority or identify owners.
    if any(r.role in ('THIRD_PARTY', 'REFERENCE', 'NEGATION') for r in representation.roles):
        issues.extend(r.text for r in representation.roles
                      if r.role in ('THIRD_PARTY', 'REFERENCE', 'NEGATION'))
    if representation.intent not in ('calendar.update', 'calendar.delete'):
        changes.clear()
    if representation.intent == 'calendar.delete' and changes:
        issues.extend(changes.values())
        changes.clear()
    if changes.get('shift_text') and (changes.get('start_text') or changes.get('end_text')):
        issues.extend(changes.values())
    if changes.get('duration_text') and changes.get('end_text'):
        issues.extend(changes.values())
    if issues:
        changes.clear()  # clarification proposals cannot carry an executable patch

def build_business_proposal(representation, utterance, contexts=()):
    try:
        validate_role_evidence(representation, utterance, contexts)
    except ValueError:
        return clarification_proposal(utterance)
    if representation.intent == 'calendar.update' and not any(
            r.role in ('ACTION', 'INTENT') and r.source == 'current'
            for r in representation.roles):
        return clarification_proposal(utterance)
    if representation.intent == 'calendar.delete' and not any(
            r.role == 'ACTION' and r.source == 'current' for r in representation.roles):
        return clarification_proposal(utterance)
    # Validate temporal slot metadata before mapping it to public fields.
    for role in resolve_temporal_roles(representation):
        if role.role == 'REPLACEMENT_TIME' and role.slot == 'none':
            return clarification_proposal(utterance)
    selector, changes, issues = map_semantic_fields(representation)
    if representation.intent == 'calendar.update':
        for old in selector.values():
            for new in changes.values():
                if (old in new or new in old) and utterance.count(old) == 1 and utterance.count(new) == 1:
                    issues.append(new)
    validate_semantic_consistency(representation, selector, changes, issues)
    return CalendarUpdateProposal.model_validate(dict(
        intent=representation.intent,
        entities={'reference_text': next((r.text for r in representation.roles
                                         if r.role == 'CONTEXT_REFERENCE'), None)},
        target_selector=selector, changes=changes,
        ambiguities=[{'field': 'changes', 'evidence': value} for value in dict.fromkeys(issues)][:4],
        evidence=list(dict.fromkeys(r.text for r in representation.roles))[:8]))

def build_delete_proposal(representation, utterance, contexts=(), *, request_id=None):
    """Map ISR DELETE into an analysis-only selector, never execution fields."""
    clarification = utterance.strip()[:255]
    try:
        validate_role_evidence(representation, utterance, contexts)
    except ValueError:
        trace_event('gemma.calendar_delete.analysis', 'END', request_id=request_id,
                    reason_code='delete_ungrounded_roles')
        return CalendarDeleteProposal.model_validate(dict(
            intent='unknown', target_selector={}, evidence=[clarification],
            ambiguities=[{'field': 'target_selector', 'evidence': clarification}]))
    if representation.intent != 'calendar.delete' or not any(
            r.role == 'ACTION' and r.source == 'current' for r in representation.roles):
        reason_code = ('delete_action_not_established' if representation.intent == 'calendar.delete'
                       else 'delete_unsupported_intent')
        trace_event('gemma.calendar_delete.analysis', 'END', request_id=request_id, reason_code=reason_code)
        return CalendarDeleteProposal.model_validate(dict(
            intent='unknown', target_selector={}, evidence=[clarification],
            ambiguities=[{'field': 'intent', 'evidence': clarification}]))
    selector, _, issues = map_semantic_fields(representation)
    temporal = next((r.text for r in representation.roles
                     if r.role in ('SOURCE_DATE', 'SOURCE_TIME')), None)
    ambiguity_evidence = list(dict.fromkeys(issues + [r.text for r in representation.roles
        if r.role in ('AMBIGUITY', 'REFERENCE', 'THIRD_PARTY', 'MODIFIER')]))[:4]
    if not selector and not ambiguity_evidence:
        trace_event('gemma.calendar_delete.analysis', 'END', request_id=request_id,
                    reason_code='delete_target_missing')
        ambiguity_evidence.append(clarification)
    return CalendarDeleteProposal.model_validate(dict(
        intent='calendar.delete', target_selector=selector,
        scope='single' if selector.get('title') and not ambiguity_evidence else 'unspecified',
        action_evidence=next(r.text for r in representation.roles
                             if r.role == 'ACTION' and r.source == 'current'),
        temporal_reference=temporal,
        evidence=list(dict.fromkeys(r.text for r in representation.roles))[:8],
        ambiguities=[{'field': 'target_selector', 'evidence': value}
                     for value in ambiguity_evidence]))
