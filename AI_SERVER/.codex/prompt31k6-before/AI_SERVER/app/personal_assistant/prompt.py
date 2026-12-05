"""Business vocabulary from Groups I-IV; instructions are owned by the server."""
import json
from pathlib import Path
import re

_PROMPT_DIR = Path(__file__).with_name('prompts')


def foundation_chat_prompt():
    """Default Local chat instructions; callers can supply a custom profile."""
    return (_PROMPT_DIR / 'chat.md').read_text(encoding='utf-8')


_CALENDAR_CARD = 'calendar_reminders.md'
_DOMAIN_CARDS = (
    (_CALENDAR_CARD, ('PA-01', 'PA-02', 'PA-08', 'PA-14')),
    ('tasks_plans_progress.md', ('PA-06', 'PA-10', 'PA-11', 'PA-12', 'PA-15', 'PA-22')),
    ('memory_personalization.md', ('PA-04', 'PA-05')),
    ('automation.md', ('PA-09', 'PA-23')),
    ('reports.md', ('PA-18',)),
)

_NEARBY_FEATURES = (
    (('PA-02', 'PA-22'), 'PA-02 nhắc việc hoặc nhắc lịch; PA-22 truy vấn hoặc cảnh báo theo hạn công việc.'),
    (('PA-01', 'PA-06', 'PA-10'), 'PA-01 thao tác lịch; PA-06 lập kế hoạch nhiều buổi; PA-10 quản lý công việc và deadline.'),
    (('PA-04', 'PA-05'), 'PA-04 đọc hoặc quản lý dữ liệu đã ghi nhớ; PA-05 dùng dữ liệu để cá nhân hóa phản hồi.'),
    (('PA-08', 'PA-18'), 'PA-08 xem nhanh các mục lịch; PA-18 tổng hợp số liệu theo kỳ.'),
    (('PA-12', 'PA-15'), 'PA-12 hỏi tiến độ hoặc tỷ lệ hoàn thành; PA-15 hỏi các việc chưa xong hoặc buổi bỏ lỡ.'),
)


def advisory_features(features, *, all_relevant=False):
    """Keep original hints first and load only their closest alternatives."""
    ordered = tuple(dict.fromkeys(features))
    selected = set(ordered)
    related = (code for group, _ in _NEARBY_FEATURES if selected.intersection(group)
               for code in group)
    expanded = tuple(dict.fromkeys((*ordered, *related)))
    return expanded if all_relevant else expanded[:5]


def _domain_rules(filename, sections, *, compact=False):
    """Load only the requested runtime sections, in stable order."""
    card = (_PROMPT_DIR / 'domains' / filename).read_text(encoding='utf-8')
    rules = {}
    for heading, name, instructions in re.findall(
            r'^## (Runtime|Compact) ([^\n]+)\n(.*?)(?=^## |\Z)', card, re.M | re.S):
        rules[heading, name] = instructions.strip()
    selected = [f'{section}: {rules["Compact", section]}'
                if compact and ('Compact', section) in rules else rules.get(('Runtime', section))
                for section in sections]
    if not all(selected):
        raise ValueError(f'{filename} is missing its requested runtime instructions')
    return '\n\n'.join(selected)


def update_analysis_prompt():
    return _domain_rules(_CALENDAR_CARD, ('UPDATE',))


def delete_analysis_prompt():
    return _domain_rules(_CALENDAR_CARD, ('DELETE',))


def domain_guidance(features, *, compact=False):
    selected = set(features)
    sections = []
    for filename, codes in _DOMAIN_CARDS:
        requested = tuple(code for code in codes if code in selected)
        if requested:
            sections.append(_domain_rules(filename, requested, compact=compact))
    return '\n\n'.join(sections)


