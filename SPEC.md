# Reddit Steam 정보 피드 — 작업지시서

## 1. 프로젝트 개요

Reddit에서 Steam/게임 관련 유용한 정보를 수집하고, 필터링 + LLM 판별을 거쳐 한국어로 번역된 피드를 웹 UI로 보여주는 로컬 앱.

### 목표
- 앱 시작 또는 새로고침 시 Reddit에서 최신 게시물을 가져와 필터링
- 한국어 번역이 기본, 원문은 펼쳐서 바로 확인 가능
- 제목 목록 (Compact) + 개별 게시물 펼치기 (Normal) — 2단계 보기
- LLM 없이도 기본 동작 가능 (규칙 필터 + 번역만으로 사용 가능)

### 기술 스택
- **언어**: Python 3.12+
- **Reddit 수집**: 공개 JSON API (API 키 불필요) + 선택적 PRAW (API 키 있을 때)
- **LLM 판별**: Claude API Haiku 모델 (선택적 — 없어도 동작)
- **번역**: Google Translate (무료, 비공식 API — 차단 시 원문 표시로 fallback)
- **UI**: Streamlit (웹 UI)
- **DB**: SQLite (캐시/이력)
- **배포**: 로컬 PC

---

## 2. 아키텍처

```
[사용자: 앱 시작 / 🔄 새로고침]
        │
        ▼
[1단계] Reddit 수집
        │  JSON API (기본) 또는 PRAW (API 키 있을 때)
        │  설정된 서브레딧에서 hot/new 수집 → 최대 100~200개
        ▼
[2단계] 규칙 기반 필터링
        │  filters.json (날짜, upvote, 키워드, flair)
        │  max_age_days 이내 + 점수/키워드 조건 → 약 30~50개로 축소
        ▼
[3단계] 한국어 번역 (Google Translate)
        │  제목만 번역 (본문은 사용자가 펼칠 때 지연 번역)
        │  번역 실패 시 원문 그대로 표시 (fallback)
        │  ※ 여기까지만으로도 UI 표시 가능 (LLM 없이)
        ▼
[4단계] LLM 유용성 판별 + 요약 (선택적)
        │  Claude Haiku — 유용성 점수 + 카테고리 + 한국어 요약
        │  → 약 5~15개 최종 추천
        │  ※ API 키 없으면 이 단계 건너뜀
        ▼
[5단계] UI에 표시
        │  Compact(제목 목록) + 개별 펼치기(Normal) + 원문 토글
        ▼
[사용자가 읽음]
```

### 점진적 로딩 (새로고침 체감 속도)

새로고침 시 전체 파이프라인을 기다리지 않고 단계별로 UI 갱신:

| 단계 | 소요 시간 | UI 동작 |
|------|-----------|---------|
| 수집 + 필터링 | ~5초 | 스피너 표시 |
| 제목 번역 완료 | ~10초 | **피드 목록 먼저 표시** (번역된 제목 + 점수) |
| LLM 판별 완료 | ~30~60초 | 카테고리 배지 + 요약 추가 반영, 추천순 정렬 활성화 |

- 사용자는 제목 번역 완료 시점(~10초)부터 피드를 읽기 시작할 수 있음
- **본문 번역은 지연 처리**: 사용자가 게시물을 펼칠 때만 번역 호출 (불필요한 대량 번역 방지)
- **번역 실패 시**: `⚠️ 번역 실패` 경고 표시 + 원문 표시 (원문 보기 토글은 숨김)

**Streamlit 점진적 로딩 구현 참고**: Streamlit은 기본적으로 동기 실행이므로, Phase 1에서는 단순히 전체 파이프라인 완료 후 표시. Phase 2에서 LLM 추가 시 `st.status` 또는 `st.spinner`로 단계별 진행 상황 표시.

---

## 3. UI 설계

### 보기 방식: Compact + 개별 펼치기 (Normal)

기본은 **제목 한 줄 목록 (Compact)**. 관심 있는 게시물을 **클릭하면 해당 건만 펼쳐서 (Normal)** 본문을 볼 수 있다.

