"""
db.py 단위 테스트.

SQLite 캐시/이력 관리 모듈의 CRUD, 읽음 표시, 자동 정리,
그리고 데이터 변환 로직을 검증한다.
인메모리 DB(:memory:)를 사용하여 파일시스템 의존성 없이 동작한다.
"""

import json
import time
import sqlite3
import pytest

from db import (
    get_connection,
    init_db,
    upsert_post,
    upsert_posts,
    get_cached_posts,
    get_cached_permalinks,
    mark_as_read,
    is_read,
    update_selftext_ko,
    cleanup_old_posts,
    _row_to_dict,
)


# ── 인메모리 DB 연결 fixture ─────────────────────────────
@pytest.fixture
def conn():
    """각 테스트마다 새로운 인메모리 DB 연결을 제공한다."""
    c = get_connection(":memory:")
    init_db(c)
    yield c
    c.close()


# ── 테스트용 게시물 생성 헬퍼 ────────────────────────────
def _make_post(permalink="/r/test/1", title="Test Post", score=100, **overrides):
    """테스트용 게시물 dict를 생성한다."""
    post = {
        "permalink": permalink,
        "subreddit": "Steam",
        "title": title,
        "title_ko": "테스트 게시물",
        "selftext": "Body text",
        "selftext_ko": "본문 텍스트",
        "summary_ko": None,
        "score": score,
        "upvote_ratio": 0.9,
        "num_comments": 10,
        "flair": "PSA",
        "url": "https://example.com",
        "is_self": True,
        "llm_score": None,
        "category": "기타",
        "category_emoji": "🎮",
        "filter_reason": ["점수 ≥ 50"],
        "created_utc": time.time() - 3600,
    }
    post.update(overrides)
    return post