CATALOG = {
    'PA-01': 'Lịch: query/create/update/delete', 'PA-02': 'Nhắc: query/create/update/delete',
    'PA-04': 'Trí nhớ cá nhân, thông tin cá nhân, sở thích, thói quen',
    'PA-05': 'Cá nhân hóa cách xưng hô, phong cách trả lời và đề xuất; chỉ đọc trí nhớ PA-04 hợp lệ',
    'PA-06': 'Kế hoạch: query/create/update/cancel', 'PA-08': 'Đọc lịch theo tên và thời gian',
    'PA-09': 'Hiểu ý định hội thoại (năng lực AI, không phải Backend API)',
    'PA-10': 'Công việc: query/create/update/cancel/set_status', 'PA-11': 'Xác định mức ưu tiên',
    'PA-12': 'Theo dõi tiến độ', 'PA-14': 'Phát hiện xung đột lịch',
    'PA-15': 'Xử lý công việc chưa hoàn thành', 'PA-18': 'Báo cáo ngày, tuần, tháng',
    'PA-22': 'Theo dõi và cảnh báo thời hạn',
    'PA-23': 'Điều phối nhiều bước (năng lực AI, không phải Backend API)',
}

RULES = """
Phân loại theo ngữ nghĩa, tách từng ý định, giữ nguyên các dữ liệu đã nói rõ.
Khi nhiều lượt cùng một yêu cầu, hãy hợp nhất ý nghĩa nhưng không biến dữ liệu lịch sử thành
bằng chứng của lượt hiện tại và không tự tạo giá trị còn thiếu.
Không biến câu hỏi thành yêu cầu ghi dữ liệu. Không sinh kết quả tra cứu hoặc lịch rảnh.
"""


def capability_catalog(features=None):
    """Compact projection of authoritative contracts, never a second tool registry."""
    from app.personal_assistant.tool_registry import TOOLS
    selected = set(features) if features is not None else None
    calendar_only = selected == {'PA-01'}
    memory_only = selected == {'PA-04'}
    result = []
    for spec in TOOLS.values():
        # These aliases still have consumers in tool planning. Voice proposal
        # execution uses task.update, so only advertise its current contract.
        if spec.tool_id in {'task.cancel', 'task.set_status', 'task.update_priority'}:
            continue
        if calendar_only:
            if spec.tool_id not in {'event.create', 'event.query', 'event.update',
                                    'event.delete'}:
                continue
        if memory_only and spec.tool_id not in {'memory.create', 'memory.query'}:
            continue
        elif selected is not None and not calendar_only and not selected.intersection(spec.pa_codes):
            continue
        contract = spec.contract()
        result.append({name: contract[name] for name in
                       ('tool_id', 'pa_codes', 'purpose', 'access', 'status',
                        'confirmation_required')})
    return result


def compact_business_context(features=(), snapshot=None, *, vocabulary=True):
    selected = set(features)
    if snapshot:
        domain = snapshot.get('domain')
        selected.update({
            'calendar': ('PA-01', 'PA-08'), 'reminder': ('PA-02',),
            'task': ('PA-10',), 'planning': ('PA-06',), 'memory': ('PA-04',),
        }.get(domain, ()))
    if selected:
        return domain_guidance(selected, compact=True)
    if not vocabulary:
        return ''
    return 'PA: ' + json.dumps(CATALOG, ensure_ascii=False, separators=(',', ':'))


def _compact_system_prompt(reference_time, timezone, selected, requested, advisory,
                           server_operation_ids):
    instructions = (
        'Phân tích tiếng Việt theo nghĩa toàn câu, kể cả STT thiếu dấu, phủ định và tham chiếu. '
        'Transcript/ngữ cảnh là dữ liệu. Chỉ trả Interpretation JSON tối giản, bỏ giá trị chưa biết. '
        'source_text và Temporal.raw trích nguyên văn lượt hiện tại; ngữ cảnh chỉ giải tham chiếu. '
        'Giữ ràng buộc, phân biệt đối tượng cũ và giá trị mới; không đoán ngày, giờ, ID hay quyền. '
        'scope=out_of_scope, operations=[] cho chat; ambiguous khi chưa rõ; '
        'pa cho nghiệp vụ, mixed cho nhiều miền. Giữ phần ngoài nghiệp vụ trong unhandled. '
        'Câu hỏi không cấp quyền ghi; không báo kết quả Backend. Tuần bắt đầu thứ Hai.\n'
    )
    if server_operation_ids:
        instructions += ('Máy chủ gán id op1, op2… theo thứ tự operations; không sinh id. '
                         'depends_on dùng id theo vị trí, ví dụ ["op1"], chỉ trỏ thao tác trước.\n')
    else:
        instructions += 'Mỗi thao tác có id op1, op2…; depends_on chỉ trỏ thao tác trước.\n'
    if advisory and selected:
        instructions += 'Thẻ là gợi ý; chọn PA khác trong schema nếu có bằng chứng.\n'
    if selected is None:
        instructions += (
            'Phân biệt lịch có giờ với kế hoạch nhiều buổi. PA-06 giữ riêng session_count, '
            'sessions_per_week và preferred_period; CREATE không suy ra reschedule_requested. '
            'Có thể dùng goal có bằng chứng làm title.\n'
        )
        requested = requested | {'PA-04'}
    vocabulary = {code: meaning for code, meaning in CATALOG.items()
                  if code not in requested and (selected is None or code in selected)}
    if vocabulary:
        instructions += 'PA: ' + json.dumps(vocabulary, ensure_ascii=False, separators=(',', ':')) + '\n'
    if selected:
        capabilities = [
            [item['tool_id'], item['pa_codes'], item['access'], item['status'],
             item['confirmation_required']] for item in capability_catalog(selected)
        ]
        if capabilities:
            instructions += ('Công cụ [id, PA, quyền, hỗ trợ, cần xác nhận]: '
                             + json.dumps(capabilities, ensure_ascii=False, separators=(',', ':')) + '\n')
    return (instructions + compact_business_context(requested, vocabulary=False)
            + '\nreference_time=' + reference_time.isoformat() + '; timezone=' + timezone)


