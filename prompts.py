"""
LLM 프롬프트 템플릿 모듈.

Claude Haiku에 전달할 유용성 평가 프롬프트를 관리한다.
게시물 데이터를 받아 평가 요청 프롬프트를 생성하고,
LLM 응답을 파싱하여 구조화된 결과를 반환한다.
"""

import json

# ── 시스템 프롬프트 ──────────────────────────────────────
# LLM에게 역할과 평가 기준을 지시하는 시스템 메시지.
# 한국어 Steam 사용자 관점에서 유용성을 판별하도록 한다.
SYSTEM_PROMPT = """당신은 Steam/게임 정보 큐레이터입니다.
Reddit 게시물이 한국 Steam 사용자에게 실질적으로 유용한지 평가하세요.

유용한 정보 예시:
- 무료 게임 배포 / 대규모 할인 (70%+)
- Steam 클라이언트 주요 업데이트
- 보안 경고 / 계정 관련 중요 공지
- 유용한 Steam 팁/숨겨진 기능
- 인기 게임의 중요 패치/업데이트

유용하지 않은 예시:
- 밈, 유머, 스크린샷 자랑
- 개인적인 질문/불만
- 소규모 인디 게임 소소한 할인
- 이미 만료된 이벤트

반드시 유효한 JSON만 출력하세요. 다른 텍스트는 포함하지 마세요."""

# ── 단일 게시물 평가 프롬프트 템플릿 ──────────────────────
# format()으로 게시물 데이터를 주입하여 사용한다.
SINGLE_POST_TEMPLATE = """아래 Reddit 게시물을 평가하세요.

서브레딧: {subreddit}
제목: {title}
본문 (첫 500자): {selftext}
점수: {score}
flair: {flair}

응답 형식 (JSON):
{{"score": 1~10, "useful": true/false, "category": "무료게임|할인|업데이트|보안|팁|기타", "summary_ko": "한국어 2~3문장 요약"}}"""

# ── 배치 게시물 평가 프롬프트 템플릿 ──────────────────────
# 여러 게시물을 한 번에 평가하여 API 호출 횟수를 줄인다.
BATCH_POST_TEMPLATE = """아래 {count}개의 Reddit 게시물을 각각 평가하세요.

{posts_text}

각 게시물에 대해 아래 형식의 JSON 배열로 응답하세요. 다른 텍스트는 포함하지 마세요.
[
  {{"id": 0, "score": 1~10, "useful": true/false, "category": "무료게임|할인|업데이트|보안|팁|기타", "summary_ko": "한국어 2~3문장 요약"}},
  ...
]"""


def build_single_prompt(post: dict) -> str:
    """
    단일 게시물에 대한 평가 프롬프트를 생성한다.

    Args:
        post: Reddit 게시물 dict (subreddit, title, selftext, score, flair 필드 필요)

    Returns:
        LLM에 전달할 사용자 메시지 문자열
    """
    # 본문은 500자까지만 포함 (토큰 절약 + 문장 단위 자르기)
    selftext = _truncate_to_sentence(post.get("selftext", ""), 500)
    return SINGLE_POST_TEMPLATE.format(
        subreddit=post.get("subreddit", ""),
        title=post.get("title", ""),
        selftext=selftext if selftext else "(없음)",
        score=post.get("score", 0),
        flair=post.get("flair", ""),
    )


def build_batch_prompt(posts: list[dict]) -> str:
    """
    여러 게시물에 대한 배치 평가 프롬프트를 생성한다.

    각 게시물에 인덱스(id)를 부여하여 응답과 매칭할 수 있게 한다.

    Args:
        posts: Reddit 게시물 dict 리스트

    Returns:
        LLM에 전달할 사용자 메시지 문자열
    """
    parts = []
    for i, post in enumerate(posts):
        selftext = _truncate_to_sentence(post.get("selftext", ""), 500)
        parts.append(
            f"--- 게시물 {i} ---\n"
            f"서브레딧: {post.get('subreddit', '')}\n"
            f"제목: {post.get('title', '')}\n"
            f"본문 (첫 500자): {selftext if selftext else '(없음)'}\n"
            f"점수: {post.get('score', 0)}\n"
            f"flair: {post.get('flair', '')}"
        )
    posts_text = "\n\n".join(parts)
    return BATCH_POST_TEMPLATE.format(count=len(posts), posts_text=posts_text)


