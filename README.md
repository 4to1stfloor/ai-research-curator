# AI Research Curator

생물정보학/AI 분야의 최신 논문을 자동으로 수집, 요약, 번역하는 AI 에이전트입니다.

## 주요 기능

- **논문 검색**: PubMed, RSS 피드에서 키워드/저널 기반 검색
- **중복 방지**: DOI + PMID + 제목 기반 다중 키 중복 제거
- **AI 요약**: Claude CLI / Claude / OpenAI / Gemini / Ollama로 논문 핵심 내용 한국어 요약
- **Abstract 번역**: 영어-한국어 라인바이라인 번역 (영어 공부용)
- **Figure 추출**: PMC, 저널 페이지, PDF에서 Figure 자동 추출
- **Figure 해설**: AI가 각 Figure의 핵심 내용 설명
- **다이어그램 생성**: 연구 흐름 Mermaid 다이어그램 자동 생성
- **HTML/PDF 리포트**: 보기 좋은 리포트 생성
- **Obsidian 연동**: 노트앱에 자동 정리

## 리포트 미리보기

매주 자동으로 생성되는 HTML 리포트의 구조입니다:

```
┌─────────────────────────────────────────────────────────┐
│  📄 Paper Digest - 2026-03-10                           │
│  논문 5편 · Nature Medicine, Cancer Cell, Science ...   │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  ┌─ 1 ──────────────────────────────────────────────┐   │
│  │  📌 논문 제목 (영문 원제)                          │   │
│  │  Nature Communications · 2026-03-07 · DOI 링크    │   │
│  │                                                   │   │
│  │  ── 연구 개요 ──────────────────────────────────   │   │
│  │  ▎ Single-cell 및 spatial transcriptomics를       │   │
│  │  ▎ 통해 ... 보여준 연구입니다.  ← AI 한 줄 요약    │   │
│  │                                                   │   │
│  │  기존 연구에서는 ... 알려져 있었지만, ...           │   │
│  │  명확하지 않았습니다. ← AI가 쓴 연구 배경           │   │
│  │                                                   │   │
│  │  연구진은 ... 분석을 수행하여 ... 규명했습니다.     │   │
│  │  ← AI가 쓴 핵심 발견                               │   │
│  │                                                   │   │
│  │  본 연구는 ... 시사합니다. ← AI가 쓴 의의           │   │
│  │                                                   │   │
│  │  ── Abstract (한국어 번역) ─────────────────────   │   │
│  │  원문: Background: Intratumoral heterogeneity...  │   │
│  │  번역: 배경: Intratumoral heterogeneity는...      │   │
│  │                                                   │   │
│  │  ── Figures ────────────────────────────────────   │   │
│  │  [Figure 1]  [Figure 2]  [Figure 3] ...           │   │
│  │                                                   │   │
│  │  ── Figure 해설 ───────────────────────────────   │   │
│  │  Figure 1: ... 실험 결과를 보여줍니다.             │   │
│  │  Figure 2: ... 분석 결과입니다.                    │   │
│  │                                                   │   │
│  │  ── 연구 흐름도 (Mermaid) ─────────────────────   │   │
│  │  ┌──────┐   ┌──────┐   ┌──────┐                   │   │
│  │  │Sample├──▶│Anal. ├──▶│Result│                   │   │
│  │  └──────┘   └──────┘   └──────┘                   │   │
│  └───────────────────────────────────────────────┘   │
│                                                         │
│  ┌─ 2 ──────────────────────────────────────────────┐   │
│  │  📌 다음 논문 ...                                  │   │
│  └───────────────────────────────────────────────┘   │
│  ...                                                    │
└─────────────────────────────────────────────────────────┘
```

> **연구 개요**는 Abstract 단순 번역이 아닙니다. AI가 논문 전문(본문 + 초록)을 읽고, 연구 배경 → 핵심 발견 → 의의를 4문단 산문체로 재구성한 요약입니다.

## 시스템 요구사항

