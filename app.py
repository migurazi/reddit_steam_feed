"""
Reddit Steam Feed Reader — Streamlit 웹 UI.

게시물 수집 → 필터링 → 번역 → (선택적) LLM 판별 파이프라인을 실행하고,
Compact(제목 목록) / Normal(펼침) 2단계 보기를 제공한다.
SQLite 캐시로 중복 수집/번역을 방지하고, 읽음 표시를 지원한다.
"""

import logging
import time

import streamlit as st

from log_config import setup_logging

setup_logging()
logger = logging.getLogger(__name__)

from config import load_filters, save_filters, load_settings, save_settings, HAS_LLM_API, HAS_REDDIT_API, APP_VERSION
from reddit_reader import fetch_all
from filter import filter_posts
from translator import translate_titles, translate_body
from llm_judge import judge_posts
from db import (
    get_connection,
    init_db,
    upsert_posts,
    update_llm_results,
    get_cached_posts,
    get_cached_permalinks,
    mark_as_read,
    update_selftext_ko,
    cleanup_old_posts,
)

# ── 페이지 기본 설정 ──────────────────────────────────
st.set_page_config(
    page_title="Steam Feed Reader",
    page_icon="🎮",
    layout="wide",
)


# ── DB 연결 (세션당 한 번) ────────────────────────────
@st.cache_resource
def _get_db():
    """DB 연결을 생성하고 스키마를 초기화한다. 세션당 한 번만 실행."""
    conn = get_connection()
    init_db(conn)
    return conn


# ── 세션 상태 초기화 ──────────────────────────────────
def _init_session():
    """
    Streamlit session_state에 필요한 키를 초기화한다.

    세션이 새로 시작되면(페이지 새로고침 등) DB 캐시에서 게시물을 복원하여
    데이터 손실을 방지한다.
    """
    if "posts" not in st.session_state:
        st.session_state.posts = []
    if "loaded" not in st.session_state:
        st.session_state.loaded = False
    # 세션 시작 시 DB 캐시에서 복원 (빈 상태면서 DB에 데이터가 있는 경우)
    if not st.session_state.posts and not st.session_state.loaded:
        conn = _get_db()
        filters = load_filters()
        max_age = filters.get("max_age_days", 3)
        cached = get_cached_posts(conn, max_age)
        if cached:
            st.session_state.posts = cached
            st.session_state.loaded = True


_init_session()


# ══════════════════════════════════════════════════════
# 데이터 수집 파이프라인
# ══════════════════════════════════════════════════════
def _refresh_feed(filters: dict):
    """
    Reddit에서 게시물을 수집하고 필터링 + 제목 번역을 수행한다.

    캐시된 게시물은 score/댓글만 갱신하고,
    신규 게시물만 번역을 수행한다.
    LLM 판별이 필요하면 pending_llm 플래그를 세팅하고 rerun하여
    피드를 먼저 표시한 후 LLM을 별도로 실행한다 (점진적 로딩).
    """
    conn = _get_db()

    # 14일 이상 된 캐시 정리
    cleanup_old_posts(conn)

    with st.spinner("Reddit에서 게시물을 수집하는 중..."):
        raw_posts = fetch_all(filters)

    with st.spinner("필터링 중..."):
        filtered = filter_posts(raw_posts, filters)

    # 캐시와 비교하여 신규분만 번역
    cached_links = get_cached_permalinks(conn)
    new_posts = [p for p in filtered if p["permalink"] not in cached_links]
    old_posts = [p for p in filtered if p["permalink"] in cached_links]

    with st.spinner("제목을 번역하는 중..."):
        if new_posts:
            new_posts = translate_titles(new_posts)

    # 번역 완료분 + 기존 캐시를 DB에 저장
    if new_posts:
        upsert_posts(conn, new_posts)
    if old_posts:
        upsert_posts(conn, old_posts)

    max_age = filters.get("max_age_days", 3)
    st.session_state.posts = get_cached_posts(conn, max_age)
    st.session_state.loaded = True

    # LLM 판별이 필요하면 신규 게시물을 세션에 저장하고 rerun
    # → 피드가 먼저 표시된 후 _run_llm()에서 판별 수행
    if HAS_LLM_API and new_posts:
        st.session_state.pending_llm = new_posts
        st.rerun()