**기본 상태 — Compact (제목 목록)**:
```
🆓 에픽게임즈에서 Havendock 무료 배포 중         ↑612  r/GameDeals
💰 디트로이트: 비컴 휴먼 90% 할인               ↑128  r/steamdeals
📢 Steam 가격 변환 도구 업데이트                  ↑132  r/Steam
🎮 BG3 패치마다 전체 재다운로드가 표준인가요?     ↑765  r/Steam
```

**첫 번째 게시물 클릭 → Normal로 개별 확장**:
```
┌─────────────────────────────────────────────────────┐
│ 🆓 에픽게임즈에서 Havendock 무료 배포 중     [▶ 원문] │
│                                                      │
│   에픽게임즈 스토어에서 Havendock과 Hyper Echelon을     │
│   4월 3일까지 무료로 배포 중. 받으면 영구 소장.         │
│   Havendock은 바다 위에 떠 있는 기지를 건설하는         │
│   콜로니 빌딩 시뮬레이션 게임이고...                    │
│                                                      │
│   ↑ 612 | 💬 63 | r/GameDeals | 1일 전               │
│   🔗 Reddit에서 보기                                  │
│                                                      │
│   매칭: [키워드: free, 100%] [점수 ≥ 50]              │
└─────────────────────────────────────────────────────┘
💰 디트로이트: 비컴 휴먼 90% 할인               ↑128  r/steamdeals
📢 Steam 가격 변환 도구 업데이트                  ↑132  r/Steam
🎮 BG3 패치마다 전체 재다운로드가 표준인가요?     ↑765  r/Steam
```

**Normal 상태에서 [▶ 원문] 클릭 → 원문 펼침**:
```
┌─────────────────────────────────────────────────────┐
│ 🆓 에픽게임즈에서 Havendock 무료 배포 중     [▼ 원문] │
│   ↳ [Epic Games] Havendock & Hyper Echelon           │
│      (100% off / FREE)                               │
│                                                      │
│   에픽게임즈 스토어에서 Havendock과 Hyper Echelon을     │
│   4월 3일까지 무료로 배포 중. 받으면 영구 소장...       │
│                                                      │
│   ─── 원문 ─────────────────────────────────────────  │
│   Epic Games is giving away Havendock and Hyper      │
│   Echelon for free until April 3rd. Havendock is     │
│   a colony-building sim where you build a floating   │
│   base on the ocean...                               │
│                                                      │
│   ↑ 612 | 💬 63 | r/GameDeals | 1일 전               │
│   🔗 Reddit에서 보기                                  │
│                                                      │
│   매칭: [키워드: free, 100%] [점수 ≥ 50]              │
└─────────────────────────────────────────────────────┘
```

### 필터 매칭 표시

Normal(펼침) 상태 하단에, 이 게시물이 **어떤 필터 조건으로 통과했는지** 태그로 표시.

**매칭 태그 유형**:
| 태그 | 의미 | 예시 |
|------|------|------|
| `키워드: ...` | 매칭된 우선 키워드 | `키워드: free, 100%` |
| `flair: ...` | 매칭된 우선 flair | `flair: PSA` |
| `점수 ≥ N` | 최소 점수 기준 통과 | `점수 ≥ 50` |
| `LLM: N점` | LLM 유용성 점수 (Phase 2) | `LLM: 9점` |

- Compact(접힘) 상태에서는 표시 안 함 (공간 절약)
- 사용자가 "왜 이 게시물이 올라왔지?" 확인 → 불필요하면 필터 패널에서 키워드 제거

### 카테고리 이모지 매핑 (키워드 기반, LLM 없을 때)

| 카테고리 | 이모지 | 매칭 키워드/flair |
|----------|--------|-------------------|
| 무료 | 🆓 | free, 무료, 100%, giveaway |
| 할인 | 💰 | sale, 할인, discount, deal, % off |
| 업데이트 | 📢 | update, patch, 업데이트 |
| 보안 | 🔒 | warning, 경고, alert, security |
| 팁 | 💡 | tip, trick, guide, 팁 |
| 기타 | 🎮 | 위 어느 것에도 해당 안 됨 |