- **Linux** / **macOS** (bash, cron 필요)
- Python 3.10+
- **Windows**: 네이티브 지원 불가 (bash/cron 미지원). WSL(Windows Subsystem for Linux) 환경에서 사용 가능합니다.

## 빠른 시작

### 방법 1: 원라인 설치 (권장)

```bash
curl -fsSL https://raw.githubusercontent.com/4to1stfloor/ai-research-curator/main/install.sh | bash
```

이 명령어 하나로:
1. `~/.ai-research-curator/`에 자동 설치
2. Python 패키지 설치
3. AI 백엔드 자동 감지 (Claude CLI → API Key → Ollama)
4. PubMed 이메일 설정
5. 실행 방식 선택 (crontab 자동 / 수동)

이미 설치된 경우 같은 명령어로 업데이트됩니다.

### 방법 2: 수동 설치

```bash
# Clone
git clone https://github.com/4to1stfloor/ai-research-curator.git
cd ai-research-curator

# Setup 실행 (대화형)
bash setup.sh
```

### 방법 3: 직접 설정

```bash
git clone https://github.com/4to1stfloor/ai-research-curator.git
cd ai-research-curator

# Python 환경 (3.10+)
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 의존성 설치
pip install -r requirements.txt
```

## AI 백엔드 설정

이 도구는 `auto` 모드(기본값)에서 사용 가능한 AI를 자동으로 감지합니다:

| 우선순위 | 백엔드 | 설정 방법 | 비용 |
|---------|--------|----------|------|
| 1 | **Claude CLI** | `claude` 명령어 설치 (Claude 구독 필요) | 구독료 포함 |
| 2 | **API Key** | `.env`에 `ANTHROPIC_API_KEY` 등 설정 | API 사용량 |
| 3 | **Ollama** | `ollama serve` 실행 + 모델 다운로드 | 무료 |

### Claude CLI (가장 권장)

Claude 구독자라면 API 키 없이 사용 가능:
```bash
# Claude Code 설치 후 자동 감지됨
# https://docs.anthropic.com/en/docs/claude-code
```

### API Key 방식

`.env.example`을 `.env`로 복사하고 API 키 입력:

```bash
cp .env.example .env
```

```env
# 필수: 이메일 (PubMed API + Unpaywall Open Access PDF 다운로드)
PUBMED_EMAIL=your_email@example.com

# LLM 선택 (하나 이상 필요)
ANTHROPIC_API_KEY=your_claude_api_key    # Claude
OPENAI_API_KEY=your_openai_api_key       # OpenAI
GOOGLE_API_KEY=your_gemini_api_key       # Gemini
```

### Ollama (로컬 LLM, 무료)

```bash
# Ollama 설치
curl -fsSL https://ollama.com/install.sh | sh
ollama pull llama3.1:8b
```

## 설정 커스터마이즈

`config/config.yaml` 수정:

### 검색 대상 필터 (Target Organism)

계층적 필터링으로 원하는 분야의 논문만 정확하게 검색합니다.
PubMed MeSH term 기반으로 동작하며, 키워드와 결합하여 해당 생물/질환 범위 내에서 매칭합니다.

```
target_organism → human_category → cancer_tissues
                    │                  │
                    │                  ├─ lung, breast, colon, stomach, liver
                    │                  ├─ pancreas, prostate, brain, ovarian
                    │                  └─ kidney, skin, leukemia, lymphoma
                    │
                    ├─ cancer      ← "Neoplasms"[MeSH]
                    └─ non-cancer  ← NOT "Neoplasms"[MeSH]

target_organism 선택:
  ├─ human         ← "Humans"[MeSH]
  ├─ mouse         ← "Mice"[MeSH]
  ├─ plant         ← "Plants"[MeSH]
  ├─ bacteria      ← "Bacteria"[MeSH]
  └─ other_animal  ← "Animals"[MeSH] (human, mouse 제외)
```

#### 예시 1: Human Cancer 전체 (기본값)

