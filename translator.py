"""
한국어 번역 모듈.

Google Translate (deep-translator)를 사용하여 제목과 본문을 번역한다.
번역 실패 시 원문을 그대로 반환한다 (fallback).
"""

from deep_translator import GoogleTranslator


# ── 번역기 인스턴스 (재사용) ──────────────────────────
_translator = GoogleTranslator(source="auto", target="ko")

# ── 번역 캐시 (세션 내 중복 방지, 최대 1000건) ──────
_cache: dict[str, str] = {}
_CACHE_MAX_SIZE = 1000


def translate_text(text: str) -> str:
    """
    텍스트를 한국어로 번역한다.

    - 빈 문자열은 그대로 반환
    - 이미 번역한 텍스트는 캐시에서 반환
    - 번역 실패 시 원문 반환 (fallback)
    """
    if not text or not text.strip():
        return text

    # 캐시 히트
    if text in _cache:
        return _cache[text]

    try:
        result = _translator.translate(text)
        # 캐시 크기 초과 시 절반 삭제 (LRU 대신 단순 방식)
        if len(_cache) >= _CACHE_MAX_SIZE:
            keys = list(_cache.keys())
            for k in keys[:len(keys) // 2]:
                del _cache[k]
        _cache[text] = result
        return result
    except Exception:
        # 번역 실패 시 원문 반환
        return text


def translate_title(post: dict) -> dict:
    """
    게시물의 제목을 번역하여 title_ko 필드를 추가한다.

    원문은 title 필드에 그대로 유지된다.
    """
    post["title_ko"] = translate_text(post["title"])
    return post


def translate_body(post: dict) -> dict:
    """
    게시물의 본문을 번역하여 selftext_ko 필드를 추가한다.

    본문이 5000자를 초과하면 첫 5000자만 번역한다 (API 제한 방지).
    이 함수는 사용자가 게시물을 펼칠 때만 호출된다 (지연 번역).
    """
    selftext = post.get("selftext", "")
    if len(selftext) > 5000:
        selftext = selftext[:5000] + "..."
    post["selftext_ko"] = translate_text(selftext)
    return post


def translate_titles(posts: list[dict]) -> list[dict]:
    """게시물 목록의 제목을 일괄 번역한다."""
    return [translate_title(post) for post in posts]
