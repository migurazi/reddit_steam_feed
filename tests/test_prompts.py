"""
prompts.py 단위 테스트.

프롬프트 생성, 응답 파싱, 텍스트 유틸리티 함수를 검증한다.
"""

import json
import pytest

from prompts import (
    build_single_prompt,
    build_batch_prompt,
    parse_single_response,
    parse_batch_response,
    _truncate_to_sentence,
    _extract_json,
    _validate_result,
    SYSTEM_PROMPT,
)


# ── 테스트용 게시물 생성 헬퍼 ────────────────────────────
def _make_post(**overrides):
    """테스트용 게시물 dict를 생성한다."""
    post = {
        "subreddit": "Steam",
        "title": "Free Game Alert",
        "selftext": "Get this game for free until tomorrow.",
        "score": 500,
        "flair": "PSA",
    }
    post.update(overrides)
    return post


# ══════════════════════════════════════════════════════
# _truncate_to_sentence 테스트
# ══════════════════════════════════════════════════════
class TestTruncateToSentence:
    """문장 단위 텍스트 자르기 테스트."""

    def test_short_text_unchanged(self):
        """max_len 이하 텍스트는 그대로 반환."""
        assert _truncate_to_sentence("Hello.", 100) == "Hello."

    def test_truncate_at_period(self):
        """마침표 위치에서 자른다."""
        text = "First sentence. Second sentence. Third sentence is longer."
        result = _truncate_to_sentence(text, 35)
        assert result == "First sentence. Second sentence."

    def test_truncate_at_question_mark(self):
        """물음표 위치에서 자른다."""
        text = "Is this a question? Yes it is. More text."
        result = _truncate_to_sentence(text, 25)
        assert result == "Is this a question?"

    def test_no_sentence_boundary(self):
        """문장 종결부호가 없으면 max_len에서 단순 절단."""
        text = "a" * 100
        result = _truncate_to_sentence(text, 50)
        assert len(result) == 50

    def test_empty_string(self):
        """빈 문자열은 그대로 반환."""
        assert _truncate_to_sentence("", 100) == ""


# ══════════════════════════════════════════════════════
# _extract_json 테스트
# ══════════════════════════════════════════════════════
class TestExtractJson:
    """LLM 응답에서 JSON 추출 테스트."""

    def test_plain_json_object(self):
        """순수 JSON 객체 추출."""
        text = '{"score": 8, "useful": true}'
        result = _extract_json(text)
        assert json.loads(result)["score"] == 8

    def test_json_in_code_block(self):
        """```json 코드블록에서 JSON 추출."""
        text = '```json\n{"score": 5}\n```'
        result = _extract_json(text)
        assert json.loads(result)["score"] == 5

    def test_json_with_surrounding_text(self):
        """전후 텍스트가 있는 JSON 추출."""
        text = 'Here is the result: {"score": 7} end.'
        result = _extract_json(text)
        assert json.loads(result)["score"] == 7

    def test_json_array(self):
        """JSON 배열 추출."""
        text = 'Results: [{"id": 0, "score": 3}]'
        result = _extract_json(text)
        parsed = json.loads(result)
        assert isinstance(parsed, list)
        assert parsed[0]["score"] == 3


# ══════════════════════════════════════════════════════
# _validate_result 테스트
# ══════════════════════════════════════════════════════
class TestValidateResult:
    """LLM 평가 결과 검증 테스트."""

    def test_valid_result(self):
        """유효한 결과는 정상 반환."""
        data = {"score": 8, "useful": True, "category": "무료게임", "summary_ko": "요약입니다."}
        result = _validate_result(data)
        assert result is not None
        assert result["score"] == 8
        assert result["useful"] is True

    def test_score_clamping_high(self):
        """score가 10을 초과하면 10으로 클램핑."""
        data = {"score": 15, "useful": True, "category": "기타", "summary_ko": ""}
        result = _validate_result(data)
        assert result["score"] == 10

    def test_score_clamping_low(self):
        """score가 1 미만이면 1로 클램핑."""
        data = {"score": -5, "useful": False, "category": "기타", "summary_ko": ""}
        result = _validate_result(data)
        assert result["score"] == 1

    def test_score_as_float(self):
        """score가 실수(8.5)로 반환되면 정수로 변환."""
        data = {"score": 8.5, "useful": True, "category": "기타", "summary_ko": ""}
        result = _validate_result(data)
        assert result["score"] == 8

    def test_score_as_string(self):
        """score가 문자열("7")로 반환되면 정수로 변환."""
        data = {"score": "7", "useful": True, "category": "기타", "summary_ko": ""}
        result = _validate_result(data)
        assert result["score"] == 7

    def test_score_as_invalid_string(self):
        """score가 파싱 불가 문자열이면 1로 클램핑."""
        data = {"score": "높음", "useful": True, "category": "기타", "summary_ko": ""}
        result = _validate_result(data)
        assert result["score"] == 1

    def test_invalid_category_defaults_to_etc(self):
        """허용되지 않는 카테고리는 '기타'로 대체."""
        data = {"score": 5, "useful": True, "category": "잘못된카테고리", "summary_ko": ""}
        result = _validate_result(data)
        assert result["category"] == "기타"

    def test_missing_fields_handled(self):
        """필수 필드가 없어도 기본값으로 처리."""
        data = {}
        result = _validate_result(data)
        assert result is not None
        assert result["score"] == 1  # max(1, min(10, 0)) = 1
        assert result["useful"] is False