```yaml
search:
  target_organism:
    - human
  human_category:
    - cancer
  cancer_tissues: []        # 빈 리스트 = 모든 암종
  keywords:
    - single-cell RNA-seq
    - tumor microenvironment
    # ... 키워드는 cancer 범위 내에서 매칭됨
```

#### 예시 2: 폐암 + 유방암만

```yaml
search:
  target_organism:
    - human
  human_category:
    - cancer
  cancer_tissues:
    - lung
    - breast
```

#### 예시 3: 박테리아 연구

```yaml
search:
  target_organism:
    - bacteria
  human_category: []        # 무시됨 (human이 아니므로)
  cancer_tissues: []        # 무시됨
  keywords:
    - single-cell RNA-seq   # 동일한 키워드가 bacteria 범위에서 매칭
    - multi-omics
    - metabolomics
```

#### 예시 4: Human 전체 (cancer + non-cancer)

```yaml
search:
  target_organism:
    - human
  human_category:
    - cancer
    - non-cancer
  cancer_tissues: []
```

#### 예시 5: Mouse + Human 모두

```yaml
search:
  target_organism:
    - human
    - mouse
  human_category:
    - cancer
```

### Non-OA 논문 포함 (Abstract Only)

Open Access가 아닌 논문도 Abstract 기반 요약으로 포함할 수 있습니다:

```yaml
search:
  open_access_only: true         # OA 필터 활성화
  include_abstract_only: true    # Non-OA도 abstract 기반으로 포함
  max_papers: 10                 # OA + Non-OA 합산
```

| 논문 유형 | 연구 개요 | Abstract 번역 | Figures | Figure 해설 | 다이어그램 |
|-----------|:---------:|:-------------:|:-------:|:-----------:|:---------:|
| **OA (전문 분석)** | ✅ 전문 기반 | ✅ | ✅ | ✅ | ✅ |
| **Non-OA (Abstract Only)** | ✅ 초록 기반 | ✅ | ❌ | ❌ | ✅ |

> Non-OA 논문은 HTML 리포트에서 `Abstract Only` 배지로 구분됩니다.

### 기본 설정

```yaml
search:
  journals:
    - Cell
    - Nature
    - Science
    - Nature Communications
  keywords:
    - single-cell RNA-seq
    - spatial transcriptomics
    - machine learning
  max_papers: 5
  days_lookback: 7

ai:
  # auto (권장): Claude CLI → API Key → Ollama 순서로 자동 감지
  llm_provider: auto
```

## 실행

```bash
# 기본 실행
python -m src.main

# 옵션
python -m src.main --max-papers 3 --days 14

# 검색만 (dry run)
python -m src.main --dry-run
```

## 자동화

### 로컬 자동 실행 (crontab)

```bash
# 설치 (매주 수요일 오전 9시 실행)
bash scripts/setup_cron.sh install

# 상태 확인
bash scripts/setup_cron.sh status

# 해제 (자동 실행 중지)
bash scripts/setup_cron.sh remove
```

> **crontab 해제**: 자동 실행을 중지하려면 `bash scripts/setup_cron.sh remove`를 실행하세요.
> curl로 설치한 경우: `cd ~/.ai-research-curator && bash scripts/setup_cron.sh remove`

## Figure 추출 방식

논문에서 Figure를 자동으로 추출합니다:

1. **PMC (PubMed Central)** - DOI로 PMCID 자동 조회, 가장 안정적
2. **DOI 해석** - Publisher 페이지에서 직접 추출
3. **저널별 전용 로직** - PLOS, eLife 등 Open Access 저널
4. **PDF 추출** - 다운로드된 PDF에서 PyMuPDF로 이미지 추출

> **참고**: Nature, Science, Cell 등 대형 출판사는 봇 차단이 있어 PMC에 등록된 논문만 Figure 추출이 가능합니다.

## 결과물 확인

curl로 설치한 경우 모든 결과물은 `~/.ai-research-curator/` 아래에 생성됩니다:

```
~/.ai-research-curator/
├── output/
│   ├── reports/                          ← HTML/PDF 리포트 (여기만 보면 됨!)
│   │   ├── paper_digest_20260225.html
│   │   └── paper_digest_20260225.pdf
│   └── obsidian/                         ← Obsidian 마크다운 노트
│       ├── papers/
│       │   ├── Single_cell_epigenetic_profiling.md
│       │   └── Intratumoral_Parvimonas_micra.md
│       ├── digests/
│       │   └── digest_20260225.md
│       └── figures/
│           └── 10.1234_paper_id/
│               ├── fig_1.jpg
│               └── fig_2.jpg
├── logs/                                 ← 실행 로그
│   └── cron_20260225.log
├── config/
│   └── config.yaml                       ← 키워드/저널/LLM 설정 변경
└── data/
    └── paper_history.json                ← 처리된 논문 이력 (중복 방지)
```

매주 수요일 자동 실행 후 **`~/.ai-research-curator/output/reports/`** 폴더에서 HTML 파일을 브라우저로 열면 됩니다:

```bash
# 최신 리포트 열기
open ~/.ai-research-curator/output/reports/paper_digest_*.html  # macOS
xdg-open ~/.ai-research-curator/output/reports/paper_digest_*.html  # Linux
```

## 프로젝트 구조

```
ai-research-curator/
├── install.sh                # 원라인 설치 스크립트
├── setup.sh                  # 대화형 설정 스크립트
├── config/
│   └── config.yaml           # 설정 파일
├── src/
│   ├── search/               # 논문 검색 (PubMed, RSS)
│   ├── paper/                # PDF 다운로드, Figure 추출
│   ├── ai/                   # LLM 요약, 번역, 다이어그램
│   ├── output/               # HTML, PDF, Obsidian 출력
│   ├── storage/              # 논문 이력 관리
│   └── main.py               # 메인 파이프라인
├── scripts/
│   ├── setup_cron.sh         # Crontab 자동화 설정
│   └── run_cron.sh           # Cron 실행 스크립트
├── data/
│   └── paper_history.json    # 처리된 논문 이력
└── output/
    ├── reports/              # HTML/PDF 리포트
    └── obsidian/             # Obsidian 마크다운
```

## 지원 저널

### 기본 저널 목록 (PubMed + RSS 동시 검색)
- **Nature 계열**: Nature, Nature Methods, Nature Biotechnology, Nature Medicine, Nature Communications, Nature Genetics, Nature Cell Biology, Nature Machine Intelligence, Experimental & Molecular Medicine
- **Science 계열**: Science, Science Advances
- **Cell Press**: Cell, Cancer Cell, Cell Systems, Cell Stem Cell, Molecular Cell
- **Wiley**: Advanced Science
- **Oxford**: Nucleic Acids Research, Bioinformatics, Briefings in Bioinformatics

eLife, PLOS, BMC(Genome Biology 등)도 RSS 피드가 등록되어 있어 `journals`에 추가하면 쓸 수 있습니다.
BMC 계열은 Springer가 RSS 요청을 봇 차단 페이지로 응답하므로 PubMed 검색으로만 수집됩니다.

### 조합 키워드 (AND 조건)

`keywords`는 하나만 맞아도 걸리는 OR 조건입니다. "AI를 신약개발에 적용한 논문"처럼 두 조건이 모두
필요하면 `keyword_combinations`를 씁니다. 묶음끼리는 AND, 묶음 안의 단어끼리는 OR이고,
끝에 `*`를 붙이면 앞부분 일치(`model*` = model, models)입니다.

```yaml
search:
  keyword_combinations:
    - name: AI drug discovery
      all_of:
        - [machine learning, deep learning, artificial intelligence, foundation model*]
        - [drug*, compound*, small molecule*, inhibitor*]
```

