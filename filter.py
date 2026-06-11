"""
규칙 기반 게시물 필터링 모듈.

filters.json의 설정에 따라 날짜, 점수, 키워드, flair 조건으로
게시물을 필터링한다. 각 게시물에 카테고리와 필터 매칭 사유를 기록한다.
"""

import time

# ── 카테고리 이모지 매핑 ───────────────────────────────
# 우선순위 순서대로 정의. 여러 카테고리 매칭 시 첫 번째 적용.
CATEGORY_MAP = [
    {
        "name": "무료",
        "emoji": "🆓",
        "keywords": ["free", "무료", "100%", "giveaway"],
    },
    {
        "name": "할인",
        "emoji": "💰",
        "keywords": ["sale", "할인", "discount", "deal", "% off"],
    },
    {
        "name": "업데이트",
        "emoji": "📢",
        "keywords": ["update", "patch", "업데이트"],
    },
    {
        "name": "보안",
        "emoji": "🔒",
        "keywords": ["warning", "경고", "alert", "security"],
    },
    {
        "name": "팁",
        "emoji": "💡",
        "keywords": ["tip", "trick", "guide", "팁"],
    },
]

DEFAULT_CATEGORY = {"name": "기타", "emoji": "🎮"}


def _detect_category(title_lower: str) -> dict:
    """
    제목 키워드 기반으로 카테고리를 판별한다.

    CATEGORY_MAP을 우선순위 순으로 순회하며,
    첫 번째 매칭된 카테고리를 반환한다.
    """
    for cat in CATEGORY_MAP:
        for kw in cat["keywords"]:
            if kw.lower() in title_lower:
                return {"name": cat["name"], "emoji": cat["emoji"]}
    return DEFAULT_CATEGORY.copy()


def _check_post(post: dict, filters: dict) -> dict | None:
    """
    단일 게시물에 필터 조건을 적용한다.

    통과하면 filter_reason, category, category_emoji를 추가하여 반환.
    통과하지 못하면 None 반환.
    """
    title_lower = post["title"].lower()
    score_conf = filters.get("score", {})
    kw_conf = filters.get("keywords", {})
    flair_conf = filters.get("flairs", {})
    max_age_days = filters.get("max_age_days", 3)

    # ── 1. 날짜 필터 ──────────────────────────────────
    age_seconds = time.time() - post["created_utc"]
    if age_seconds > max_age_days * 86400:
        return None

    # ── 2. 제외 키워드 체크 ────────────────────────────
    for kw in kw_conf.get("exclude", []):
        if kw.lower() in title_lower:
            return None

    # ── 3. 제외 flair 체크 ─────────────────────────────
    post_flair = post.get("flair", "").lower()
    for flair in flair_conf.get("exclude", []):
        if flair.lower() == post_flair:
            return None

    # ── 4. 우선 키워드 매칭 ────────────────────────────
    matched_keywords = [
        kw for kw in kw_conf.get("priority", [])
        if kw.lower() in title_lower
    ]

    # ── 5. 우선 flair 매칭 ─────────────────────────────
    matched_flairs = [
        flair for flair in flair_conf.get("priority", [])
        if flair.lower() == post_flair
    ]

    has_priority = len(matched_keywords) > 0 or len(matched_flairs) > 0

    # ── 6. 점수 기준 결정 ──────────────────────────────
    # RSS fallback 게시물은 score/upvote_ratio 가 없으므로(has_metrics=False)
    # 점수 게이트를 건너뛴다. 날짜·키워드·flair 필터는 그대로 적용된다.
    min_score = (
        score_conf.get("min_score_with_keyword", 10)
        if has_priority
        else score_conf.get("min_score", 50)
    )

    if post.get("has_metrics", True):
        if post["score"] < min_score:
            return None

        min_ratio = score_conf.get("min_upvote_ratio", 0.75)
        if post["upvote_ratio"] < min_ratio:
            return None

    # ── 7. 매칭 사유 기록 ──────────────────────────────
    reasons = []
    if matched_keywords:
        reasons.append(f"키워드: {', '.join(matched_keywords)}")
    if matched_flairs:
        reasons.append(f"flair: {', '.join(matched_flairs)}")
    if post["score"] >= score_conf.get("min_score", 50):
        reasons.append(f"점수 ≥ {score_conf.get('min_score', 50)}")

    # ── 8. 카테고리 판별 ───────────────────────────────
    category = _detect_category(title_lower)

    post["filter_reason"] = reasons if reasons else ["기본 통과"]
    post["category"] = category["name"]
    post["category_emoji"] = category["emoji"]

    return post


def filter_posts(posts: list[dict], filters: dict) -> list[dict]:
    """
    게시물 목록을 필터링하고 점수 내림차순으로 정렬한다.

    각 게시물에 filter_reason, category, category_emoji 필드를 추가한다.
    """
    filtered = []
    for post in posts:
        result = _check_post(post, filters)
        if result is not None:
            filtered.append(result)

    filtered.sort(key=lambda p: p["score"], reverse=True)
    return filtered