# ══════════════════════════════════════════════════════
# init_db 테스트
# ══════════════════════════════════════════════════════
class TestInitDb:
    """DB 스키마 초기화 테스트."""

    def test_creates_posts_table(self, conn):
        """posts 테이블이 생성된다."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='posts'"
        )
        assert cursor.fetchone() is not None

    def test_creates_index(self, conn):
        """서브레딧별 인덱스가 생성된다."""
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_posts_subreddit_fetched'"
        )
        assert cursor.fetchone() is not None

    def test_idempotent(self, conn):
        """init_db를 여러 번 호출해도 에러가 발생하지 않는다."""
        init_db(conn)  # 두 번째 호출
        init_db(conn)  # 세 번째 호출
        cursor = conn.execute("SELECT count(*) FROM posts")
        assert cursor.fetchone()[0] == 0


# ══════════════════════════════════════════════════════
# upsert_post 테스트
# ══════════════════════════════════════════════════════
class TestUpsertPost:
    """게시물 삽입/갱신 테스트."""

    def test_insert_new_post(self, conn):
        """새 게시물이 정상 삽입된다."""
        post = _make_post()
        upsert_post(conn, post)

        cursor = conn.execute("SELECT count(*) FROM posts")
        assert cursor.fetchone()[0] == 1

    def test_updates_score_on_conflict(self, conn):
        """같은 permalink로 재삽입하면 score만 갱신된다."""
        post = _make_post(permalink="/r/test/dup", score=100)
        upsert_post(conn, post)

        # score를 200으로 변경하여 재삽입
        post["score"] = 200
        upsert_post(conn, post)

        cursor = conn.execute("SELECT score FROM posts WHERE permalink = ?", ("/r/test/dup",))
        assert cursor.fetchone()[0] == 200

    def test_preserves_title_on_conflict(self, conn):
        """재삽입 시 title_ko는 변경되지 않는다 (score만 갱신)."""
        post = _make_post(permalink="/r/test/keep")
        post["title_ko"] = "원래 번역"
        upsert_post(conn, post)

        # title_ko를 변경하여 재삽입
        post["title_ko"] = "바뀐 번역"
        upsert_post(conn, post)

        cursor = conn.execute(
            "SELECT title_ko FROM posts WHERE permalink = ?", ("/r/test/keep",)
        )
        assert cursor.fetchone()[0] == "원래 번역"

    def test_filter_reason_stored_as_json(self, conn):
        """filter_reason 리스트가 JSON 문자열로 저장된다."""
        post = _make_post(filter_reason=["키워드: free", "점수 ≥ 50"])
        upsert_post(conn, post)

        cursor = conn.execute("SELECT filter_reason FROM posts")
        stored = cursor.fetchone()[0]
        parsed = json.loads(stored)
        assert "키워드: free" in parsed
        assert "점수 ≥ 50" in parsed


# ══════════════════════════════════════════════════════
# upsert_posts 테스트
# ══════════════════════════════════════════════════════
class TestUpsertPosts:
    """여러 게시물 일괄 삽입 테스트."""

    def test_inserts_multiple(self, conn):
        """여러 게시물을 한 번에 삽입한다."""
        posts = [_make_post(permalink=f"/r/test/{i}") for i in range(5)]
        upsert_posts(conn, posts)

        cursor = conn.execute("SELECT count(*) FROM posts")
        assert cursor.fetchone()[0] == 5

    def test_empty_list(self, conn):
        """빈 리스트 입력 시 아무 작업도 하지 않는다."""
        upsert_posts(conn, [])
        cursor = conn.execute("SELECT count(*) FROM posts")
        assert cursor.fetchone()[0] == 0


# ══════════════════════════════════════════════════════
# get_cached_posts 테스트
# ══════════════════════════════════════════════════════
class TestGetCachedPosts:
    """캐시된 게시물 조회 테스트."""

    def test_returns_recent_posts(self, conn):
        """max_age_days 이내 게시물만 반환한다."""
        recent = _make_post(permalink="/r/new", created_utc=time.time() - 3600)
        old = _make_post(permalink="/r/old", created_utc=time.time() - (10 * 86400))
        upsert_post(conn, recent)
        upsert_post(conn, old)

        posts = get_cached_posts(conn, max_age_days=3)
        permalinks = [p["permalink"] for p in posts]
        assert "/r/new" in permalinks
        assert "/r/old" not in permalinks

    def test_sorted_by_score_desc(self, conn):
        """score 내림차순으로 정렬된다."""
        upsert_post(conn, _make_post(permalink="/r/a", score=50))
        upsert_post(conn, _make_post(permalink="/r/b", score=200))
        upsert_post(conn, _make_post(permalink="/r/c", score=100))

        posts = get_cached_posts(conn, max_age_days=3)
        scores = [p["score"] for p in posts]
        assert scores == [200, 100, 50]

    def test_row_to_dict_conversion(self, conn):
        """DB Row가 올바른 dict 형식으로 변환된다."""
        post = _make_post(
            permalink="/r/convert",
            title="Original Title",
            filter_reason=["키워드: free"],
        )
        post["title_ko"] = "번역된 제목"
        upsert_post(conn, post)

        posts = get_cached_posts(conn, max_age_days=3)
        assert len(posts) == 1
        p = posts[0]

        # title_original → title 매핑 확인
        assert p["title"] == "Original Title"
        assert p["title_ko"] == "번역된 제목"

        # filter_reason JSON → 리스트 변환 확인
        assert isinstance(p["filter_reason"], list)
        assert "키워드: free" in p["filter_reason"]

    def test_boundary_value_at_cutoff(self, conn):
        """정확히 max_age_days 경계에 있는 게시물은 제외된다."""
        # 정확히 3일 전 (경계: cutoff = now - 3*86400)
        exactly_3days = _make_post(
            permalink="/r/boundary",
            created_utc=time.time() - (3 * 86400),
        )
        just_inside = _make_post(
            permalink="/r/inside",
            created_utc=time.time() - (3 * 86400) + 10,  # 경계보다 10초 이내
        )
        upsert_post(conn, exactly_3days)
        upsert_post(conn, just_inside)

        posts = get_cached_posts(conn, max_age_days=3)
        permalinks = [p["permalink"] for p in posts]
        # 경계값(정확히 3일) 게시물은 제외, 3일 미만은 포함
        assert "/r/boundary" not in permalinks
        assert "/r/inside" in permalinks

    def test_empty_db(self, conn):
        """DB가 비어있으면 빈 리스트 반환."""
        posts = get_cached_posts(conn)
        assert posts == []


# ══════════════════════════════════════════════════════
# get_cached_permalinks 테스트
# ══════════════════════════════════════════════════════
class TestGetCachedPermalinks:
    """캐시된 permalink 조회 테스트."""

    def test_returns_all_permalinks(self, conn):
        """모든 게시물의 permalink 집합을 반환한다."""
        for i in range(3):
            upsert_post(conn, _make_post(permalink=f"/r/test/{i}"))

        links = get_cached_permalinks(conn)
        assert len(links) == 3
        assert "/r/test/0" in links
        assert "/r/test/2" in links

    def test_empty_db(self, conn):
        """DB가 비어있으면 빈 집합 반환."""
        assert get_cached_permalinks(conn) == set()


# ══════════════════════════════════════════════════════
# update_selftext_ko 테스트
# ══════════════════════════════════════════════════════
class TestUpdateSelftextKo:
    """본문 번역 결과 DB 저장 테스트."""

    def test_updates_selftext_ko(self, conn):
        """번역된 본문이 DB에 저장된다."""
        upsert_post(conn, _make_post(permalink="/r/body"))
        update_selftext_ko(conn, "/r/body", "번역된 본문 텍스트")

        posts = get_cached_posts(conn, max_age_days=3)
        found = [p for p in posts if p["permalink"] == "/r/body"]
        assert len(found) == 1
        assert found[0]["selftext_ko"] == "번역된 본문 텍스트"

    def test_nonexistent_permalink(self, conn):
        """존재하지 않는 permalink에 대해 에러 없이 처리된다."""
        update_selftext_ko(conn, "/r/nonexistent", "번역")
        # 에러 없이 완료되면 통과

    def test_preserves_other_fields(self, conn):
        """selftext_ko 업데이트 시 다른 필드는 변경되지 않는다."""
        post = _make_post(permalink="/r/preserve", score=999)
        upsert_post(conn, post)
        update_selftext_ko(conn, "/r/preserve", "새 번역")

        posts = get_cached_posts(conn, max_age_days=3)
        found = [p for p in posts if p["permalink"] == "/r/preserve"]
        assert found[0]["score"] == 999


# ══════════════════════════════════════════════════════
# mark_as_read / is_read 테스트
# ══════════════════════════════════════════════════════
class TestReadStatus:
    """읽음 상태 관리 테스트."""

    def test_new_post_is_unread(self, conn):
        """새 게시물의 기본 상태는 '읽지 않음'."""
        upsert_post(conn, _make_post(permalink="/r/unread"))
        assert is_read(conn, "/r/unread") is False

    def test_mark_as_read(self, conn):
        """읽음 처리 후 is_read가 True."""
        upsert_post(conn, _make_post(permalink="/r/toread"))
        mark_as_read(conn, "/r/toread")
        assert is_read(conn, "/r/toread") is True

    def test_is_read_nonexistent(self, conn):
        """존재하지 않는 permalink은 False 반환."""
        assert is_read(conn, "/r/nonexistent") is False

    def test_mark_read_idempotent(self, conn):
        """이미 읽은 게시물을 다시 읽음 처리해도 에러 없음."""
        upsert_post(conn, _make_post(permalink="/r/twice"))
        mark_as_read(conn, "/r/twice")
        mark_as_read(conn, "/r/twice")
        assert is_read(conn, "/r/twice") is True


# ══════════════════════════════════════════════════════
# cleanup_old_posts 테스트
# ══════════════════════════════════════════════════════
class TestCleanupOldPosts:
    """오래된 게시물 자동 정리 테스트."""

    def test_deletes_old_posts(self, conn):
        """지정 일수보다 오래된 게시물을 삭제한다."""
        old = _make_post(permalink="/r/old", created_utc=time.time() - (20 * 86400))
        recent = _make_post(permalink="/r/recent", created_utc=time.time() - 3600)
        upsert_post(conn, old)
        upsert_post(conn, recent)

        deleted = cleanup_old_posts(conn, days=14)
        assert deleted == 1

        cursor = conn.execute("SELECT count(*) FROM posts")
        assert cursor.fetchone()[0] == 1

    def test_returns_deleted_count(self, conn):
        """삭제된 행 수를 반환한다."""
        for i in range(3):
            upsert_post(conn, _make_post(
                permalink=f"/r/old/{i}",
                created_utc=time.time() - (30 * 86400),
            ))

        deleted = cleanup_old_posts(conn, days=14)
        assert deleted == 3

    def test_no_old_posts(self, conn):
        """오래된 게시물이 없으면 0 반환."""
        upsert_post(conn, _make_post(created_utc=time.time() - 3600))
        deleted = cleanup_old_posts(conn, days=14)
        assert deleted == 0

    def test_empty_db(self, conn):
        """빈 DB에서도 에러 없이 0 반환."""
        deleted = cleanup_old_posts(conn)
        assert deleted == 0


# ══════════════════════════════════════════════════════
# _row_to_dict 테스트
# ══════════════════════════════════════════════════════
class TestRowToDict:
    """sqlite3.Row → dict 변환 테스트."""

    def test_filter_reason_json_parsing(self, conn):
        """JSON 문자열 filter_reason이 리스트로 복원된다."""
        post = _make_post(filter_reason=["키워드: free", "LLM: 8점"])
        upsert_post(conn, post)

        cursor = conn.execute("SELECT * FROM posts")
        row = cursor.fetchone()
        d = _row_to_dict(row)
        assert isinstance(d["filter_reason"], list)
        assert len(d["filter_reason"]) == 2

    def test_null_filter_reason(self, conn):
        """filter_reason이 NULL이면 빈 리스트로 변환."""
        post = _make_post(filter_reason=None)
        # filter_reason=None → upsert에서 json.dumps 시 'null' 문자열
        # 직접 NULL 삽입 테스트
        conn.execute("""
            INSERT INTO posts (permalink, subreddit, title_original, score, created_utc, filter_reason)
            VALUES (?, ?, ?, ?, ?, NULL)
        """, ("/r/null_fr", "Steam", "Test", 100, time.time()))
        conn.commit()

        cursor = conn.execute("SELECT * FROM posts WHERE permalink = ?", ("/r/null_fr",))
        row = cursor.fetchone()
        d = _row_to_dict(row)
        assert d["filter_reason"] == []

    def test_is_read_bool_conversion(self, conn):
        """is_read가 int에서 bool로 변환된다."""
        upsert_post(conn, _make_post(permalink="/r/booltest"))

        cursor = conn.execute("SELECT * FROM posts WHERE permalink = ?", ("/r/booltest",))
        row = cursor.fetchone()
        d = _row_to_dict(row)
        assert isinstance(d["is_read"], bool)
        assert d["is_read"] is False

    def test_llm_useful_bool_conversion(self, conn):
        """llm_useful이 bool로 변환된다."""
        post = _make_post(permalink="/r/llm", llm_useful=True)
        upsert_post(conn, post)

        cursor = conn.execute("SELECT * FROM posts WHERE permalink = ?", ("/r/llm",))
        row = cursor.fetchone()
        d = _row_to_dict(row)
        assert d["llm_useful"] is True

    def test_llm_useful_null(self, conn):
        """llm_useful이 NULL이면 None으로 반환된다."""
        post = _make_post(permalink="/r/no_llm")
        # llm_useful 기본값은 None (LLM 미실행)
        upsert_post(conn, post)

        cursor = conn.execute("SELECT * FROM posts WHERE permalink = ?", ("/r/no_llm",))
        row = cursor.fetchone()
        d = _row_to_dict(row)
        assert d["llm_useful"] is None

    def test_column_name_mapping(self, conn):
        """title_original → title, selftext_original → selftext 매핑."""
        post = _make_post(title="My Title", selftext="My Body")
        upsert_post(conn, post)

        cursor = conn.execute("SELECT * FROM posts")
        row = cursor.fetchone()
        d = _row_to_dict(row)
        assert d["title"] == "My Title"
        assert d["selftext"] == "My Body"
        assert "title_original" not in d
        assert "selftext_original" not in d