def _run_llm(filters: dict):
    """
    세션에 대기 중인 신규 게시물에 LLM 판별을 수행한다.

    _refresh_feed()가 rerun한 후 호출되어, 번역된 피드가
    이미 화면에 표시된 상태에서 LLM 결과를 갱신한다.
    """
    new_posts = st.session_state.pop("pending_llm", None)
    if not new_posts:
        return

    conn = _get_db()
    with st.status("LLM 유용성 판별 중...", expanded=True) as status:
        st.write(f"총 {len(new_posts)}개 게시물 평가 중...")
        new_posts = judge_posts(new_posts)
        status.update(label="LLM 판별 완료", state="complete")

    update_llm_results(conn, new_posts)
    max_age = filters.get("max_age_days", 3)
    st.session_state.posts = get_cached_posts(conn, max_age)
    st.rerun()


# ══════════════════════════════════════════════════════
# About 다이얼로그
# ══════════════════════════════════════════════════════
@st.dialog("ℹ️ About")
def _show_about(filters: dict):
    """앱 정보 다이얼로그."""
    st.markdown("### Reddit Steam Feed Reader")
    st.markdown(f"**v{APP_VERSION}**")
    st.markdown("Reddit에서 Steam/게임 관련 유용한 정보를 자동 수집하고, 한국어로 번역하여 보여주는 앱.")

    st.markdown("---")
    st.markdown("**📦 기술 스택**")
    st.markdown("Python · Streamlit · Google Translate · SQLite")
    if HAS_LLM_API:
        st.markdown("· Claude Haiku (활성)")

    st.markdown("---")
    st.markdown("**🔗 데이터 소스 (활성 서브레딧)**")
    active_subs = [s["name"] for s in filters.get("subreddits", []) if s.get("enabled", True)]
    st.markdown(" · ".join([f"r/{s}" for s in active_subs]))

    st.markdown("---")
    st.markdown("**⚙️ 현재 설정**")
    st.markdown(f"- Reddit API: **{'PRAW' if HAS_REDDIT_API else 'JSON (키 없음)'}**")
    st.markdown(f"- LLM: **{'활성 (Haiku)' if HAS_LLM_API else '비활성'}**")


