"""
Reddit Steam Feed Reader — Streamlit 웹 UI.

게시물 수집 → 필터링 → 번역 파이프라인을 실행하고,
Compact(제목 목록) / Normal(펼침) 2단계 보기를 제공한다.
"""

import time

import streamlit as st

from config import load_filters, save_filters, HAS_LLM_API, HAS_REDDIT_API
from reddit_reader import fetch_all
from filter import filter_posts
from translator import translate_titles, translate_body

# ── 페이지 기본 설정 ──────────────────────────────────
st.set_page_config(
    page_title="Steam Feed Reader",
    page_icon="🎮",
    layout="wide",
)


# ── 세션 상태 초기화 ──────────────────────────────────
def _init_session():
    """Streamlit session_state에 필요한 키를 초기화한다."""
    if "posts" not in st.session_state:
        st.session_state.posts = []
    if "loaded" not in st.session_state:
        st.session_state.loaded = False


_init_session()



# ══════════════════════════════════════════════════════
# 데이터 수집 파이프라인
# ══════════════════════════════════════════════════════
def _refresh_feed(filters: dict):
    """Reddit에서 게시물을 수집하고 필터링 + 제목 번역한다."""
    with st.spinner("Reddit에서 게시물을 수집하는 중..."):
        raw_posts = fetch_all(filters)

    with st.spinner("필터링 중..."):
        filtered = filter_posts(raw_posts, filters)

    with st.spinner("제목을 번역하는 중..."):
        translated = translate_titles(filtered)

    st.session_state.posts = translated
    st.session_state.loaded = True


# ══════════════════════════════════════════════════════
# About 다이얼로그
# ══════════════════════════════════════════════════════
@st.dialog("ℹ️ About")
def _show_about(filters: dict):
    """앱 정보 다이얼로그."""
    st.markdown("### Reddit Steam Feed Reader")
    st.markdown("**v1.0.0**")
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
    diff = time.time() - created_utc
    if diff < 3600:
        return f"~{int(diff / 60)}분 전"
    elif diff < 86400:
        return f"~{int(diff / 3600)}시간 전"
    else:
        return f"~{int(diff / 86400)}일 전"


def _render_posts(posts: list[dict], sort_by: str, category_filter: str):
    """게시물 목록을 Compact/Normal 방식으로 렌더링한다."""
    # ── 정렬 ──────────────────────────────────────────
    if sort_by == "최신순":
        posts = sorted(posts, key=lambda p: p["created_utc"], reverse=True)
    else:  # 점수순 (기본)
        posts = sorted(posts, key=lambda p: p["score"], reverse=True)

    # ── 카테고리 필터 ─────────────────────────────────
    # 이모지→카테고리명 매핑 (lstrip은 문자 단위라 위험하므로 dict 사용)
    CATEGORY_LABEL_MAP = {
        "🆓무료": "무료", "💰할인": "할인", "📢업데이트": "업데이트",
        "🔒보안": "보안", "💡팁": "팁",
    }
    if category_filter != "전체":
        cat_name = CATEGORY_LABEL_MAP.get(category_filter, "")
        posts = [p for p in posts if p.get("category") == cat_name]

    if not posts:
        st.info("필터 조건을 만족하는 게시물이 없습니다.")
        return

    st.markdown(f"**{len(posts)}개 게시물**")

    # ── 각 게시물을 expander로 렌더링 ─────────────────
    for post in posts:
        emoji = post.get("category_emoji", "🎮")
        title_ko = post.get("title_ko", post["title"])
        time_ago = _format_time_ago(post["created_utc"])

        # Compact: expander 제목에 핵심 정보 표시
        expander_label = f"{emoji} {title_ko}　　↑{post['score']}  r/{post['subreddit']}"

        with st.expander(expander_label, expanded=False):
            # ── Normal: 펼쳤을 때 상세 정보 ───────────

            # 원문 토글 (번역 결과가 원문과 같으면 버튼 숨김)
            title_same = (title_ko.strip() == post["title"].strip())
            show_original = False
            if not title_same:
                show_original = st.toggle("원문 보기", key=f"orig_{post['permalink']}", value=False)
                if show_original:
                    st.caption(f"↳ {post['title']}")

            # 본문 (번역은 펼칠 때만 지연 호출)
            selftext = post.get("selftext", "")
            if selftext:
                if "selftext_ko" not in post:
                    translate_body(post)

                selftext_ko = post.get("selftext_ko", selftext)
                st.markdown(selftext_ko[:2000])

                # 원문 보기 활성 시 본문 원문도 표시
                if show_original:
                    st.markdown("---")
                    st.markdown("**원문**")
                    st.text(selftext[:2000])

            # 메타 정보
            st.caption(
                f"↑ {post['score']} | 💬 {post['num_comments']} | "
                f"r/{post['subreddit']} | {time_ago}"
            )
            st.markdown(f"[🔗 Reddit에서 보기]({post['permalink']})")

            # 필터 매칭 태그
            reasons = post.get("filter_reason", [])
            if reasons:
                tags = " ".join([f"`{r}`" for r in reasons])
                st.caption(f"매칭: {tags}")


# ══════════════════════════════════════════════════════
# 메인
# ══════════════════════════════════════════════════════
def main():
    """앱 메인 함수."""
    filters = load_filters()

    # ── 상단 컨트롤 ───────────────────────────────────
    # 테마 전환은 Streamlit 내장 메뉴(⋮ → Settings → Theme) 사용
    col1, col2, col3, col4 = st.columns([2, 3, 3, 1])

    with col1:
        refresh = st.button("🔄 새로고침")

    with col2:
        sort_by = st.selectbox("정렬", ["점수순", "최신순"], label_visibility="collapsed")

    with col3:
        categories = ["전체", "🆓무료", "💰할인", "📢업데이트", "🔒보안", "💡팁"]
        category_filter = st.selectbox("카테고리", categories, label_visibility="collapsed")

    with col4:
        if st.button("ℹ️"):
            _show_about(filters)

    # ── 필터 설정 패널 ────────────────────────────────
    filters = _render_filter_panel(filters)

    # ── 새로고침 또는 첫 로딩 ─────────────────────────
    if refresh or not st.session_state.loaded:
        _refresh_feed(filters)

    # ── 게시물 렌더링 ─────────────────────────────────
    if st.session_state.posts:
        _render_posts(st.session_state.posts, sort_by, category_filter)
    elif st.session_state.loaded:
        st.info("게시물이 없습니다. 필터 설정을 확인하세요.")


if __name__ == "__main__":
    main()
