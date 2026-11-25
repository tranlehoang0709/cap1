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

