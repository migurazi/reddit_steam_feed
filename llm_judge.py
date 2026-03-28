"""
LLM 유용성 판별 모듈.

Claude Haiku API를 사용하여 Reddit 게시물의 유용성을 평가한다.
배치 처리(5개씩)로 API 호출 횟수를 최소화하며,
배치 실패 시 건별 재시도를 수행한다.

API 키가 없으면 이 모듈의 함수는 게시물을 변경 없이 반환한다.
"""

import logging

from config import HAS_LLM_API, ANTHROPIC_API_KEY
from prompts import (
    SYSTEM_PROMPT,
    build_single_prompt,
    build_batch_prompt,
    parse_single_response,
    parse_batch_response,
)

logger = logging.getLogger(__name__)

# ── 상수 ────────────────────────────────────────────────
# 배치 크기: 한 번의 API 호출로 평가할 게시물 수.
# 너무 크면 응답 파싱 실패 확률이 올라가고, 너무 작으면 비용이 증가한다.
BATCH_SIZE = 5

# 사용할 Claude 모델. Haiku는 빠르고 저렴하여 대량 평가에 적합하다.
MODEL = "claude-haiku-4-5-20251001"

# API 호출 시 최대 토큰 수. 배치 5개 기준 약 1000토큰이면 충분하다.
MAX_TOKENS_SINGLE = 300
MAX_TOKENS_BATCH = 1500

# LLM 카테고리 → filter.py 카테고리 매핑.
# LLM은 "무료게임"으로 응답하지만 filter.py는 "무료"를 사용한다.
LLM_CATEGORY_MAP = {
    "무료게임": "무료",
    "할인": "할인",
    "업데이트": "업데이트",
    "보안": "보안",
    "팁": "팁",
    "기타": "기타",
}

# filter.py 카테고리 → 이모지 매핑 (LLM 결과에 이모지를 부여하기 위해)
CATEGORY_EMOJI = {
    "무료": "🆓",
    "할인": "💰",
    "업데이트": "📢",
    "보안": "🔒",
    "팁": "💡",
    "기타": "🎮",
}


_cached_client = None


def _get_client():
    """
    Anthropic API 클라이언트를 반환한다 (싱글턴 캐싱).

    첫 호출에서 클라이언트를 생성하고 이후 호출에서는 캐시된 인스턴스를 재사용한다.
    anthropic 패키지가 설치되지 않았거나 API 키가 없으면 None 반환.
    """
    global _cached_client
    if _cached_client is not None:
        return _cached_client
    if not HAS_LLM_API:
        return None
    try:
        import anthropic
        _cached_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        return _cached_client
    except ImportError:
        return None


def _call_api(client, user_message: str, max_tokens: int) -> str | None:
    """
    Claude API를 호출하여 응답 텍스트를 반환한다.

    Args:
        client: Anthropic 클라이언트 인스턴스
        user_message: 사용자 메시지 (프롬프트)
        max_tokens: 최대 응답 토큰 수

    Returns:
        응답 텍스트, 실패 시 None
    """
    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )
        # 응답에서 텍스트 블록 추출
        if response.content and len(response.content) > 0:
            return response.content[0].text
        return None
    except Exception:
        logger.exception("Claude API 호출 실패")
        return None


def _apply_result(post: dict, result: dict) -> dict:
    """
    LLM 평가 결과를 게시물 dict에 적용한다.

    LLM이 판별한 카테고리가 기존 키워드 기반 카테고리를 덮어쓴다.
    filter_reason에 LLM 점수 태그를 추가한다.

    Args:
        post: 게시물 dict
        result: LLM 평가 결과 dict (score, useful, category, summary_ko)

    Returns:
        업데이트된 게시물 dict
    """
    post["llm_score"] = result["score"]
    post["llm_useful"] = result["useful"]
    post["summary_ko"] = result["summary_ko"]

    # LLM 카테고리로 덮어쓰기
    mapped_category = LLM_CATEGORY_MAP.get(result["category"], "기타")
    post["category"] = mapped_category
    post["category_emoji"] = CATEGORY_EMOJI.get(mapped_category, "🎮")

    # filter_reason에 LLM 점수 추가
    reasons = post.get("filter_reason", [])
    reasons.append(f"LLM: {result['score']}점")
    post["filter_reason"] = reasons

    return post


