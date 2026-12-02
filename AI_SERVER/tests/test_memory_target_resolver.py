import copy
import unicodedata

from app.personal_assistant.memory_target_resolver import (
    MemoryTargetStatus, resolve_memory_target)


def records():
    return [
        {"id": 1, "category": "preference", "content": "chơi cầu lông"},
        {"id": 2, "category": "preference", "content": "uống cà phê"},
        {"id": 3, "category": "preference", "content": "chơi bóng đá"},
        {"id": 4, "category": "preference", "content": "uống cà phê sữa"},
        {"id": 5, "category": "habit", "content": "thức dậy lúc 6 giờ sáng"},
        {"id": 6, "category": "habit", "content": "đi ngủ lúc 11 giờ tối"},
        {"id": 7, "category": "habit", "content": "tập thể dục buổi sáng"},
        {"id": 8, "category": "preference", "content": "chơi cầu lông", "deleted_at": "x"},
    ]


def test_t01_t03_exact_matches():
    assert resolve_memory_target("preference", "uống cà phê", records()).record["id"] == 2
    assert resolve_memory_target("preference", "chơi cầu lông", records()).record["id"] == 1
    assert resolve_memory_target("preference", "chơi bóng đá", records()).record["id"] == 3


def test_t04_t06_normalization():
    assert resolve_memory_target("preference", "UỐNG CÀ PHÊ", records()).status is MemoryTargetStatus.EXACT_MATCH
    nfd = unicodedata.normalize("NFD", "uống cà phê")
    assert resolve_memory_target("preference", nfd, records()).status is MemoryTargetStatus.EXACT_MATCH
    assert resolve_memory_target("preference", "  chơi   cầu  lông ", records()).status is MemoryTargetStatus.EXACT_MATCH


def test_t07_fuzzy_is_suggestion_only():
    result = resolve_memory_target("preference", "uống ca phe", records())
    assert result.status in (MemoryTargetStatus.CANDIDATES, MemoryTargetStatus.AMBIGUOUS)
    assert result.record is None
    assert any(c.record["id"] == 2 for c in result.candidates)


def test_t08_t09_specificity_and_ambiguity():
    assert resolve_memory_target("preference", "uống", records()).status is MemoryTargetStatus.AMBIGUOUS
    assert resolve_memory_target("preference", "uống cà phê", records()).record["id"] == 2


def test_t10_t12_invalid_and_not_found():
    assert resolve_memory_target("preference", "không tồn tại", records()).status is MemoryTargetStatus.NOT_FOUND
    assert resolve_memory_target("preference", "", records()).status is MemoryTargetStatus.INVALID
    assert resolve_memory_target("profile", "uống cà phê", records()).status is MemoryTargetStatus.INVALID


def test_t13_t14_category_isolation():
    assert resolve_memory_target("preference", "thức dậy lúc 6 giờ sáng", records()).status is MemoryTargetStatus.NOT_FOUND
    assert resolve_memory_target("habit", "thức dậy lúc 6 giờ sáng", records()).status is MemoryTargetStatus.EXACT_MATCH


def test_t15_t17_active_and_duplicate_exact():
    result = resolve_memory_target("preference", "chơi cầu lông", records())
    assert result.status is MemoryTargetStatus.EXACT_MATCH and result.record["id"] == 1
    duplicate = records() + [{"id": 9, "category": "preference", "content": "chơi cầu lông"}]
    assert resolve_memory_target("preference", "chơi cầu lông", duplicate).status is MemoryTargetStatus.AMBIGUOUS


def test_t16_empty_records():
    assert resolve_memory_target("preference", "cà phê", []).status is MemoryTargetStatus.NOT_FOUND


def test_t18_t20_immutability_and_ids():
    source = records()
    before = copy.deepcopy(source)
    result = resolve_memory_target("preference", "uống ca phe", source)
    assert result.record is None and all(c.record.get("id") in {r["id"] for r in source} for c in result.candidates)
    assert source == before