- 여러 카테고리에 매칭되면 첫 번째 우선순위 적용 (무료 > 할인 > 업데이트 > 보안 > 팁)
- LLM 활성 시 LLM이 판별한 카테고리로 덮어씀

### 모드별 차이 요약

| 항목 | Compact (기본) | Normal (펼침) |
|------|----------------|---------------|
| 한국어 제목 | O | O |
| 메타 정보 | 점수 + 서브레딧만 | 점수, 댓글, 시간, 서브레딧 |
| 읽음 표시 | ~~취소선~~ | 체크박스 |
| 본문 | X | 본문 전체 (번역, 지연 호출) |
| Reddit 링크 | X | O |
| 원문 토글 | X | [▶ 원문] — 제목 원문 + 본문 원문 |
| 필터 매칭 태그 | X | 어떤 필터로 통과했는지 표시 |

### 동작 흐름

1. 새로고침 → 모든 게시물이 접힌 상태 (Compact) 로 표시
2. 게시물 expander 클릭 → 해당 건만 Normal로 펼침 (본문 번역은 이때 호출)
3. expander 다시 클릭 → 접힘
4. Normal 상태에서 [▶ 원문] → 제목 원문 + 본문 원문 펼침
5. 여러 게시물을 동시에 펼칠 수 있음 (독립 토글)

### 원문 표시 원칙

- **Normal(펼침) 상태에서만** `[▶ 원문]` / `[▼ 원문]` 토글 표시
- **기본 상태**: 접힘 (한국어만)
- **펼침 시**: 제목 원문 + 본문 원문 모두 표시
- **제목 번역이 원문과 동일한 경우**: 원문 토글 버튼 숨김

### 상단 컨트롤

```
[🔄 새로고침]   정렬: [점수순 ▼] [최신순] [LLM 추천순*]   [ℹ️]

카테고리: [전체] [🆓무료] [💰할인] [📢업데이트] [🔒보안] [💡팁] [🎮기타]
  ※ LLM 비활성 시 카테고리는 키워드 기반 자동 분류
  ※ LLM 추천순은 API 키 설정 시에만 활성
```

- Light/Dark 모드: Streamlit 내장 메뉴(⋮ → Settings → Theme)로 전환
- `[ℹ️]`: About 다이얼로그 표시.

### About 다이얼로그

`[ℹ️]` 클릭 시 모달/팝업으로 표시:
```
┌─── ℹ️ About ─────────────────────────────────────────┐
│                                                      │
│   Reddit Steam Feed Reader                           │
│   v1.0.0                                             │
│                                                      │
│   Reddit에서 Steam/게임 관련 유용한 정보를             │
│   자동 수집하고, 한국어로 번역하여 보여주는 앱.         │
│                                                      │
│   📦 기술 스택                                        │
│   Python · Streamlit · Google Translate              │
│   Claude Haiku (선택) · SQLite                        │
│                                                      │
│   🔗 데이터 소스 (활성 서브레딧)                        │
│   r/Steam · r/steamdeals · r/GameDeals               │
│   r/FreeGameFindings                                 │
│   (filters.json에서 동적으로 읽어 표시)                │
│                                                      │
│   ⚙️ 현재 설정                                       │
│   Reddit API: JSON (키 없음) / PRAW (키 있음)         │
│   LLM: 비활성 / 활성 (Haiku)                          │
│                                                      │
│                                     [닫기]            │
└──────────────────────────────────────────────────────┘
```

- 버전, 기술 스택, 데이터 소스, 현재 API 키 상태를 표시
- Streamlit 구현: `st.dialog` (1.35+) 또는 `st.modal`

### 필터 설정 패널 (shrink/expand)

피드 목록 바로 위에 접힌 상태로 위치. 게시물과 같은 펼치기/접기 패턴.

**접힌 상태 (기본)**:
```
[⚙️ 필터 설정]  서브레딧 4개 | 키워드 19개 | 최소 점수 50 | 최근 3일
```
현재 설정 요약을 한 줄로 표시. 클릭하면 펼침.

