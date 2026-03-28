"""
filter.py 단위 테스트.

규칙 기반 필터링 로직의 각 조건(날짜, 점수, 키워드, flair, 카테고리)을
개별적으로 검증한다.
"""

import time
import pytest

from filter import filter_posts, _check_post, _detect_category


# ── 테스트용 기본 필터 설정 ────────────────────────────
def _default_filters():
    """테스트에서 사용할 기본 filters 설정을 반환한다."""
    return {
        "subreddits": [],
        "score": {
            "min_score": 50,
            "min_score_with_keyword": 10,
            "min_upvote_ratio": 0.75,
        },
        "keywords": {
            "priority": ["free", "sale", "update"],
            "exclude": ["meme", "rant"],
        },
        "flairs": {
            "priority": ["PSA", "Deal"],
            "exclude": ["Fluff"],
        },
        "max_age_days": 3,
    }


# ── 테스트용 게시물 생성 헬퍼 ──────────────────────────
def _make_post(
    title="Test Post",
    score=100,
    upvote_ratio=0.9,
    flair="",
    created_utc=None,
    selftext="",
):
    """테스트용 게시물 dict를 생성한다."""
    if created_utc is None:
        # 기본: 1시간 전 게시
        created_utc = time.time() - 3600
    return {
        "subreddit": "TestSub",
        "title": title,
        "score": score,
        "upvote_ratio": upvote_ratio,
        "url": "https://example.com",
        "permalink": "https://www.reddit.com/r/TestSub/test",
        "num_comments": 10,
        "created_utc": created_utc,
        "flair": flair,
        "selftext": selftext,
        "is_self": True,
    }


# ══════════════════════════════════════════════════════
# _detect_category 테스트
# ══════════════════════════════════════════════════════
class TestDetectCategory:
    """카테고리 이모지 매핑 테스트."""

    def test_free_category(self):
        """'free' 키워드가 포함된 제목은 '무료' 카테고리."""
        result = _detect_category("get this game for free")
        assert result["name"] == "무료"
        assert result["emoji"] == "🆓"

    def test_sale_category(self):
        """'sale' 키워드는 '할인' 카테고리."""
        result = _detect_category("steam summer sale 2024")
        assert result["name"] == "할인"

    def test_update_category(self):
        """'update' 키워드는 '업데이트' 카테고리."""
        result = _detect_category("major update released")
        assert result["name"] == "업데이트"

    def test_security_category(self):
        """'warning' 키워드는 '보안' 카테고리."""
        result = _detect_category("security warning for all users")
        assert result["name"] == "보안"

    def test_tip_category(self):
        """'guide' 키워드는 '팁' 카테고리."""
        result = _detect_category("beginner guide to steam")
        assert result["name"] == "팁"

    def test_default_category(self):
        """매칭 키워드가 없으면 '기타' 카테고리."""
        result = _detect_category("random post about nothing")
        assert result["name"] == "기타"
        assert result["emoji"] == "🎮"

    def test_priority_order(self):
        """'free'와 'sale' 모두 포함 시 '무료'가 우선 (우선순위 높음)."""
        result = _detect_category("free game on sale today")
        assert result["name"] == "무료"


# ══════════════════════════════════════════════════════
# _check_post 테스트
# ══════════════════════════════════════════════════════
class TestCheckPost:
    """개별 게시물 필터 조건 테스트."""

    def test_pass_high_score(self):
        """점수가 min_score 이상이면 통과."""
        post = _make_post(title="Good Post", score=100)
        filters = _default_filters()
        result = _check_post(post, filters)
        assert result is not None
        assert "점수 ≥ 50" in result["filter_reason"]

    def test_fail_low_score(self):
        """점수가 min_score 미만이고 키워드도 없으면 탈락."""
        post = _make_post(title="Boring Post", score=10)
        filters = _default_filters()
        result = _check_post(post, filters)
        assert result is None

    def test_pass_keyword_with_low_score(self):
        """우선 키워드가 있으면 낮은 점수(min_score_with_keyword)로도 통과."""
        post = _make_post(title="Free Game Here", score=15)
        filters = _default_filters()
        result = _check_post(post, filters)
        assert result is not None
        assert any("키워드" in r for r in result["filter_reason"])

    def test_fail_exclude_keyword(self):
        """제외 키워드가 포함되면 탈락."""
        post = _make_post(title="This is a meme post", score=500)
        filters = _default_filters()
        result = _check_post(post, filters)
        assert result is None

    def test_fail_exclude_flair(self):
        """제외 flair가 매칭되면 탈락."""
        post = _make_post(title="Funny Post", score=500, flair="Fluff")
        filters = _default_filters()
        result = _check_post(post, filters)
        assert result is None

    def test_fail_old_post(self):
        """max_age_days를 초과한 게시물은 탈락."""
        old_time = time.time() - (10 * 86400)  # 10일 전
        post = _make_post(title="Old Post", score=500, created_utc=old_time)
        filters = _default_filters()
        result = _check_post(post, filters)
        assert result is None

    def test_fail_low_upvote_ratio(self):
        """upvote 비율이 기준 미만이면 탈락."""
        post = _make_post(title="Controversial", score=100, upvote_ratio=0.5)
        filters = _default_filters()
        result = _check_post(post, filters)
        assert result is None

    def test_priority_flair_lowers_threshold(self):
        """우선 flair가 매칭되면 점수 기준이 낮아진다."""
        post = _make_post(title="Important Notice", score=15, flair="PSA")
        filters = _default_filters()
        result = _check_post(post, filters)
        assert result is not None

    def test_category_assigned(self):
        """통과한 게시물에 카테고리가 부여된다."""
        post = _make_post(title="Free Steam Game", score=100)
        filters = _default_filters()
        result = _check_post(post, filters)
        assert result is not None
        assert result["category"] == "무료"
        assert result["category_emoji"] == "🆓"


# ══════════════════════════════════════════════════════
# filter_posts 통합 테스트
# ══════════════════════════════════════════════════════
class TestFilterPosts:
    """filter_posts 함수 통합 테스트."""

    def test_returns_sorted_by_score(self):
        """결과가 점수 내림차순으로 정렬된다."""
        posts = [
            _make_post(title="Low", score=60),
            _make_post(title="High", score=200),
            _make_post(title="Mid", score=100),
        ]
        filters = _default_filters()
        result = filter_posts(posts, filters)
        scores = [p["score"] for p in result]
        assert scores == sorted(scores, reverse=True)

    def test_empty_input(self):
        """빈 리스트 입력 시 빈 리스트 반환."""
        result = filter_posts([], _default_filters())
        assert result == []

    def test_all_filtered_out(self):
        """모든 게시물이 탈락하면 빈 리스트 반환."""
        posts = [_make_post(title="Boring", score=1)]
        result = filter_posts(posts, _default_filters())
        assert result == []

    def test_mixed_pass_and_fail(self):
        """통과/탈락이 섞인 경우 통과한 것만 반환."""
        posts = [
            _make_post(title="Free Game", score=100),  # 통과
            _make_post(title="Meme Post", score=500),   # 제외 키워드로 탈락
            _make_post(title="Boring", score=5),         # 점수 부족
        ]
        result = filter_posts(posts, _default_filters())
        assert len(result) == 1
        assert result[0]["title"] == "Free Game"