def parse_single_response(text: str) -> dict | None:
    """
    LLM의 단일 게시물 평가 응답을 파싱한다.

    Args:
        text: LLM 응답 문자열 (JSON 형식 기대)

    Returns:
        파싱된 평가 결과 dict, 실패 시 None
    """
    try:
        # LLM이 JSON 블록을 ```json ... ``` 으로 감쌀 수 있으므로 추출
        cleaned = _extract_json(text)
        data = json.loads(cleaned)
        return _validate_result(data)
    except (json.JSONDecodeError, ValueError, KeyError):
        return None


def parse_batch_response(text: str, expected_count: int) -> list[dict | None]:
    """
    LLM의 배치 평가 응답을 파싱한다.

    Args:
        text: LLM 응답 문자열 (JSON 배열 형식 기대)
        expected_count: 기대하는 게시물 수

    Returns:
        파싱된 결과 리스트. 파싱 실패한 항목은 None.
    """
    results: list[dict | None] = [None] * expected_count
    try:
        cleaned = _extract_json(text)
        data = json.loads(cleaned)
        if not isinstance(data, list):
            return results
        for item in data:
            idx = item.get("id")
            if idx is not None and 0 <= idx < expected_count:
                validated = _validate_result(item)
                if validated:
                    results[idx] = validated
    except (json.JSONDecodeError, ValueError):
        pass
    return results


def _truncate_to_sentence(text: str, max_len: int) -> str:
    """
    텍스트를 max_len 이내에서 문장 단위로 자른다.

    마지막 마침표/느낌표/물음표 이후로 자른다.
    문장 경계가 없으면 max_len에서 단순 절단한다.
    """
    if len(text) <= max_len:
        return text
    truncated = text[:max_len]
    # 마지막 문장 종결부호 찾기
    for i in range(len(truncated) - 1, -1, -1):
        if truncated[i] in ".!?。":
            return truncated[: i + 1]
    return truncated


def _extract_json(text: str) -> str:
    """
    LLM 응답에서 JSON 부분만 추출한다.

    ```json ... ``` 코드블록이 있으면 내부만 추출하고,
    없으면 첫 번째 '{' 또는 '[' 부터 마지막 '}' 또는 ']' 까지 추출한다.
    """
    # 코드블록 제거
    if "```" in text:
        lines = text.split("```")
        for block in lines:
            stripped = block.strip()
            if stripped.startswith("json"):
                stripped = stripped[4:].strip()
            if stripped.startswith("{") or stripped.startswith("["):
                return stripped

    # 코드블록이 없으면 JSON 경계 찾기
    start = -1
    for i, ch in enumerate(text):
        if ch in "{[":
            start = i
            break
    if start == -1:
        return text

    end = -1
    target = "}" if text[start] == "{" else "]"
    for i in range(len(text) - 1, start - 1, -1):
        if text[i] == target:
            end = i
            break
    if end == -1:
        return text

    return text[start: end + 1]


def _validate_result(data: dict) -> dict | None:
    """
    LLM 평가 결과의 필수 필드를 검증하고 정규화한다.

    score는 1~10 범위로 클램핑하고,
    category는 허용 목록에 없으면 '기타'로 대체한다.
    """
    VALID_CATEGORIES = {"무료게임", "할인", "업데이트", "보안", "팁", "기타"}

    try:
        # LLM이 실수(8.5)나 문자열("8점")을 반환할 수 있으므로 관대하게 파싱
        raw_score = data.get("score", 0)
        try:
            score = int(float(raw_score))
        except (TypeError, ValueError):
            score = 0
        score = max(1, min(10, score))  # 1~10으로 클램핑

        useful = bool(data.get("useful", False))

        category = data.get("category", "기타")
        if category not in VALID_CATEGORIES:
            category = "기타"

        summary_ko = str(data.get("summary_ko", ""))

        return {
            "score": score,
            "useful": useful,
            "category": category,
            "summary_ko": summary_ko,
        }
    except (TypeError, ValueError):
        return None
