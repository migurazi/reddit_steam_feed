"""
llm_judge.py 단위 테스트.

LLM 판별 로직을 검증한다. 실제 API 호출은 모킹하여
오프라인에서도 동작하며, 배치/건별 재시도 로직을 테스트한다.
"""

import json
import time
from unittest.mock import patch, MagicMock
import pytest

from llm_judge import (
    judge_single,
    judge_batch,
    judge_posts,
    _apply_result,
    _judge_batch_chunk,
    BATCH_SIZE,
    LLM_CATEGORY_MAP,
    CATEGORY_EMOJI,
)


# ── 테스트용 게시물 생성 헬퍼 ────────────────────────────
def _make_post(title="Test Post", score=100, **overrides):
    """테스트용 게시물 dict를 생성한다."""
    post = {
        "subreddit": "Steam",
        "title": title,
        "selftext": "Some body text.",
        "score": score,
        "flair": "",
        "permalink": f"https://reddit.com/r/Steam/{title.replace(' ', '_')}",
        "num_comments": 10,
        "created_utc": time.time() - 3600,
        "upvote_ratio": 0.9,
        "url": "https://example.com",
        "is_self": True,
        "category": "기타",
        "category_emoji": "🎮",
        "filter_reason": ["점수 ≥ 50"],
    }
    post.update(overrides)
    return post


# ── 유효한 LLM 응답 생성 헬퍼 ────────────────────────────
def _valid_single_response():
    """유효한 단일 LLM 응답 JSON 문자열을 반환."""
    return json.dumps({
        "score": 8,
        "useful": True,
        "category": "무료게임",
        "summary_ko": "무료 게임을 받을 수 있습니다.",
    })


def _valid_batch_response(count):
    """유효한 배치 LLM 응답 JSON 문자열을 반환."""
    items = []
    for i in range(count):
        items.append({
            "id": i,
            "score": 8 - i,
            "useful": i < 3,
            "category": "무료게임" if i == 0 else "기타",
            "summary_ko": f"요약 {i}",
        })
    return json.dumps(items)


# ══════════════════════════════════════════════════════
# _apply_result 테스트
# ══════════════════════════════════════════════════════
class TestApplyResult:
    """LLM 결과를 게시물에 적용하는 로직 테스트."""

    def test_applies_llm_fields(self):
        """LLM 점수, 유용성, 카테고리, 요약이 게시물에 적용된다."""
        post = _make_post()
        result = {
            "score": 9,
            "useful": True,
            "category": "무료게임",
            "summary_ko": "무료 게임입니다.",
        }
        updated = _apply_result(post, result)
        assert updated["llm_score"] == 9
        assert updated["llm_useful"] is True
        assert updated["summary_ko"] == "무료 게임입니다."

    def test_overrides_category(self):
        """LLM 카테고리가 기존 키워드 기반 카테고리를 덮어쓴다."""
        post = _make_post(category="기타", category_emoji="🎮")
        result = {
            "score": 7,
            "useful": True,
            "category": "할인",
            "summary_ko": "할인 정보",
        }
        updated = _apply_result(post, result)
        assert updated["category"] == "할인"
        assert updated["category_emoji"] == "💰"

    def test_adds_llm_tag_to_filter_reason(self):
        """filter_reason에 LLM 점수 태그가 추가된다."""
        post = _make_post(filter_reason=["점수 ≥ 50"])
        result = {
            "score": 6,
            "useful": False,
            "category": "기타",
            "summary_ko": "",
        }
        updated = _apply_result(post, result)
        assert "LLM: 6점" in updated["filter_reason"]

    def test_unknown_category_maps_to_etc(self):
        """LLM_CATEGORY_MAP에 없는 카테고리는 '기타'로 매핑된다."""
        post = _make_post()
        result = {
            "score": 5,
            "useful": False,
            "category": "알수없는",
            "summary_ko": "",
        }
        updated = _apply_result(post, result)
        assert updated["category"] == "기타"
        assert updated["category_emoji"] == "🎮"


# ══════════════════════════════════════════════════════
# judge_single 테스트
# ══════════════════════════════════════════════════════
class TestJudgeSingle:
    """단일 게시물 LLM 판별 테스트."""

    @patch("llm_judge._call_api")
    def test_successful_judgment(self, mock_api):
        """성공적인 LLM 판별 시 결과가 적용된다."""
        mock_api.return_value = _valid_single_response()
        mock_client = MagicMock()

        post = _make_post()
        result = judge_single(post, client=mock_client)

        assert result["llm_score"] == 8
        assert result["llm_useful"] is True
        assert "LLM: 8점" in result["filter_reason"]

    @patch("llm_judge._call_api")
    def test_api_failure_returns_unchanged(self, mock_api):
        """API 호출 실패 시 게시물이 변경되지 않는다."""
        mock_api.return_value = None
        mock_client = MagicMock()

        post = _make_post()
        original_score = post.get("llm_score")
        result = judge_single(post, client=mock_client)

        assert result.get("llm_score") == original_score

    @patch("llm_judge._call_api")
    def test_invalid_response_returns_unchanged(self, mock_api):
        """파싱 불가능한 응답 시 게시물이 변경되지 않는다."""
        mock_api.return_value = "not a valid json response"
        mock_client = MagicMock()

        post = _make_post()
        result = judge_single(post, client=mock_client)

        assert "llm_score" not in result

    def test_no_client_returns_unchanged(self):
        """클라이언트가 None이면 게시물이 변경되지 않는다."""
        post = _make_post()
        result = judge_single(post, client=None)
        assert "llm_score" not in result


