# Changelog

이 프로젝트의 주요 변경 사항을 기록합니다.

## [1.0.0] - 2026-03-28

### Phase 1: MVP 릴리스

#### 추가
- Reddit 게시물 수집 (공개 JSON API, PRAW 선택적 지원)
- 규칙 기반 필터링 (점수, 키워드, flair, 날짜)
- Google Translate 한국어 번역 (제목 자동, 본문 지연 번역)
- Streamlit 웹 UI
  - Compact(제목 목록) + Normal(개별 펼치기) 2단계 보기
  - 원문 보기 토글
  - 필터 매칭 태그 표시
  - 인라인 필터 설정 패널 (shrink/expand)
  - 카테고리 필터 (무료, 할인, 업데이트, 보안, 팁)
  - 정렬 (점수순, 최신순)
  - About 다이얼로그
- 키워드 기반 카테고리 자동 분류
- API 키 없이 동작하는 구조
- 단위 테스트 32개

#### 기술 스택
- Python 3.12+
- Streamlit, deep-translator, requests, python-dotenv

---

## 예정

### Phase 2: LLM 유용성 판별
- Claude Haiku API로 게시물 유용성 점수 + 카테고리 + 한국어 요약
- LLM 추천순 정렬

### Phase 3: 캐시 & 이력
- SQLite 캐시 (중복 수집 방지)
- 읽음 표시
- 자동 정리 (14일)

### Phase 4: 고도화
- 자동 새로고침
- 텔레그램/카톡 알림
- 추가 데이터 소스