### 논문 선정 방식
1. PubMed: 키워드(제목/초록) AND 저널 AND 최근 `days_lookback`일 AND 대상 생물/암/조직(MeSH)
2. RSS: 같은 저널 피드에서 기간 내 + 키워드 매칭. PubMed에 등록된 글은 PubMed와 같은 MeSH 조건으로,
   아직 미등록이면 제목/초록 단어로 대상 생물/암 여부를 판정합니다.
3. 이미 보낸 논문, 중복, 비연구 기사(Review, Comment, Preview 등, 3쪽 이하 기사 포함) 제외
4. **저널 Impact Factor 높은 순**(같은 저널이면 최신순)으로 `max_papers`편 선정.
   IF 기본값은 `src/search/journal_ranking.py`에 있고 config에서 덮어쓸 수 있습니다:

```yaml
search:
  journal_impact_factors: {"Cancer Cell": 56.1}
```

## FAQ

## 이메일 알림 설정

리포트 생성 후 자동으로 이메일로 발송할 수 있습니다. Gmail 기준으로 설명합니다.

### Step 1: Gmail App Password 발급 (1회)

1. [Google 계정 설정](https://myaccount.google.com/apppasswords) 접속
2. 앱 이름 입력 (예: `AI Research Curator`) → **만들기**
3. 생성된 16자리 비밀번호 복사

> 2단계 인증이 꺼져 있으면 App Password를 만들 수 없습니다. [2단계 인증 활성화](https://myaccount.google.com/signinoptions/two-step-verification) 후 진행하세요.

### Step 2: .env에 SMTP 정보 입력

```env
SMTP_EMAIL=your_email@gmail.com
SMTP_PASSWORD=abcd efgh ijkl mnop    # Step 1에서 복사한 App Password
```

### Step 3: config.yaml에서 이메일 활성화

```yaml
output:
  email:
    enabled: true
    # to_email: other@gmail.com  # 다른 주소로 보내려면 설정, 미설정 시 자신에게 발송
```

이후 cron이나 수동 실행 시 HTML 리포트가 첨부파일로 자동 발송됩니다.

## Slack DM 알림 설정

리포트를 본인 Slack DM으로 받을 수 있습니다. **무료 Slack 워크스페이스에서도 동작**하며 API 사용료는 없습니다.

> **같은 워크스페이스에 누군가 이미 앱을 만들어둔 경우**:
> 앱을 새로 만들 필요 없이, 그 사람에게 Bot Token(`xoxb-...`)만 받으세요.
> 그 후 [Step 4](#step-4-env에-토큰과-이메일-입력)부터 진행하면 됩니다.
> Bot Token은 워크스페이스 단위로 발급되므로 한 앱을 여러 사용자가 공유 가능합니다.
> (각자 본인 이메일을 `SLACK_USER_EMAIL`로 설정하면 본인 DM으로 옵니다.)

### Step 1: Slack App 생성

1. https://api.slack.com/apps 접속 → **Create New App** 클릭
2. **From scratch** 선택
3. App Name: `Paper Digest Bot` (원하는 이름)
4. Pick a workspace: 본인이 사용 중인 워크스페이스 선택 → **Create App**

### Step 2: Bot Token Scope(권한) 추가

1. 좌측 메뉴 **OAuth & Permissions** 클릭
2. **Scopes** 섹션 → **Bot Token Scopes** 아래 **Add an OAuth Scope** 클릭
3. 다음 5개 스코프를 모두 추가:
   - `chat:write` — 메시지 발송
   - `files:write` — 파일 업로드
   - `users:read` — 사용자 검색
   - `users:read.email` — 이메일로 사용자 검색
   - `im:write` — DM 채널 열기

### Step 2.5: App Home에서 Bot User 활성화 (필수)

스코프만 추가하면 설치 시 "이 앱은 봇으로 구성되어 있지 않습니다" 에러가 납니다. 봇 사용자를 명시적으로 만들어야 합니다.

1. 좌측 메뉴 **Features** 아래 **App Home** 클릭
2. **Your App's Presence in Slack** 섹션 → **App Display Name** 옆 **Edit** 클릭
3. 다음 입력 후 **Save**:
   - **Display Name (Bot Name)**: `Paper Digest Bot` (원하는 이름)
   - **Default Username**: `paper_digest` (소문자, 공백 없이)
4. 같은 페이지 **Always Show My Bot as Online** 스위치 → **On**

### Step 3: 워크스페이스에 설치

1. 같은 페이지 상단 **Install to Workspace** 클릭
2. 권한 확인 → **Allow** 클릭
3. 페이지 상단에 **Bot User OAuth Token** 표시 (`xoxb-`로 시작) → **Copy** 클릭

### Step 4: .env에 토큰과 이메일 입력

```env
SLACK_BOT_TOKEN=xoxb-1234567890-...    # Step 3에서 복사한 토큰
SLACK_USER_EMAIL=your_email@example.com  # 본인 Slack 가입 이메일
```

> `SLACK_USER_EMAIL`은 Slack 워크스페이스에 등록된 본인의 이메일이어야 합니다. Bot이 이 이메일로 본인 계정을 찾고 DM을 엽니다.

### Step 5: config.yaml에서 Slack 활성화

```yaml
output:
  slack:
    enabled: true
```

### Step 6: 테스트

```bash
python -m src.main --max-papers 1
```

실행 완료 시 본인 Slack DM에 HTML 첨부 메시지가 도착합니다.

### Slack 알림 트러블슈팅

| 에러 메시지 | 원인 | 해결 |
|---|---|---|
| `users_not_found` | `SLACK_USER_EMAIL`이 워크스페이스에 없음 | 본인 Slack 등록 이메일 확인 |
| `missing_scope` | Bot Token 권한 부족 | Step 2의 4개 스코프 모두 추가했는지 확인 후 재설치 |
| `invalid_auth` | Bot Token 잘못됨 | Token 다시 복사. `xoxb-`로 시작하는지 확인 |
| `not_in_channel` | Bot이 채널에 없음 | DM은 자동으로 채널 생성됨 — 다른 에러일 가능성 |

## 기관 도서관 프록시 (선택, non-OA 논문용)

기관 도서관에서 구독하는 저널(Nature, Science, Cell 등)의 PDF를 자동으로 받으려면 도서관 프록시 로그인 정보를 설정할 수 있습니다.

> **⚠️ 주의**: 대부분의 출판사 라이선스는 "automated / systematic downloading"을 금지합니다. 개인 리서치 용도로 주 몇 편 수준(예: cron 기본 5편/주)에서만 사용하세요. 대량 다운로드 시 **기관 전체 IP가 차단**될 수 있습니다.

지원 프록시 방식: **n2s / EZproxy 스타일** (URL rewriting, `link.n2s?url=...` 패턴)

### 설정

1. `.env`에 도서관 프록시 정보 추가:
   ```env
   LIBPROXY_URL=https://libproxy.your-institution.kr:8443
   LIBPROXY_ID=your_library_id
   LIBPROXY_PASSWORD=your_library_password
   ```

2. 세 값이 모두 설정되면 자동으로 활성화됩니다 (config.yaml 수정 불필요).

### 동작 방식

- 각 논문마다 **먼저 OA 소스** (PMC, Unpaywall, 저널 무료 PDF)를 시도
- 모두 실패하면 **마지막 fallback**으로 도서관 프록시 시도
- 프록시로도 실패하면 abstract 기반 요약으로 처리

지원 출판사 (DOI prefix 기반 자동 매칭):
- Nature (`10.1038/*`) — requests-based
- Science / AAAS (`10.1126/*`) — requests-based
- Wiley (`10.1002/*`) — requests-based
- Oxford (`10.1093/*`) — requests-based
- Cell / Elsevier (`10.1016/*`) — 브라우저 기반 (Xvfb + Chromium 필요)
- 그 외는 DOI 리졸버를 통해 fallback

### Cell / Elsevier 지원 (선택)

Cell Press와 Elsevier는 PDF 엔드포인트에 anti-bot 보호가 걸려 있어서 일반 HTTP 요청으로는 못 받습니다. 실제 브라우저를 가상 디스플레이(Xvfb) 안에 띄워서 사람처럼 다운로드 버튼을 클릭하는 방식으로 우회합니다.

**필요 설치** (Linux 기준):
```bash
sudo apt-get install -y xvfb
# 프로젝트 venv 안에서
pip install selenium pyvirtualdisplay
# Chromium 필요 (Playwright가 이미 설치했다면 그것 재사용)
playwright install chromium
```

세 가지 조건(Xvfb / Chromium / selenium+pyvirtualdisplay)이 모두 충족되면 자동 활성화됩니다. 하나라도 없으면 그냥 건너뛰고 abstract-only로 처리하니 안전하게 설치할 수 있습니다.

## 자동 업데이트 알림

cron이 매주 실행될 때 자동으로 `git pull`을 받아 최신 버전으로 동작합니다.
새 버전이 받아진 경우, 이번 회 리포트에 한해 추가 섹션이 표시됩니다:

- **HTML 리포트**: 최상단에 노란 박스로 **"최근 업데이트"** 섹션 (변경사항이 있을 때만)
- **Slack DM**: 본문 하단에 :sparkles: 최근 업데이트 항목 추가

변경사항은 Claude가 git commit 메시지를 사용자 친화적인 한국어로 자동 요약합니다. 한 번 표시되면 다음 회부터는 사라집니다(또 새 업데이트가 받아질 때까지).

## FAQ

### Q: PDF/Figure가 다운로드 안됩니다
A: Open Access 논문만 자동 다운로드됩니다. `PUBMED_EMAIL`이 설정되어 있는지 확인하세요. 이 이메일은 Unpaywall API를 통해 Open Access PDF를 찾는 데 사용됩니다.

### Q: 로컬 LLM을 사용하고 싶습니다
A: Ollama를 설치하고 `config.yaml`에서 설정하세요:
```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull llama3.1:8b
```
```yaml
ai:
  llm_provider: ollama
  ollama:
    model: llama3.1:8b
```

### Q: 요약 품질을 높이고 싶습니다
A: Claude CLI를 설치하면 API 키 없이 Claude 사용 가능합니다. 또는 API 키를 설정하세요:
```yaml
ai:
  llm_provider: claude
  claude:
    model: claude-sonnet-4-20250514
```

### Q: Obsidian 연동은 어떻게 하나요?
A: `output/obsidian` 폴더를 Obsidian vault에 복사하거나, `config.yaml`에서 vault_path를 직접 지정하세요.

### Q: crontab 자동 실행을 해제하고 싶습니다
A: 아래 명령어로 해제할 수 있습니다:
```bash
# git clone으로 설치한 경우
bash scripts/setup_cron.sh remove

# curl로 설치한 경우
cd ~/.ai-research-curator && bash scripts/setup_cron.sh remove
```

### Q: Windows에서 사용할 수 있나요?
A: Windows는 bash/cron을 네이티브로 지원하지 않아 직접 실행이 불가합니다. **WSL(Windows Subsystem for Linux)**을 설치하면 Linux 환경에서 동일하게 사용 가능합니다:
```powershell
# PowerShell에서 WSL 설치
wsl --install
# WSL 터미널에서 설치
curl -fsSL https://raw.githubusercontent.com/4to1stfloor/ai-research-curator/main/install.sh | bash
```

### Q: 이미 설치된 버전을 업데이트하고 싶습니다
A: 같은 설치 명령어를 다시 실행하면 자동으로 업데이트됩니다:
```bash
curl -fsSL https://raw.githubusercontent.com/4to1stfloor/ai-research-curator/main/install.sh | bash
```

## License

MIT License

## Contributing

Issues와 PR 환영합니다!