**펼친 상태**:
```
┌─ ⚙️ 필터 설정 ──────────────────────────────────────┐
│                                                      │
│  서브레딧                                             │
│  [✅ Steam] [✅ steamdeals] [✅ GameDeals]            │
│  [✅ FreeGameFindings]                                │
│  [+ 추가 ________]                                   │
│                                                      │
│  우선 키워드 (포함 시 점수 기준 낮춤)                     │
│  [free ×] [무료 ×] [100% ×] [sale ×] [할인 ×] ...   │
│  [+ 추가 ________]                                   │
│                                                      │
│  제외 키워드 (포함 시 제외)                              │
│  [meme ×] [shitpost ×] [rant ×]                      │
│  [+ 추가 ________]                                   │
│                                                      │
│  점수 기준                                            │
│  최소 점수:        [====●==========] 50               │
│  키워드 매칭 시:   [==●============] 10               │
│  최소 upvote 비율: [=======●=======] 75%              │
│                                                      │
│  최근 게시물                                           │
│  [==●============] 3일                                │
│                                                      │
└──────────────────────────────────────────────────────┘
```

**필터 수정 동작**:
- 키워드/서브레딧 옆 `×` 클릭 → 즉시 삭제 + filters.json 저장
- `[+ 추가]` 입력 후 엔터 → 즉시 추가 + filters.json 저장
- 슬라이더 조정 → 놓는 즉시 저장
- 서브레딧 체크박스 토글 → 즉시 저장
- **모든 변경은 즉시 저장**, 별도 "저장" 버튼 없음
- 패널을 접으면(shrink) 변경사항이 이미 저장된 상태
- 다음 새로고침 시 변경된 필터가 적용됨
- `filters.json`이 없으면 `filters.default.json`에서 복사하여 자동 생성

### Streamlit 구현 참고

| UI 요소 | Streamlit 구현 방식 |
|---------|---------------------|
| 게시물 펼치기/접기 | `st.expander("제목", expanded=False)` — 게시물별. 접기는 사용자가 직접 클릭. |
| 원문 토글 | `st.toggle("원문 보기")` + `st.container` (중첩 expander보다 자연스러움) |
| 카테고리 필터 | `st.multiselect` 또는 `st.pills` |
| 정렬 | `st.selectbox` |
| 필터 설정 패널 | `st.expander("⚙️ 필터 설정")` — 피드 위에 배치 |
| 키워드 태그 | `st.multiselect` (기존 목록 표시 + 삭제) + `st.text_input` (추가) |
| 서브레딧 토글 | `st.checkbox` per subreddit |
| 점수 슬라이더 | `st.slider` |
| 새로고침 | `st.button("🔄")` → `st.rerun()` |
| 로딩 표시 | `st.spinner` (Phase 1), `st.status` (Phase 2 LLM 추가 시) |
| 게시물 렌더링 | `@st.fragment` — 읽음 체크 등 위젯 변경 시 해당 게시물만 rerun (스크롤 유지) |
| 이미지 크기 제한 | `st.columns(2)` — 이미지를 절반 폭 컬럼에 배치 |

---

## 4. 작업 단계

### 선행 조건
- Python 3.12+ 설치 확인
- (선택) Reddit 앱 등록 → client_id/secret 발급 (PRAW 사용 시)
- (선택) Anthropic API 키 발급 (LLM 판별 사용 시)

### Phase 1: 수집 + 필터링 + 번역 + 기본 UI ✅ 완료
> 최소 동작 단위. LLM 없이 앱이 돌아가는 상태.

| # | 작업 | 파일 | 설명 |
|---|------|------|------|
| 1-1 | 프로젝트 초기화 | `pyproject.toml` | 의존성 (requests, streamlit, deep-translator 등) |
| 1-2 | 설정 | `config.py` | .env에서 API 키 로드, 기본값 |
| 1-3 | 필터 설정 | `filters.json` | 사용자 편집 가능한 필터 규칙 |
| 1-4 | Reddit 수집 | `reddit_reader.py` | JSON API 기본, PRAW 선택적 |
| 1-5 | 필터링 엔진 | `filter.py` | filters.json 기반 |
| 1-6 | 번역 | `translator.py` | Google Translate로 제목/본문 번역 |
| 1-7 | Streamlit UI | `app.py` | 새로고침 + Compact/Normal 펼치기 + 원문 토글 + 필터 패널 + About |