# ══════════════════════════════════════════════════════
# 필터 설정 패널
# ══════════════════════════════════════════════════════
def _render_filter_panel(filters: dict) -> dict:
    """필터 설정 패널을 렌더링하고, 변경 시 즉시 저장한다."""
    # 접힌 상태 요약 문자열
    n_subs = sum(1 for s in filters.get("subreddits", []) if s.get("enabled", True))
    n_kw = len(filters.get("keywords", {}).get("priority", []))
    min_score = filters.get("score", {}).get("min_score", 50)
    max_age = filters.get("max_age_days", 3)
    label = f"⚙️ 필터 설정 — 서브레딧 {n_subs}개 | 키워드 {n_kw}개 | 최소 점수 {min_score} | 최근 {max_age}일"

    with st.expander(label, expanded=False):
        changed = False

        # ── 서브레딧 토글 ─────────────────────────────
        st.markdown("**서브레딧**")
        for i, sub in enumerate(filters.get("subreddits", [])):
            new_val = st.checkbox(
                f"r/{sub['name']}", value=sub.get("enabled", True),
                key=f"sub_{sub['name']}"
            )
            if new_val != sub.get("enabled", True):
                filters["subreddits"][i]["enabled"] = new_val
                changed = True

        # 서브레딧 추가
        new_sub = st.text_input("서브레딧 추가", key="add_sub", placeholder="예: SteamDeck")
        if new_sub:
            # 중복 체크
            existing = [s["name"].lower() for s in filters.get("subreddits", [])]
            if new_sub.lower() not in existing:
                filters.setdefault("subreddits", []).append({
                    "name": new_sub, "sort": "hot", "limit": 25, "enabled": True
                })
                changed = True

        st.markdown("---")

        # ── 우선 키워드 ──────────────────────────────
        st.markdown("**우선 키워드** (포함 시 점수 기준 낮춤)")
        current_priority = filters.get("keywords", {}).get("priority", [])
        new_priority = st.multiselect(
            "우선 키워드 목록", options=current_priority, default=current_priority,
            key="kw_priority", label_visibility="collapsed"
        )
        if set(new_priority) != set(current_priority):
            filters.setdefault("keywords", {})["priority"] = new_priority
            changed = True

        new_kw = st.text_input("키워드 추가", key="add_kw_priority", placeholder="예: bundle")
        if new_kw and new_kw not in new_priority:
            filters.setdefault("keywords", {}).setdefault("priority", []).append(new_kw)
            changed = True

        st.markdown("---")

        # ── 제외 키워드 ──────────────────────────────
        st.markdown("**제외 키워드** (포함 시 제외)")
        current_exclude = filters.get("keywords", {}).get("exclude", [])
        new_exclude = st.multiselect(
            "제외 키워드 목록", options=current_exclude, default=current_exclude,
            key="kw_exclude", label_visibility="collapsed"
        )
        if set(new_exclude) != set(current_exclude):
            filters.setdefault("keywords", {})["exclude"] = new_exclude
            changed = True

        new_ex = st.text_input("제외 키워드 추가", key="add_kw_exclude", placeholder="예: cosplay")
        if new_ex and new_ex not in new_exclude:
            filters.setdefault("keywords", {}).setdefault("exclude", []).append(new_ex)
            changed = True

        st.markdown("---")

        # ── 우선 flair ───────────────────────────────
        st.markdown("**우선 flair** (매칭 시 점수 기준 낮춤)")
        current_flair_priority = filters.get("flairs", {}).get("priority", [])
        new_flair_priority = st.multiselect(
            "우선 flair 목록", options=current_flair_priority, default=current_flair_priority,
            key="flair_priority", label_visibility="collapsed"
        )
        if set(new_flair_priority) != set(current_flair_priority):
            filters.setdefault("flairs", {})["priority"] = new_flair_priority
            changed = True

        new_flair = st.text_input("우선 flair 추가", key="add_flair_priority", placeholder="예: News")
        if new_flair and new_flair not in new_flair_priority:
            filters.setdefault("flairs", {}).setdefault("priority", []).append(new_flair)
            changed = True

        st.markdown("---")

        # ── 제외 flair ───────────────────────────────
        st.markdown("**제외 flair** (매칭 시 제외)")
        current_flair_exclude = filters.get("flairs", {}).get("exclude", [])
        new_flair_exclude = st.multiselect(
            "제외 flair 목록", options=current_flair_exclude, default=current_flair_exclude,
            key="flair_exclude", label_visibility="collapsed"
        )
        if set(new_flair_exclude) != set(current_flair_exclude):
            filters.setdefault("flairs", {})["exclude"] = new_flair_exclude
            changed = True

        new_flair_ex = st.text_input("제외 flair 추가", key="add_flair_exclude", placeholder="예: Meme")
        if new_flair_ex and new_flair_ex not in new_flair_exclude:
            filters.setdefault("flairs", {}).setdefault("exclude", []).append(new_flair_ex)
            changed = True

        st.markdown("---")

        # ── 점수 기준 ────────────────────────────────
        st.markdown("**점수 기준**")
        score_conf = filters.setdefault("score", {})

        new_min = st.slider("최소 점수", 0, 500, score_conf.get("min_score", 50), key="min_score")
        if new_min != score_conf.get("min_score", 50):
            score_conf["min_score"] = new_min
            changed = True

        new_kw_min = st.slider("키워드 매칭 시 최소 점수", 0, 100, score_conf.get("min_score_with_keyword", 10), key="min_kw_score")
        if new_kw_min != score_conf.get("min_score_with_keyword", 10):
            score_conf["min_score_with_keyword"] = new_kw_min
            changed = True

        new_ratio = st.slider("최소 upvote 비율", 0.0, 1.0, score_conf.get("min_upvote_ratio", 0.75), step=0.05, key="min_ratio")
        if new_ratio != score_conf.get("min_upvote_ratio", 0.75):
            score_conf["min_upvote_ratio"] = new_ratio
            changed = True

        st.markdown("---")

        # ── 최근 게시물 기간 ─────────────────────────
        st.markdown("**최근 게시물**")
        new_age = st.slider("최근 N일", 1, 30, filters.get("max_age_days", 3), key="max_age")
        if new_age != filters.get("max_age_days", 3):
            filters["max_age_days"] = new_age
            changed = True

        # 변경 사항 즉시 저장
        if changed:
            save_filters(filters)

    return filters


