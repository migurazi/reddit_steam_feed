"""
Reddit 게시물 수집 모듈.

공개 JSON API (기본)를 사용하며, Reddit API 키가 있으면 PRAW로 전환한다.
각 서브레딧에서 게시물을 가져와 표준 dict 리스트로 반환한다.
"""

import logging
import time

import requests

from config import HAS_REDDIT_API, REDDIT_USER_AGENT

logger = logging.getLogger(__name__)

# ── PRAW 클라이언트 캐시 (재사용) ────────────────────────
_praw_reddit = None


def _fetch_json_api(subreddit: str, sort: str, limit: int) -> list[dict]:
    """
    Reddit 공개 JSON API로 게시물 수집.

    API 키 없이 동작하며, rate limit은 약 10 req/min.
    User-Agent 헤더가 반드시 필요하다 (없으면 429/403).
    """
    url = f"https://www.reddit.com/r/{subreddit}/{sort}.json"
    params = {"limit": limit}
    headers = {"User-Agent": REDDIT_USER_AGENT}

    resp = requests.get(url, params=params, headers=headers, timeout=15)
    resp.raise_for_status()

    data = resp.json()
    posts = []
    for child in data["data"]["children"]:
        p = child["data"]
        posts.append(_normalize_post(p, subreddit))
    return posts


def _normalize_post(p: dict, subreddit: str) -> dict:
    """Reddit API 응답의 게시물 하나를 표준 형식으로 변환."""
    return {
        "subreddit": subreddit,
        "title": p.get("title", ""),
        "score": p.get("score", 0),
        "upvote_ratio": p.get("upvote_ratio", 0.0),
        "url": p.get("url", ""),
        "permalink": f"https://www.reddit.com{p.get('permalink', '')}",
        "num_comments": p.get("num_comments", 0),
        "created_utc": p.get("created_utc", 0.0),
        "flair": p.get("link_flair_text") or "",
        "selftext": p.get("selftext", ""),
        "is_self": p.get("is_self", False),
    }


def fetch_subreddit(subreddit: str, sort: str = "hot", limit: int = 25) -> list[dict]:
    """
    단일 서브레딧에서 게시물을 수집한다.

    PRAW가 설정되어 있으면 PRAW를 사용하고,
    아니면 공개 JSON API를 사용한다.
    """
    if HAS_REDDIT_API:
        return _fetch_praw(subreddit, sort, limit)
    return _fetch_json_api(subreddit, sort, limit)


def _fetch_praw(subreddit: str, sort: str, limit: int) -> list[dict]:
    """
    PRAW 라이브러리로 게시물 수집 (API 키 필요).

    PRAW가 설치되지 않았으면 JSON API로 fallback.
    """
    try:
        import praw
        from config import REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET

        global _praw_reddit
        if _praw_reddit is None:
            _praw_reddit = praw.Reddit(
                client_id=REDDIT_CLIENT_ID,
                client_secret=REDDIT_CLIENT_SECRET,
                user_agent=REDDIT_USER_AGENT,
            )
        reddit = _praw_reddit
        sub = reddit.subreddit(subreddit)
        getter = getattr(sub, sort, sub.hot)
        posts = []
        for p in getter(limit=limit):
            posts.append({
                "subreddit": subreddit,
                "title": p.title,
                "score": p.score,
                "upvote_ratio": p.upvote_ratio,
                "url": p.url,
                "permalink": f"https://www.reddit.com{p.permalink}",
                "num_comments": p.num_comments,
                "created_utc": p.created_utc,
                "flair": p.link_flair_text or "",
                "selftext": p.selftext or "",
                "is_self": p.is_self,
            })
        return posts
    except ImportError:
        # PRAW 미설치 시 JSON API fallback
        return _fetch_json_api(subreddit, sort, limit)


def fetch_all(filters: dict) -> list[dict]:
    """
    filters.json의 subreddits 설정에 따라 모든 서브레딧에서 게시물을 수집한다.

    enabled=false인 서브레딧은 건너뛴다.
    서브레딧 간 2초 간격으로 rate limit을 방지한다.
    """
    all_posts = []
    enabled_subs = [s for s in filters.get("subreddits", []) if s.get("enabled", True)]

    for i, sub_conf in enumerate(enabled_subs):
        name = sub_conf["name"]
        sort = sub_conf.get("sort", "hot")
        limit = sub_conf.get("limit", 25)

        try:
            posts = fetch_subreddit(name, sort, limit)
            all_posts.extend(posts)
        except Exception:
            logger.exception("r/%s 수집 실패", name)

        # 마지막 서브레딧이 아닌 경우 rate limit 방지 대기
        if i < len(enabled_subs) - 1:
            time.sleep(2)

    return all_posts