**완료 기준**: `streamlit run app.py` → 번역된 피드 목록이 브라우저에 표시됨

### Phase 2: LLM 유용성 판별 ✅ 완료
> 핵심 차별 기능. API 키가 있을 때만 활성화.

| # | 작업 | 파일 | 설명 |
|---|------|------|------|
| 2-1 | LLM 판별 모듈 | `llm_judge.py` | Claude Haiku API 호출 |
| 2-2 | 프롬프트 | `prompts.py` | 유용성 평가 + 카테고리 + 한국어 요약 |
| 2-3 | 배치 처리 | `llm_judge.py` | 5개씩 묶어서 한 번에 판별. 실패 시 건별 재시도. |
| 2-4 | UI 연동 | `app.py` | LLM 결과 비동기 반영, 추천순 정렬 활성화 |

**LLM 프롬프트 초안**:
```
당신은 Steam/게임 정보 큐레이터입니다.
아래 Reddit 게시물이 한국 Steam 사용자에게 실질적으로 유용한지 평가하세요.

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

[게시물 데이터]
서브레딧: {subreddit}
제목: {title}
본문 (첫 500자, 문장 단위로 자름): {selftext}
점수: {score}
flair: {flair}

응답 형식 (JSON):
{
  "score": 1~10,
  "useful": true/false,
  "category": "무료게임|할인|업데이트|보안|팁|기타",
  "summary_ko": "한국어 2~3문장 요약"
}
```

**완료 기준**: LLM 추천순 정렬 + 카테고리 배지 + 한국어 요약 동작

### Phase 3: 캐시 & 이력 ✅ 완료

| # | 작업 | 파일 | 설명 |
|---|------|------|------|
| 3-1 | DB 스키마 | `db.py` | SQLite - 게시물 캐시 테이블 |
| 3-2 | 수집 캐시 | `db.py` | 이전 결과 저장, 신규분만 API/번역/LLM 호출. 기존 글은 score/댓글 수만 갱신. |
| 3-3 | 읽음 표시 | `db.py` + `app.py` | 체크박스로 읽음 처리 |
| 3-4 | 자동 정리 | `db.py` | 14일 이상 된 데이터 삭제 |

**테이블 구조**:
```sql
CREATE TABLE posts (
    permalink TEXT PRIMARY KEY,
    subreddit TEXT,
    title_original TEXT,
    title_ko TEXT,
    selftext_original TEXT,
    selftext_ko TEXT,
    summary_ko TEXT,          -- LLM 요약 (NULL 가능)
    score INTEGER,
    upvote_ratio REAL,
    num_comments INTEGER,
    flair TEXT,
    llm_score INTEGER,        -- LLM 점수 (NULL 가능)
    category TEXT,             -- LLM 또는 키워드 기반 카테고리
    filter_reason TEXT,        -- 매칭된 필터 조건 (JSON 문자열)
    is_read BOOLEAN DEFAULT FALSE,
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_utc REAL
);
```

**완료 기준**: 새로고침 시 캐시 히트된 글은 재수집/재번역 안 함. 읽은 글 회색 처리.

### Phase 4: 고도화 (선택)

| # | 작업 | 설명 |
|---|------|------|
| 4-1 | 자동 새로고침 | 설정 간격으로 백그라운드 수집 |
| 4-2 | 텔레그램/카톡 알림 | 선택적 푸시 알림 |
| 4-3 | 더 많은 소스 | Twitter/X, Discord 등 |

---

## 5. 사용자 필터 관리

설정은 `filters.json`에 저장. **피드 위 필터 패널에서 관리** (별도 CLI 불필요).

