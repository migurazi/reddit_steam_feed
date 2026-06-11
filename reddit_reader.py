"""
Reddit 게시물 수집 모듈.

Reddit API 키가 있으면 OAuth(oauth.reddit.com)로 인증 수집하고,
없거나 실패하면 공개 RSS 피드로 fallback 한다.

※ 2023~2024 정책 변경 이후 비인증 공개 JSON 엔드포인트(.json)는 다수
  IP에서 403 "Blocked"로 차단된다. 반면 RSS(.rss) 피드는 무인증으로도
  접근 가능하나 score / upvote_ratio / num_comments 가 제공되지 않는다
  (해당 필드는 0으로 채워진다). 완전한 데이터를 원하면 OAuth 를 쓴다.

각 서브레딧에서 게시물을 가져와 표준 dict 리스트로 반환한다.
"""

import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime

import requests

from config import HAS_REDDIT_API, REDDIT_USER_AGENT

logger = logging.getLogger(__name__)

# Atom 네임스페이스 (Reddit RSS 피드)
_ATOM = "{http://www.w3.org/2005/Atom}"
# RSS content HTML 안의 [link] 앵커 href 추출용
_RSS_LINK_RE = re.compile(r'href="([^"]+)"[^>]*>\s*\[link\]')

# ── OAuth app-only 토큰 캐시 (만료 시각까지 재사용) ──────
_oauth_token: str | None = None
_oauth_token_expiry: float = 0.0  # epoch seconds


def _fetch_rss(subreddit: str, sort: str, limit: int) -> list[dict]:
    """
    무인증 공개 RSS(.rss) 피드로 게시물 수집 (fallback).

    score / upvote_ratio / num_comments 는 피드에 없어 0으로 채운다.
    제목 / 링크 / 외부 URL / 작성자 / 작성시각은 추출 가능하다.
    """
    url = f"https://www.reddit.com/r/{subreddit}/{sort}.rss"
    params = {"limit": limit}
    headers = {"User-Agent": REDDIT_USER_AGENT}

    resp = requests.get(url, params=params, headers=headers, timeout=15)
    resp.raise_for_status()

    root = ET.fromstring(resp.content)
    return [
        _normalize_rss_entry(entry, subreddit)
        for entry in root.findall(f"{_ATOM}entry")
    ]


def _normalize_rss_entry(entry: ET.Element, subreddit: str) -> dict:
    """Atom 피드의 entry 하나를 표준 게시물 형식으로 변환."""
    def _text(tag: str) -> str:
        el = entry.find(f"{_ATOM}{tag}")
        return (el.text or "") if el is not None else ""

    title = _text("title")
    content = _text("content")

    link_el = entry.find(f"{_ATOM}link")
    permalink = link_el.get("href", "") if link_el is not None else ""

    # content HTML 안의 [link] 앵커 = 외부 URL. 없으면(=self post) permalink.
    m = _RSS_LINK_RE.search(content)
    url = m.group(1) if m else permalink
    is_self = url.rstrip("/") == permalink.rstrip("/")

    # published(ISO8601) → epoch seconds
    published = _text("published")
    try:
        created_utc = datetime.fromisoformat(published).timestamp()
    except ValueError:
        created_utc = 0.0

    return {
        "subreddit": subreddit,
        "title": title,
        "score": 0,            # RSS 미제공
        "upvote_ratio": 0.0,   # RSS 미제공
        "url": url,
        "permalink": permalink,
        "num_comments": 0,     # RSS 미제공
        "created_utc": created_utc,
        "flair": "",           # RSS category 는 서브레딧명이라 flair 로 쓰지 않음
        "selftext": "",
        "is_self": is_self,
        "has_metrics": False,  # score/ratio 부재 → 필터에서 점수 게이트 건너뜀
    }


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
        "has_metrics": True,
    }


def fetch_subreddit(subreddit: str, sort: str = "hot", limit: int = 25) -> list[dict]:
    """
    단일 서브레딧에서 게시물을 수집한다.

    OAuth 자격증명이 설정되어 있으면 인증 API(oauth.reddit.com)를 사용하고,
    없거나 OAuth 호출이 실패하면 공개 RSS 피드로 fallback 한다.
    """
    if HAS_REDDIT_API:
        try:
            return _fetch_oauth(subreddit, sort, limit)
        except Exception:
            logger.warning("r/%s OAuth 실패 → RSS fallback", subreddit, exc_info=True)
    return _fetch_rss(subreddit, sort, limit)


def _get_oauth_token() -> str:
    """
    app-only(client_credentials) OAuth 토큰을 발급/캐싱한다.

    "script" 타입 앱의 client_id/secret 으로 읽기 전용 토큰을 받는다.
    토큰은 만료 60초 전까지 재사용한다.
    """
    global _oauth_token, _oauth_token_expiry
    now = time.time()
    if _oauth_token and now < _oauth_token_expiry:
        return _oauth_token

    from config import REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET

    resp = requests.post(
        "https://www.reddit.com/api/v1/access_token",
        auth=(REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET),
        data={"grant_type": "client_credentials"},
        headers={"User-Agent": REDDIT_USER_AGENT},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()

    _oauth_token = data["access_token"]
    _oauth_token_expiry = now + data.get("expires_in", 3600) - 60
    return _oauth_token


def _fetch_oauth(subreddit: str, sort: str, limit: int) -> list[dict]:
    """
    OAuth 인증 API(oauth.reddit.com)로 게시물 수집.

    토큰 만료(401) 시 1회 강제 갱신 후 재시도한다.
    """
    global _oauth_token, _oauth_token_expiry

    url = f"https://oauth.reddit.com/r/{subreddit}/{sort}"
    params = {"limit": limit, "raw_json": 1}

    for attempt in range(2):
        token = _get_oauth_token()
        headers = {
            "User-Agent": REDDIT_USER_AGENT,
            "Authorization": f"bearer {token}",
        }
        resp = requests.get(url, params=params, headers=headers, timeout=15)

        # 토큰 만료 추정 시 캐시 무효화 후 1회 재시도
        if resp.status_code == 401 and attempt == 0:
            _oauth_token = None
            _oauth_token_expiry = 0.0
            continue

        resp.raise_for_status()
        data = resp.json()
        return [
            _normalize_post(child["data"], subreddit)
            for child in data["data"]["children"]
        ]

    return []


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