def judge_single(post: dict, client=None) -> dict:
    """
    단일 게시물에 대해 LLM 유용성 평가를 수행한다.

    API 키가 없거나 호출 실패 시 게시물을 변경 없이 반환한다.

    Args:
        post: 게시물 dict
        client: Anthropic 클라이언트 (None이면 자동 생성)

    Returns:
        LLM 결과가 적용된 게시물 dict
    """
    if client is None:
        client = _get_client()
    if client is None:
        return post

    prompt = build_single_prompt(post)
    response_text = _call_api(client, prompt, MAX_TOKENS_SINGLE)
    if response_text is None:
        return post

    result = parse_single_response(response_text)
    if result is None:
        return post

    return _apply_result(post, result)


def judge_batch(posts: list[dict], client=None) -> list[dict]:
    """
    게시물 목록을 배치로 LLM 평가한다.

    BATCH_SIZE(5개)씩 묶어서 한 번에 평가하고,
    배치 내에서 파싱 실패한 게시물은 개별 재시도한다.

    Args:
        posts: 게시물 dict 리스트
        client: Anthropic 클라이언트 (None이면 자동 생성)

    Returns:
        LLM 결과가 적용된 게시물 리스트
    """
    if client is None:
        client = _get_client()
    if client is None:
        return posts

    result_posts = []
    # BATCH_SIZE씩 분할하여 처리
    for start in range(0, len(posts), BATCH_SIZE):
        batch = posts[start: start + BATCH_SIZE]
        batch = _judge_batch_chunk(batch, client)
        result_posts.extend(batch)

    return result_posts


def _judge_batch_chunk(batch: list[dict], client) -> list[dict]:
    """
    단일 배치 청크(최대 BATCH_SIZE개)를 LLM으로 평가한다.

    배치 호출 실패 또는 개별 파싱 실패 시 건별 재시도한다.

    Args:
        batch: 게시물 dict 리스트 (최대 BATCH_SIZE개)
        client: Anthropic 클라이언트

    Returns:
        LLM 결과가 적용된 게시물 리스트
    """
    prompt = build_batch_prompt(batch)
    response_text = _call_api(client, prompt, MAX_TOKENS_BATCH)

    if response_text is None:
        # 배치 전체 실패 → 건별 재시도
        return [judge_single(post, client) for post in batch]

    results = parse_batch_response(response_text, len(batch))

    # 결과 적용 및 실패 건 재시도
    output = []
    for i, post in enumerate(batch):
        if results[i] is not None:
            output.append(_apply_result(post, results[i]))
        else:
            # 개별 파싱 실패 → 건별 재시도
            output.append(judge_single(post, client))
    return output


def judge_posts(posts: list[dict]) -> list[dict]:
    """
    게시물 목록에 LLM 유용성 판별을 수행하는 메인 진입점.

    API 키가 없으면 게시물을 변경 없이 반환한다.
    유용하다고 판별된 게시물만 필터링하여 반환하되,
    유용한 게시물이 하나도 없으면 전체를 반환한다 (빈 피드 방지).

    Args:
        posts: 필터링 + 번역이 완료된 게시물 리스트

    Returns:
        LLM 결과가 적용된 게시물 리스트 (유용한 것 우선)
    """
    if not HAS_LLM_API or not posts:
        return posts

    # 배치 평가 수행
    judged = judge_batch(posts)

    # 유용한 게시물만 필터링
    useful = [p for p in judged if p.get("llm_useful", False)]

    # 유용한 게시물이 없으면 전체 반환 (빈 피드 방지)
    if not useful:
        return judged

    return useful