# ══════════════════════════════════════════════════════
# 게시물 렌더링
# ══════════════════════════════════════════════════════
def _format_time_ago(created_utc: float) -> str:
    """게시 시간을 '~N시간 전' 형태로 변환."""
    if not created_utc:
        return ""
    diff = time.time() - created_utc
    if diff < 0:
        return "방금"
    if diff < 3600:
        return f"~{int(diff / 60)}분 전"
    elif diff < 86400:
        return f"~{int(diff / 3600)}시간 전"
    else:
        return f"~{int(diff / 86400)}일 전"


# ── 카테고리 라벨 → 내부 이름 매핑 ──────────────────────
CATEGORY_LABEL_MAP = {
    "🆓무료": "무료", "💰할인": "할인", "📢업데이트": "업데이트",
    "🔒보안": "보안", "💡팁": "팁", "🎮기타": "기타",
}


def _render_posts(posts: list[dict], sort_by: str, category_filter: str, hide_read: bool = False):
    """게시물 목록을 Compact/Normal 방식으로 렌더링한다."""
    conn = _get_db()

    # ── 정렬 ──────────────────────────────────────────
    if sort_by == "최신순":
        posts = sorted(posts, key=lambda p: p.get("created_utc", 0), reverse=True)
    elif sort_by == "LLM 추천순" and HAS_LLM_API:
        posts = sorted(posts, key=lambda p: p.get("llm_score") or 0, reverse=True)
    else:  # 점수순 (기본)
        posts = sorted(posts, key=lambda p: p.get("score", 0), reverse=True)

    # ── 카테고리 필터 ─────────────────────────────────
    if category_filter != "전체":
        cat_name = CATEGORY_LABEL_MAP.get(category_filter, "")
        posts = [p for p in posts if p.get("category") == cat_name]

    # ── 읽음 제외 ────────────────────────────────────
    if hide_read:
        posts = [p for p in posts if not p.get("is_read", False)]

    if not posts:
        st.info("필터 조건을 만족하는 게시물이 없습니다.")
        return

    st.markdown(f"**{len(posts)}개 게시물**")

    # ── 각 게시물을 expander로 렌더링 ─────────────────
    for post in posts:
        _render_post(post, conn)


@st.fragment
def _render_post(post: dict, conn) -> None:
    """개별 게시물을 렌더링한다. fragment로 감싸서 위젯 변경 시 이 부분만 rerun."""
    emoji = post.get("category_emoji", "🎮")
    title_ko = post.get("title_ko") or post.get("title", "")
    time_ago = _format_time_ago(post.get("created_utc", 0))
    is_post_read = post.get("is_read", False)

    # Compact: expander 제목
    read_mark = "~~" if is_post_read else ""
    expander_label = f"{emoji} {read_mark}{title_ko}{read_mark}　　↑{post.get('score', 0)}  r/{post.get('subreddit', '')}"

    with st.expander(expander_label, expanded=False):

        # ── Normal: 펼쳤을 때 상세 정보 ───────────

        # LLM 요약이 있으면 상단에 표시
        summary = post.get("summary_ko")
        if summary:
            st.info(f"📋 **AI 요약**: {summary}")

        # 원문 토글 (번역 결과가 원문과 같으면 버튼 숨김)
        title_same = (title_ko.strip() == post.get("title", "").strip())
        show_original = False
        if not title_same:
            show_original = st.toggle("원문 보기", key=f"orig_{post.get('permalink', '')}", value=False)
            if show_original:
                st.caption(f"↳ {post.get('title', '')}")

        # 링크 게시물: 외부 URL 표시 (이미지/동영상/링크)
        post_url = post.get("url", "")
        is_self = post.get("is_self", True)
        if not is_self and post_url:
            # 이미지 URL이면 이미지로 표시
            if any(post_url.lower().endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".gif", ".webp")):
                img_col, _ = st.columns(2)
                img_col.image(post_url)
            # Reddit 갤러리/동영상 등은 링크로 표시
            else:
                st.markdown(f"🔗 **링크**: {post_url}")

        # 본문 (번역은 펼칠 때만 지연 호출, 결과를 DB에 캐시)
        selftext = post.get("selftext", "")
        if selftext:
            selftext_ko = post.get("selftext_ko")
            translation_failed = False
            if not selftext_ko:
                try:
                    translate_body(post)
                    selftext_ko = post.get("selftext_ko", "")
                except Exception:
                    logger.exception("본문 번역 실패: %s", post.get("permalink", ""))
                    translation_failed = True
                # 번역 성공 시 DB에 캐시
                if not translation_failed and selftext_ko:
                    plink = post.get("permalink", "")
                    if plink:
                        update_selftext_ko(conn, plink, selftext_ko)

            if translation_failed:
                st.warning("⚠️ 본문 번역 실패 — 원문을 표시합니다")
                st.text(selftext[:2000])
            else:
                st.markdown(selftext_ko[:2000])
                # 원문 보기 활성 시 본문 원문도 표시
                if show_original:
                    st.markdown("---")
                    st.markdown("**원문**")
                    st.text(selftext[:2000])

        # 메타 정보
        meta_parts = [
            f"↑ {post.get('score', 0)}",
            f"💬 {post.get('num_comments', 0)}",
            f"r/{post.get('subreddit', '')}",
            time_ago,
        ]
        # LLM 점수가 있으면 메타에 표시
        llm_score = post.get("llm_score")
        if llm_score is not None:
            meta_parts.append(f"🤖 LLM: {llm_score}점")

        st.caption(" | ".join(meta_parts))
        col_link, col_read = st.columns([4, 1])
        with col_link:
            st.markdown(f"[🔗 Reddit에서 보기]({post.get('permalink', '')})")
        with col_read:
            permalink = post.get("permalink", "")
            read_checked = st.checkbox(
                "읽음", value=is_post_read,
                key=f"read_{permalink}",
            )
            if read_checked and not is_post_read:
                mark_as_read(conn, permalink)
                post["is_read"] = True
                # "읽음 제외" 활성 시 전체 rerun하여 목록에서 제거
                if st.session_state.get("hide_read", False):
                    st.rerun()

        # 필터 매칭 태그
        reasons = post.get("filter_reason", [])
        if reasons:
            tags = " ".join(
                f'<span style="background:#2563eb;color:#fff;padding:2px 8px;border-radius:10px;font-size:0.8em;">{r}</span>'
                for r in reasons
            )
            st.markdown(f"매칭: {tags}", unsafe_allow_html=True)