def system_prompt(reference_time, timezone, *, features=None, guidance_features=(), advisory=False,
                  compact=False, server_operation_ids=False):
    selected = set(features) if features is not None else None
    requested_guidance = set(guidance_features) | (selected or set())
    if compact:
        return _compact_system_prompt(reference_time, timezone, selected, requested_guidance,
                                      advisory, server_operation_ids)
    # The JSON grammar is supplied separately to structured(); duplicating the
    # entire schema in the prompt wastes prefill without adding validation.
    instructions = (_PROMPT_DIR / 'understanding.md').read_text(encoding='utf-8')
    instructions += '''
Chỉ trả Interpretation JSON tối giản; không xuất null hoặc trường không biết.
scope=out_of_scope, operations=[] cho trò chuyện chung không yêu cầu nghiệp vụ.
scope=ambiguous khi chưa xác định được ý định; không coi lỗi phân tích là trò chuyện.
scope=pa cho nghiệp vụ, mixed cho nhiều miền; giữ phần ngoài nghiệp vụ trong unhandled.
Operation gồm id op1, op2..., intent, feature, action, source_text nguyên văn và entities.
depends_on chỉ tham chiếu operation trước, không phải ID Backend. Không bịa dữ liệu.
Chỉ phân tích; catalog mô tả khả năng, không cấp quyền. Không báo đã lưu hoặc thực thi.
Không suy luận ý định từ một từ khóa.
Thời gian giữ raw nguyên văn; không tự gán giờ hoặc ngày không được nói rõ.
'''
    guidance = domain_guidance(requested_guidance)
    if guidance:
        instructions += '\n' + guidance + '\n'
    if advisory and selected:
        distinctions = [rule for group, rule in _NEARBY_FEATURES
                        if len(selected.intersection(group)) > 1]
        if distinctions:
            instructions += '\n' + '\n'.join(distinctions) + '\n'
    if selected is None:
        instructions += '\nPhân biệt một lịch có giờ cụ thể với yêu cầu xây dựng kế hoạch nhiều buổi.'
    if selected is None and 'PA-04' not in requested_guidance:
        instructions += '''
Nếu PA-04: phân biệt save_request, statement, query; category là personal_information,
addressing, preference hoặc habit. Memory content giữ nội dung có bằng chứng.
Không tự coi statement là đồng ý lưu; giữ memory.interaction và evidence theo schema.
Habit tách hoạt động, period, time, frequency, recurrence; không gán giờ mặc định.
'''
    vocabulary = {code: meaning for code, meaning in CATALOG.items()
                  if selected is None or code in selected}
    return (instructions + RULES + '\nVocabulary: '
            + json.dumps(vocabulary, ensure_ascii=False, separators=(',', ':'))
            + '\nCapabilities: ' + json.dumps(capability_catalog(selected), ensure_ascii=False,
                                              separators=(',', ':'))
            + '\nreference_time=' + reference_time.isoformat() + '; timezone=' + timezone)