def test_pa04_identity_resolution_parsed_operation_all_categories_and_selection():
    import asyncio
    from app.personal_assistant.memory_target_resolver import (
        MemorySelectionStore,
        resolve_memory_identity,
        select_memory_candidate,
    )
    from app.personal_assistant.schema import Entities, Operation

    rows = [
        {"id": "101", "owner_user_id": "u1", "category": "personal_information", "content": "làm kỹ sư phần mềm", "revision": 2, "active": True, "consent_to_store": True, "consent_to_use": True},
        {"id": "102", "owner_user_id": "u1", "category": "preference", "content": "uống cà phê đen", "revision": 1, "active": True, "consent_to_store": True, "consent_to_use": True},
        {"id": "103", "owner_user_id": "u1", "category": "preference", "content": "uống cà phê sữa", "revision": 3, "active": True, "consent_to_store": True, "consent_to_use": True},
        {"id": "104", "owner_user_id": "u1", "category": "addressing", "content": "gọi tôi là anh Hoàng", "revision": 1, "active": True, "consent_to_store": True, "consent_to_use": True},
        {"id": "105", "owner_user_id": "u2", "category": "preference", "content": "uống cà phê đen", "revision": 1, "active": True, "consent_to_store": True, "consent_to_use": True},
        {"id": "106", "owner_user_id": "u1", "category": "habit", "content": "chạy bộ sáng", "deleted_at": "2026-12-01T00:00:00Z"},
        {"owner_user_id": "u1", "category": "preference", "content": "không có id"},
    ]
    store = MemorySelectionStore()

    async def fetch():
        return copy.deepcopy(rows)

    # 1. Exact single memory via Operation (independent of raw wording)
    op_exact = Operation(
        id="op1", intent="memory", feature="PA-04", action="query",
        source_text="Nghề nghiệp tôi đã lưu là gì?",
        entities=Entities(category="personal_information", target_query="làm kỹ sư phần mềm"),
    )
    res_exact = asyncio.run(resolve_memory_identity(
        owner_user_id="u1", device_id="d1", session_id="s1",
        fetch_records=fetch, operation=op_exact, selection_store=store,
    ))
    assert res_exact.status is MemoryTargetStatus.EXACT_MATCH
    assert res_exact.identity is not None
    assert res_exact.identity.memory_id == "101"
    assert res_exact.identity.revision == 2

    # 2. Prior context reference in same session vs another session
    res_prior = asyncio.run(resolve_memory_identity(
        owner_user_id="u1", device_id="d1", session_id="s1",
        fetch_records=fetch, selection_store=store, use_prior_context=True,
    ))
    assert res_prior.status is MemoryTargetStatus.EXACT_MATCH and res_prior.identity.memory_id == "101"
    res_other_sess = asyncio.run(resolve_memory_identity(
        owner_user_id="u1", device_id="d1", session_id="s2",
        fetch_records=fetch, selection_store=store, use_prior_context=True,
    ))
    assert res_other_sess.status is MemoryTargetStatus.MISSING_INFO

    # 3. Multiple similar memories -> AMBIGUOUS (never auto-selects), then user picks #2
    op_amb = Operation(
        id="op2", intent="memory", feature="PA-04", action="update",
        source_text="Đổi sở thích cà phê",
        entities=Entities(category="preference", target_query="uống cà phê"),
    )
    res_amb = asyncio.run(resolve_memory_identity(
        owner_user_id="u1", device_id="d1", session_id="s1",
        fetch_records=fetch, operation=op_amb, selection_store=store,
    ))
    assert res_amb.status is MemoryTargetStatus.AMBIGUOUS
    assert res_amb.identity is None and len(res_amb.candidates) == 2
    assert all(c.identity.owner_user_id == "u1" for c in res_amb.candidates)

    # Cross-session selection must fail
    res_cross_sel = asyncio.run(select_memory_candidate(
        owner_user_id="u1", device_id="d1", session_id="s-other",
        index=1, selection_store=store, fetch_records=fetch,
    ))
    assert res_cross_sel.status is MemoryTargetStatus.NOT_FOUND

    # Valid selection re-verifies against Backend
    res_sel = asyncio.run(select_memory_candidate(
        owner_user_id="u1", device_id="d1", session_id="s1",
        index=2, selection_store=store, fetch_records=fetch,
    ))
    assert res_sel.status is MemoryTargetStatus.EXACT_MATCH
    assert res_sel.identity.memory_id in {"102", "103"}

    # 4. Deleted record & record without ID are excluded
    assert asyncio.run(resolve_memory_identity(
        owner_user_id="u1", device_id="d1", session_id="s1",
        fetch_records=fetch, category="habit", target="chạy bộ sáng",
    )).status is MemoryTargetStatus.NOT_FOUND
    assert asyncio.run(resolve_memory_identity(
        owner_user_id="u1", device_id="d1", session_id="s1",
        fetch_records=fetch, category="preference", target="không có id",
    )).status is MemoryTargetStatus.NOT_FOUND


def test_pa04_identity_resolution_consent_ownership_and_backend_errors():
    import asyncio
    from app.personal_assistant.memory_target_resolver import resolve_memory_identity

    called = {"count": 0}

    async def fail_if_called():
        called["count"] += 1
        return []

    # 1. Consent not granted -> fail-closed without calling Backend
    res_consent = asyncio.run(resolve_memory_identity(
        owner_user_id="u1", device_id="d1", session_id="s1",
        fetch_records=fail_if_called, target="cà phê", consent_granted=False,
    ))
    assert res_consent.status is MemoryTargetStatus.CONSENT_REQUIRED
    assert called["count"] == 0

    # 2. Missing session auth -> FORBIDDEN
    res_auth = asyncio.run(resolve_memory_identity(
        owner_user_id="", device_id="d1", session_id="s1",
        fetch_records=fail_if_called, target="cà phê",
    ))
    assert res_auth.status is MemoryTargetStatus.FORBIDDEN

    # 3. Backend 403 -> FORBIDDEN
    async def raise_forbidden():
        raise PermissionError("forbidden")

    assert asyncio.run(resolve_memory_identity(
        owner_user_id="u1", device_id="d1", session_id="s1",
        fetch_records=raise_forbidden, target="cà phê",
    )).status is MemoryTargetStatus.FORBIDDEN

    # 4. Backend 500 -> UNAVAILABLE
    async def raise_unavailable():
        raise RuntimeError("backend down")

    assert asyncio.run(resolve_memory_identity(
        owner_user_id="u1", device_id="d1", session_id="s1",
        fetch_records=raise_unavailable, target="cà phê",
    )).status is MemoryTargetStatus.UNAVAILABLE