**`filters.json` 구조**:
```json
{
  "subreddits": [
    { "name": "Steam", "sort": "hot", "limit": 25, "enabled": true },
    { "name": "steamdeals", "sort": "hot", "limit": 25, "enabled": true },
    { "name": "GameDeals", "sort": "hot", "limit": 25, "enabled": true },
    { "name": "FreeGameFindings", "sort": "hot", "limit": 25, "enabled": true }
  ],
  "score": {
    "min_score": 50,
    "min_score_with_keyword": 10,
    "min_upvote_ratio": 0.75
  },
  "keywords": {
    "priority": ["free", "무료", "100%", "giveaway", "sale", "할인", "discount", "deal", "update", "patch", "업데이트", "warning", "경고", "PSA", "alert", "tip", "trick", "guide", "팁"],
    "exclude": ["meme", "shitpost", "rant"]
  },
  "flairs": {
    "priority": ["PSA", "Deal", "Free", "News", "Update"],
    "exclude": ["Fluff", "Meme"]
  },
  "max_age_days": 3
}
```

**필터 패널 (⚙️)에서 관리** — 3. UI 설계의 "필터 설정 패널" 참조:
- 서브레딧 on/off 토글 + 추가/삭제
- 우선/제외 키워드 태그 추가/삭제
- 우선/제외 flair 태그 추가/삭제
- 점수 기준 슬라이더
- 최근 N일 설정 (슬라이더, 1~30일)
- 모든 변경은 즉시 filters.json에 자동 저장

---

## 6. 필요한 키/계정

| 항목 | 필수 여부 | 용도 | 발급 방법 |
|------|-----------|------|-----------|
| (없음 — 기본) | - | JSON API로 수집, Google Translate로 번역 | 즉시 사용 가능 |
| Reddit API 키 | 선택 | PRAW 사용 시 (더 안정적, rate limit 높음) | https://www.reddit.com/prefs/apps → "script" 앱 |
| Anthropic API Key | 선택 | LLM 유용성 판별/요약 | https://console.anthropic.com |

> **API 키 없이도 앱이 동작**함. 키를 추가하면 기능이 강화되는 구조.

---

## 7. 예상 비용 (월간)

| 항목 | 산출 근거 | 비용 |
|------|-----------|------|
| Reddit JSON API | 무료 (rate limit 10 req/min) | $0 |
| Google Translate | 무료 (비공식 API, 차단 리스크 있음) | $0 |
| Claude Haiku (선택) | 하루 ~50건 × 30일 × input ~800 + output ~200토큰 | ~$1~3 |
| **합계** | | **$0 (기본) ~ $3/월 (LLM 포함)** |

---

## 8. 파일 구조

```
reddit_feed/
├── app.py              # Streamlit 웹 UI
├── config.py           # 설정 (.env 로드, 기본값)
├── filters.json        # 사용자 필터 규칙 (UI에서 편집)
├── .env                # API 키 (선택, gitignore 대상)
├── reddit_reader.py    # Reddit 수집 (JSON API / PRAW)
├── filter.py           # 규칙 기반 필터링 엔진
├── translator.py       # Google Translate 번역
├── llm_judge.py        # LLM 유용성 판별 (선택적)
├── prompts.py          # LLM 프롬프트 템플릿
├── db.py               # SQLite 캐시 & 이력
├── log_config.py       # Rolling log file 설정
├── feed.db             # SQLite DB (자동 생성)
├── logs/               # 로그 파일 (자동 생성, .gitignore)
├── pyproject.toml      # 의존성
├── filters.default.json # 기본 필터 (git 추적, 초기화 시 복사)
└── .gitignore          # .env, feed.db, filters.json, __pycache__, logs/
```

---

## 9. 우선순위 & 마일스톤

```
[Phase 1] 수집 + 필터 + 번역 + UI ──── MVP 완성 ✅
     │
[Phase 2] LLM 판별 ─────────────────── 핵심 차별 기능 ✅
     │
[Phase 3] 캐시 & 이력 ──────────────── 실사용 완성 ✅
     │
[Phase 4] 고도화 ────────────────────── 자동화, 알림 등 (선택)
```

**Phase 1~3 완료** — `streamlit run app.py`로 바로 사용 가능

---

## 10. 확장 가능성 (미래)

- 텔레그램/카카오톡 푸시 알림
- 더 많은 소스 (Twitter/X, Discord 서버, 게임 뉴스 사이트)
- 사용자별 관심 게임 기반 개인화 필터
- FastAPI + React로 풀 웹앱 전환
- 클라우드 배포 (AWS Lambda + EventBridge)