# ══════════════════════════════════════════════════════
# judge_batch 테스트
# ══════════════════════════════════════════════════════
class TestJudgeBatch:
    """배치 LLM 판별 테스트."""

    @patch("llm_judge._call_api")
    def test_batch_processes_all(self, mock_api):
        """배치로 모든 게시물이 처리된다."""
        posts = [_make_post(title=f"Post {i}") for i in range(3)]
        mock_api.return_value = _valid_batch_response(3)
        mock_client = MagicMock()

        results = judge_batch(posts, client=mock_client)

        assert len(results) == 3
        assert results[0]["llm_score"] == 8

    @patch("llm_judge._call_api")
    def test_batch_splits_into_chunks(self, mock_api):
        """BATCH_SIZE를 초과하면 여러 청크로 분할된다."""
        posts = [_make_post(title=f"Post {i}") for i in range(BATCH_SIZE + 2)]
        # 첫 번째 배치(5개)와 두 번째 배치(2개) 각각에 대한 응답
        mock_api.side_effect = [
            _valid_batch_response(BATCH_SIZE),
            _valid_batch_response(2),
        ]
        mock_client = MagicMock()

        results = judge_batch(posts, client=mock_client)

        assert len(results) == BATCH_SIZE + 2
        assert mock_api.call_count == 2

    def test_no_client_returns_unchanged(self):
        """클라이언트가 None이면 게시물들이 변경되지 않는다."""
        posts = [_make_post(title=f"Post {i}") for i in range(3)]
        results = judge_batch(posts, client=None)
        assert len(results) == 3
        for p in results:
            assert "llm_score" not in p


# ══════════════════════════════════════════════════════
# _judge_batch_chunk 테스트
# ══════════════════════════════════════════════════════
class TestJudgeBatchChunk:
    """배치 청크 처리 테스트."""

    @patch("llm_judge.judge_single")
    @patch("llm_judge._call_api")
    def test_fallback_to_single_on_batch_failure(self, mock_api, mock_single):
        """배치 API 실패 시 건별 재시도한다."""
        mock_api.return_value = None  # 배치 실패
        mock_single.side_effect = lambda p, client: {**p, "llm_score": 5}
        mock_client = MagicMock()

        posts = [_make_post(title=f"Post {i}") for i in range(3)]
        results = _judge_batch_chunk(posts, mock_client)

        assert len(results) == 3
        assert mock_single.call_count == 3

    @patch("llm_judge.judge_single")
    @patch("llm_judge._call_api")
    def test_partial_parse_retries_failed_items(self, mock_api, mock_single):
        """배치 응답에서 일부만 파싱 가능하면 실패 건만 재시도."""
        # id=0만 포함된 응답 (id=1은 누락)
        partial_response = json.dumps([
            {"id": 0, "score": 9, "useful": True, "category": "무료게임", "summary_ko": "OK"},
        ])
        mock_api.return_value = partial_response
        mock_single.return_value = _make_post(llm_score=5)
        mock_client = MagicMock()

        posts = [_make_post(title=f"Post {i}") for i in range(2)]
        results = _judge_batch_chunk(posts, mock_client)

        assert len(results) == 2
        # Post 0은 배치에서 성공
        assert results[0]["llm_score"] == 9
        # Post 1은 개별 재시도
        assert mock_single.call_count == 1


# ══════════════════════════════════════════════════════
# judge_posts 테스트
# ══════════════════════════════════════════════════════
class TestJudgePosts:
    """judge_posts 메인 진입점 테스트."""

    @patch("llm_judge.HAS_LLM_API", False)
    def test_no_api_key_returns_unchanged(self):
        """API 키가 없으면 게시물이 변경되지 않는다."""
        posts = [_make_post()]
        result = judge_posts(posts)
        assert result == posts

    def test_empty_list(self):
        """빈 리스트 입력 시 빈 리스트 반환."""
        result = judge_posts([])
        assert result == []

    @patch("llm_judge.judge_batch")
    @patch("llm_judge.HAS_LLM_API", True)
    def test_filters_useful_posts(self, mock_batch):
        """유용한 게시물만 필터링하여 반환."""
        mock_batch.return_value = [
            {**_make_post(title="Useful"), "llm_useful": True, "llm_score": 8},
            {**_make_post(title="Not Useful"), "llm_useful": False, "llm_score": 2},
        ]
        result = judge_posts([_make_post(), _make_post()])
        assert len(result) == 1
        assert result[0]["title"] == "Useful"

    @patch("llm_judge.judge_batch")
    @patch("llm_judge.HAS_LLM_API", True)
    def test_returns_all_when_none_useful(self, mock_batch):
        """유용한 게시물이 없으면 전체를 반환 (빈 피드 방지)."""
        mock_batch.return_value = [
            {**_make_post(title="A"), "llm_useful": False},
            {**_make_post(title="B"), "llm_useful": False},
        ]
        result = judge_posts([_make_post(), _make_post()])
        assert len(result) == 2


# ══════════════════════════════════════════════════════
# LLM_CATEGORY_MAP / CATEGORY_EMOJI 상수 테스트
# ══════════════════════════════════════════════════════
class TestConstants:
    """상수 매핑 테스트."""

    def test_all_llm_categories_have_emoji(self):
        """모든 LLM 카테고리에 대응하는 이모지가 있다."""
        for llm_cat, filter_cat in LLM_CATEGORY_MAP.items():
            assert filter_cat in CATEGORY_EMOJI, f"{filter_cat}에 이모지 없음"

    def test_category_map_values(self):
        """카테고리 매핑이 올바르다."""
        assert LLM_CATEGORY_MAP["무료게임"] == "무료"
        assert LLM_CATEGORY_MAP["할인"] == "할인"
        assert LLM_CATEGORY_MAP["기타"] == "기타"