# ══════════════════════════════════════════════════════
# 메인
# ══════════════════════════════════════════════════════
def main():
    """앱 메인 함수."""
    filters = load_filters()
    settings = load_settings()

    # ── 상단 컨트롤 ───────────────────────────────────
    col1, col2, col3, col4, col5 = st.columns([2, 3, 3, 2, 1])

    with col1:
        refresh = st.button("🔄 새로고침")

    with col2:
        sort_options = ["점수순", "최신순"]
        if HAS_LLM_API:
            sort_options.append("LLM 추천순")
        saved_sort = settings.get("sort_by", "점수순")
        sort_index = sort_options.index(saved_sort) if saved_sort in sort_options else 0
        sort_by = st.selectbox("정렬", sort_options, index=sort_index, label_visibility="collapsed", key="sort_by")

    with col3:
        categories = ["전체", "🆓무료", "💰할인", "📢업데이트", "🔒보안", "💡팁", "🎮기타"]
        saved_cat = settings.get("category_filter", "전체")
        cat_index = categories.index(saved_cat) if saved_cat in categories else 0
        category_filter = st.selectbox("카테고리", categories, index=cat_index, label_visibility="collapsed", key="category_filter")

    with col4:
        hide_read = st.toggle("읽음 제외", value=settings.get("hide_read", False), key="hide_read")

    with col5:
        if st.button("ℹ️"):
            _show_about(filters)

    # ── 상단 컨트롤 변경 시 settings.json에 저장 ─────────
    if (sort_by != settings.get("sort_by") or
            category_filter != settings.get("category_filter") or
            hide_read != settings.get("hide_read")):
        settings["sort_by"] = sort_by
        settings["category_filter"] = category_filter
        settings["hide_read"] = hide_read
        save_settings(settings)

    # ── 필터 설정 패널 ────────────────────────────────
    filters = _render_filter_panel(filters)

    # ── 새로고침 또는 첫 로딩 ─────────────────────────
    if refresh or not st.session_state.loaded:
        _refresh_feed(filters)

    # ── 게시물 렌더링 (번역된 피드를 먼저 표시) ───────────
    if st.session_state.posts:
        _render_posts(st.session_state.posts, sort_by, category_filter, hide_read)
    elif st.session_state.loaded:
        st.info("게시물이 없습니다. 필터 설정을 확인하세요.")

    # ── LLM 판별 (점진적 로딩: 피드 표시 후 실행) ────────
    if "pending_llm" in st.session_state:
        _run_llm(filters)


if __name__ == "__main__":
    main()