# ══════════════════════════════════════════════════════
# build_single_prompt 테스트
# ══════════════════════════════════════════════════════
class TestBuildSinglePrompt:
    """단일 게시물 프롬프트 생성 테스트."""

    def test_contains_post_data(self):
        """프롬프트에 게시물 데이터가 포함된다."""
        post = _make_post()
        prompt = build_single_prompt(post)
        assert "Steam" in prompt
        assert "Free Game Alert" in prompt
        assert "500" in prompt

    def test_empty_selftext_shows_none(self):
        """본문이 비어있으면 '(없음)'으로 표시."""
        post = _make_post(selftext="")
        prompt = build_single_prompt(post)
        assert "(없음)" in prompt

    def test_long_selftext_truncated(self):
        """500자 초과 본문은 문장 단위로 잘린다."""
        long_text = "A" * 600
        post = _make_post(selftext=long_text)
        prompt = build_single_prompt(post)
        # 프롬프트에 600자 전체가 포함되지 않아야 함
        assert "A" * 600 not in prompt


# ══════════════════════════════════════════════════════
# build_batch_prompt 테스트
# ══════════════════════════════════════════════════════
class TestBuildBatchPrompt:
    """배치 프롬프트 생성 테스트."""

    def test_contains_all_posts(self):
        """모든 게시물이 프롬프트에 포함된다."""
        posts = [_make_post(title=f"Post {i}") for i in range(3)]
        prompt = build_batch_prompt(posts)
        assert "Post 0" in prompt
        assert "Post 1" in prompt
        assert "Post 2" in prompt
        assert "3개" in prompt

    def test_posts_have_indices(self):
        """각 게시물에 인덱스(id)가 부여된다."""
        posts = [_make_post() for _ in range(2)]
        prompt = build_batch_prompt(posts)
        assert "게시물 0" in prompt
        assert "게시물 1" in prompt


# ══════════════════════════════════════════════════════
# parse_single_response 테스트
# ══════════════════════════════════════════════════════
class TestParseSingleResponse:
    """단일 응답 파싱 테스트."""

    def test_valid_json(self):
        """유효한 JSON 응답을 정상 파싱."""
        text = '{"score": 8, "useful": true, "category": "무료게임", "summary_ko": "무료 게임입니다."}'
        result = parse_single_response(text)
        assert result is not None
        assert result["score"] == 8
        assert result["summary_ko"] == "무료 게임입니다."

    def test_invalid_json_returns_none(self):
        """잘못된 JSON 응답은 None 반환."""
        result = parse_single_response("this is not json")
        assert result is None

    def test_json_in_markdown_code_block(self):
        """마크다운 코드블록 내 JSON도 파싱 가능."""
        text = '```json\n{"score": 6, "useful": false, "category": "기타", "summary_ko": ""}\n```'
        result = parse_single_response(text)
        assert result is not None
        assert result["score"] == 6


# ══════════════════════════════════════════════════════
# parse_batch_response 테스트
# ══════════════════════════════════════════════════════
class TestParseBatchResponse:
    """배치 응답 파싱 테스트."""

    def test_valid_batch(self):
        """유효한 배치 응답을 정상 파싱."""
        data = [
            {"id": 0, "score": 8, "useful": True, "category": "무료게임", "summary_ko": "요약0"},
            {"id": 1, "score": 3, "useful": False, "category": "기타", "summary_ko": "요약1"},
        ]
        text = json.dumps(data)
        results = parse_batch_response(text, 2)
        assert results[0] is not None
        assert results[0]["score"] == 8
        assert results[1] is not None
        assert results[1]["score"] == 3

    def test_missing_id_ignored(self):
        """id가 범위 밖이면 해당 인덱스는 None."""
        data = [{"id": 5, "score": 8, "useful": True, "category": "기타", "summary_ko": ""}]
        results = parse_batch_response(json.dumps(data), 3)
        assert all(r is None for r in results)

    def test_invalid_json_returns_all_none(self):
        """잘못된 JSON은 모두 None 반환."""
        results = parse_batch_response("not json at all", 3)
        assert len(results) == 3
        assert all(r is None for r in results)

    def test_partial_results(self):
        """일부만 파싱 가능한 경우 나머지는 None."""
        data = [
            {"id": 0, "score": 7, "useful": True, "category": "할인", "summary_ko": "할인!"},
        ]
        results = parse_batch_response(json.dumps(data), 3)
        assert results[0] is not None
        assert results[1] is None
        assert results[2] is None


# ══════════════════════════════════════════════════════
# SYSTEM_PROMPT 기본 검증
# ══════════════════════════════════════════════════════
class TestSystemPrompt:
    """시스템 프롬프트 기본 검증."""

    def test_is_nonempty_string(self):
        """시스템 프롬프트가 비어있지 않다."""
        assert isinstance(SYSTEM_PROMPT, str)
        assert len(SYSTEM_PROMPT) > 50

    def test_mentions_json(self):
        """JSON 출력 형식을 명시한다."""
        assert "JSON" in SYSTEM_PROMPT
