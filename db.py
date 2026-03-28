"""
SQLite 캐시 & 이력 관리 모듈.

게시물 데이터를 로컬 SQLite DB에 캐시하여,
신규분만 Reddit API / 번역 / LLM을 호출하고
기존 글은 score/댓글 수만 갱신한다.
읽음 표시 및 자동 정리(14일) 기능을 포함한다.
"""

import json
import logging
import sqlite3
import time
from pathlib import Path

logger = logging.getLogger(__name__)

from config import BASE_DIR

# ── DB 파일 경로 ────────────────────────────────────────
DB_PATH = BASE_DIR / "feed.db"

# ── 자동 정리 기준 (일) ──────────────────────────────────
CLEANUP_DAYS = 14


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """
    SQLite 연결을 생성한다.

    WAL 모드를 활성화하여 동시 읽기/쓰기 성능을 개선하고,
    타임아웃��� 10초로 설정하여 SQLITE_BUSY 에러를 방지한다.
    Row factory를 설정하여 쿼리 결과를 dict처럼 접근할 수 있게 한다.

    Args:
        db_path: DB 파일 경로. None��면 기본 경로(feed.db) 사용.
                 ":memory:"를 전달하면 인메모리 DB 생성 (테스트용).

    Returns:
        sqlite3.Connection 인스턴스
    """
    path = str(db_path or DB_PATH)
    conn = sqlite3.connect(path, timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # WAL 모드: 동시 읽기/쓰기 허용, 인메모리 DB에서는 무시됨
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """
    DB 스키마를 초기화한다. 테이블이 이미 존재하면 아무것도 하지 않는다.

    posts 테이블은 permalink을 기본키로 사용하며,
    subreddit + fetched_at 인덱스로 서브레딧별 최신 조회를 최적화한다.
    """
    conn.execute("""
        CREATE TABLE IF NOT EXISTS posts (
            permalink TEXT PRIMARY KEY,
            subreddit TEXT,
            title_original TEXT,
            title_ko TEXT,
            selftext_original TEXT,
            selftext_ko TEXT,
            summary_ko TEXT,
            score INTEGER,
            upvote_ratio REAL,
            num_comments INTEGER,
            flair TEXT,
            url TEXT,
            is_self BOOLEAN,
            llm_score INTEGER,
            llm_useful BOOLEAN,
            category TEXT,
            category_emoji TEXT,
            filter_reason TEXT,
            is_read BOOLEAN DEFAULT 0,
            fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            created_utc REAL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_posts_subreddit_fetched
        ON posts (subreddit, fetched_at DESC)
    """)
    # created_utc 인덱스: get_cached_posts()의 WHERE 조건 최적화
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_posts_created_utc
        ON posts (created_utc DESC)
    """)
    conn.commit()


def upsert_post(conn: sqlite3.Connection, post: dict) -> None:
    """
    게시물을 DB에 저장한다. 이미 존재하면 score, num_comments,
    upvote_ratio만 갱신한다 (번역/LLM 결과는 유지).

    ON CONFLICT를 사용하여 단일 쿼리로 insert/update를 처리한다.

    Args:
        conn: DB 연결
        post: 게시물 dict
    """
    # filter_reason은 리스트이므로 JSON 문자열로 저장
    filter_reason = post.get("filter_reason", [])
    if isinstance(filter_reason, list):
        filter_reason = json.dumps(filter_reason, ensure_ascii=False)

    conn.execute("""
        INSERT INTO posts (
            permalink, subreddit, title_original, title_ko,
            selftext_original, selftext_ko, summary_ko,
            score, upvote_ratio, num_comments, flair, url, is_self,
            llm_score, llm_useful, category, category_emoji, filter_reason,
            created_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(permalink) DO UPDATE SET
            score = excluded.score,
            num_comments = excluded.num_comments,
            upvote_ratio = excluded.upvote_ratio
    """, (
        post.get("permalink", ""),
        post.get("subreddit", ""),
        post.get("title", ""),
        post.get("title_ko"),
        post.get("selftext", ""),
        post.get("selftext_ko"),
        post.get("summary_ko"),
        post.get("score", 0),
        post.get("upvote_ratio", 0.0),
        post.get("num_comments", 0),
        post.get("flair", ""),
        post.get("url", ""),
        post.get("is_self", False),
        post.get("llm_score"),
        post.get("llm_useful"),
        post.get("category"),
        post.get("category_emoji"),
        filter_reason,
        post.get("created_utc", 0.0),
    ))
    conn.commit()


def upsert_posts(conn: sqlite3.Connection, posts: list[dict]) -> None:
    """
    여러 게시물을 한 번에 DB에 저장한다.

    트랜잭션 하나로 묶어서 성능을 최적화한다.

    Args:
        conn: DB 연결
        posts: 게시물 dict 리스트
    """
    for post in posts:
        filter_reason = post.get("filter_reason", [])
        if isinstance(filter_reason, list):
            filter_reason = json.dumps(filter_reason, ensure_ascii=False)

        conn.execute("""
            INSERT INTO posts (
                permalink, subreddit, title_original, title_ko,
                selftext_original, selftext_ko, summary_ko,
                score, upvote_ratio, num_comments, flair, url, is_self,
                llm_score, category, category_emoji, filter_reason,
                created_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(permalink) DO UPDATE SET
                score = excluded.score,
                num_comments = excluded.num_comments,
                upvote_ratio = excluded.upvote_ratio
        """, (
            post.get("permalink", ""),
            post.get("subreddit", ""),
            post.get("title", ""),
            post.get("title_ko"),
            post.get("selftext", ""),
            post.get("selftext_ko"),
            post.get("summary_ko"),
            post.get("score", 0),
            post.get("upvote_ratio", 0.0),
            post.get("num_comments", 0),
            post.get("flair", ""),
            post.get("url", ""),
            post.get("is_self", False),
            post.get("llm_score"),
            post.get("category"),
            post.get("category_emoji"),
            filter_reason,
            post.get("created_utc", 0.0),
        ))
    conn.commit()


def get_cached_posts(conn: sqlite3.Connection, max_age_days: int = 3) -> list[dict]:
    """
    DB에서 캐시된 게시물을 조회한다.

    max_age_days 이내의 게시물만 반환하며, score 내림차순으로 정렬한다.

    Args:
        conn: DB 연결
        max_age_days: 최근 N일 이내 게시물만 조회

    Returns:
        게시물 dict 리스트
    """
    cutoff = time.time() - (max_age_days * 86400)
    cursor = conn.execute("""
        SELECT * FROM posts
        WHERE created_utc > ?
        ORDER BY score DESC
    """, (cutoff,))

    posts = []
    for row in cursor:
        post = _row_to_dict(row)
        posts.append(post)
    return posts


def get_cached_permalinks(conn: sqlite3.Connection) -> set[str]:
    """
    DB에 캐시된 모든 게시물의 permalink 집합을 반환한다.

    신규 게시물 판별 시 사용한다.

    Args:
        conn: DB 연결

    Returns:
        permalink 문자열 집합
    """
    cursor = conn.execute("SELECT permalink FROM posts")
    return {row["permalink"] for row in cursor}


def update_selftext_ko(conn: sqlite3.Connection, permalink: str, selftext_ko: str) -> None:
    """
    게시물의 번역된 본문을 DB에 저장한다.

    지연 번역(펼칠 때 번역) 결과를 캐시하여
    다음 세션에서 재번역을 방지한다.

    Args:
        conn: DB 연결
        permalink: 게시물 permalink
        selftext_ko: 번역된 본문
    """
    conn.execute(
        "UPDATE posts SET selftext_ko = ? WHERE permalink = ?",
        (selftext_ko, permalink),
    )
    conn.commit()


def mark_as_read(conn: sqlite3.Connection, permalink: str) -> None:
    """
    게시물을 읽음 상태로 표시한다.

    Args:
        conn: DB 연결
        permalink: 게시물 permalink
    """
    conn.execute(
        "UPDATE posts SET is_read = 1 WHERE permalink = ?",
        (permalink,),
    )
    conn.commit()


def is_read(conn: sqlite3.Connection, permalink: str) -> bool:
    """
    게시물의 읽음 여부를 확인한다.

    Args:
        conn: DB 연결
        permalink: 게시물 permalink

    Returns:
        읽음 여부 (DB에 없으면 False)
    """
    cursor = conn.execute(
        "SELECT is_read FROM posts WHERE permalink = ?",
        (permalink,),
    )
    row = cursor.fetchone()
    if row is None:
        return False
    return bool(row["is_read"])


def cleanup_old_posts(conn: sqlite3.Connection, days: int = CLEANUP_DAYS) -> int:
    """
    지정 일수보다 오래된 게시물을 삭제한다.

    Args:
        conn: DB 연결
        days: 기준 일수 (기본 14일)

    Returns:
        삭제된 행 수
    """
    cutoff = time.time() - (days * 86400)
    cursor = conn.execute(
        "DELETE FROM posts WHERE created_utc < ?",
        (cutoff,),
    )
    conn.commit()
    return cursor.rowcount


def _row_to_dict(row: sqlite3.Row) -> dict:
    """
    sqlite3.Row를 게시물 dict로 변환한다.

    DB에 JSON 문자열로 저장된 filter_reason을 리스트로 복원하고,
    컬럼명을 앱 내부 명명 규칙에 맞게 매핑한다.
    """
    d = dict(row)

    # title_original → title (앱 내부 통일)
    d["title"] = d.pop("title_original", "")
    d["selftext"] = d.pop("selftext_original", "")

    # filter_reason: JSON 문자열 → 리스트
    fr = d.get("filter_reason")
    if isinstance(fr, str):
        try:
            d["filter_reason"] = json.loads(fr)
        except json.JSONDecodeError:
            logger.warning("filter_reason JSON 파싱 실패: %s", fr)
            d["filter_reason"] = []
    elif fr is None:
        d["filter_reason"] = []

    # boolean 필드: int → bool 변환
    d["is_read"] = bool(d.get("is_read", 0))
    d["llm_useful"] = bool(d.get("llm_useful", 0)) if d.get("llm_useful") is not None else None

    return d
