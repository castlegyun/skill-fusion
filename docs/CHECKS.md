# 외부 조회·모델 실행 사전 확인

아래 시각은 **2026-12-14 한국시간(KST)**이다. 공식 문서에서 확인한 내용, 로컬에서 직접 실행해 본 내용, 사용자 보고를 구분한다. 공식 문서 조회 시각은 11:40~11:46(KST) 범위로 기록했다.

## 공개 스킬 조회

| 확인 항목 | 방법·결과 | 이번 구현 |
|---|---|---|
| skills.sh 프로그램 조회 | 11:40~11:46 공식 [Skills API](https://skills.sh/docs/api) 확인. `/api/v1/skills/search`는 Vercel OIDC 인증 필요. | API 인증과 스크래핑은 하지 않는다. 로컬·Render 모두 공개 `https://skills.sh/소유자/저장소/스킬` 입력을 받으면 같은 공개 GitHub 저장소에서 파일과 스킬 이름을 검증한다. 확인할 수 없으면 정확한 GitHub `SKILL.md` 주소를 안내한다. 설치 수는 수집하지 않는다. |
| GitHub 검색 | 11:40~11:46 [코드 검색](https://docs.github.com/en/rest/search/search#search-code) 문서 확인. 코드 검색은 인증 필요, 분당 10회 제한. 11:59:19~21에 실제 공개 저장소 검색 두 건에서 각각 2개 후보를 반환했다. | 코드 검색 대신 무인증 저장소 검색과 공개 파일 목록을 사용한다. 표시하는 스타 수는 **스킬이 아닌 저장소**의 인기도다. 검색 실패 시 공개 URL 직접 입력을 받는다. |
| 원문·라이선스 | 11:53:04~08에 공개 후보 3개를 읽고, 각각 커밋 고정·Git blob 해시 대조·원문 SHA-256·MIT 라이선스 원문 확인을 완료했다. 11:59:18에는 GitHub SPDX `NOASSERTION` 후보를 원문 조회 전에 제외했고 결과의 원문·라이선스·고지 필드가 비어 있음을 확인했다. | 자동 사용은 검증된 MIT 텍스트만 허용한다. GitHub [라이선스 검출](https://docs.github.com/en/rest/licenses/licenses)은 저장소 수준 단서일 뿐이므로, 고정 커밋의 라이선스 원문·고지·하위 조건도 확인한다. 외부 스킬의 명령이나 보조 스킬은 실행하지 않는다. |

- 공개 후보와 원문 해시·MIT 고지: [출처 기록](../runs/public/evidence.json), [재현용 스냅샷](../runs/public/candidates.json). 스냅샷은 위 시점에 직접 검증한 목록이며, 새 실시간 검색 결과가 아니다.
- 공개 검색 및 라이선스 불명 제외 기록: [실제 조회 로그](../runs/public/live.json). 새 검색 후보는 파일·라이선스 확인 전까지 사용 허가를 받은 것이 아니다.

## 모델 정책과 무료 범위

| 확인 항목 | 11:40~11:46 공식 문서 확인 결과 | 운영 판단 |
|---|---|---|
| Claude Code 구독 CLI | [Consumer Terms](https://www.anthropic.com/legal/consumer-terms) §3(7)은 API 키를 쓰거나 명시적으로 허용된 경우가 아니면 자동화 접근을 제한한다. [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)는 기본 Claude 인증과 제품 통합을 구분하고, [Claude Code 안내](https://code.claude.com/docs/en/overview)는 비대화형 `-p`를 문서화한다. | 설치된 개인 CLI를 자신의 로컬 실험에서 쓰는 범위로만 검토했다. 옵션이 있다고 구독 계정을 서비스 서버에서 중계하거나 제3자에게 제공할 수 있다고 해석하지 않는다. Claude 실제 비교 실행은 이 확인 시점에 미확인이다. |
| Codex 구독 CLI | [OpenAI 이용약관](https://openai.com/policies/terms-of-use/)은 자동·프로그램 방식으로 데이터나 출력을 추출하는 행위를 제한한다. 한편 공식 [비대화형 모드](https://learn.chatgpt.com/docs/non-interactive-mode), [스킬 평가 예시](https://developers.openai.com/blog/eval-skills)는 `codex exec`를 이용한 로컬 평가·자동화 사용을 안내한다. [CLI 인증 안내](https://learn.chatgpt.com/docs/auth?surface=cli)도 확인했다. | 개인 로컬 비교만 수행했다. CLI 인증 파일을 직접 읽지 않았고, 앱 서버에 구독을 붙일 수 있다는 근거로 사용하지 않는다. |
| Gemini 무료 범위 | [요청 제한](https://ai.google.dev/gemini-api/docs/rate-limits)은 프로젝트·모델·사용 등급별로 다르며, [가격표](https://ai.google.dev/gemini-api/docs/pricing)의 무료 지원 범위도 모델별로 다르다. 이 앱 프로젝트의 API 키가 없어 실제 분당·일일 요청 한도(RPM/RPD), 결제 상태, 모델 접속은 확인하지 못했다. | Render 체험은 Gemini만 사용한다. 배포자가 결제 미연결과 무료 대상 모델을 확인한 뒤에만 `GEMINI_FREE_VERIFIED=1`을 둔다. 키·모델·무료 범위가 준비되지 않으면 실행하지 않는다. 미확인 값을 0이나 무료로 보고하지 않는다. |

## 로컬 CLI: 설치 확인, 제한, 남은 불확실성

**설치 확인.** 11:44:44에 Windows 프로젝트에서 설치본 버전과 도움말을 직접 확인했다. `claude --help`와 `codex exec --help`는 모두 종료 코드 0이었다. Claude Code는 **2.1.346**, Codex CLI는 **0.177.4**였다. 도움말 확인은 옵션 및 설치 확인이지 실제 모델 실행·격리 검증이 아니다.

**실행 제한.** 현재 고정 인자는 [providers.py](../engine/providers.py), 실행 경계는 [confinement.py](../engine/confinement.py)에 있다.

| CLI | 이 앱의 주요 인자 |
|---|---|
| Claude Code | `claude -p --setting-sources project --output-format json --safe-mode --no-session-persistence --tools "" --strict-mcp-config --system-prompt-snapshot off --permission-prompts none`. `--disallowedTools`로 Bash, 읽기·편집·검색, 웹, Agent, MCP 도구를 추가로 막는다. |
| Codex | `codex exec --ignore-user-config --ignore-rules --skip-git-repo-check -s read-only -C <빈 작업 폴더> --ephemeral --json`. 설정으로 shell·이미지·하위 에이전트·앱·원격 플러그인·웹검색을 끄고, `project_doc_max_bytes=0`, `skills.include_instructions=false`, `history.persistence=none`을 전달한다. |

- 두 CLI 모두 실행마다 프로젝트 안의 새 빈 폴더 `tmp/<run>/cwd`를 쓴다. 프롬프트는 명령줄이 아닌 표준 입력으로 전달한다. 실험 출력은 프로젝트 안에만 저장한다. 원시 CLI 이벤트·추론·로그는 보관하지 않는다.
- **11:53:50 사용자 승인 범위:** 이번 개인 로컬 실험에서 설치된 CLI 자체가 기본 로그인 정보를 사용하고 필요한 인증·런타임 캐시를 자체 관리하는 것만 허용됐다. 오케스트레이터가나 앱이 자격증명·설정 파일을 직접 읽거나 옮기는 행위, 새 세션 저장, 프로젝트 밖 실험 결과물 쓰기는 허용되지 않았다. 이 실행 경계는 OS 수준의 완전한 샌드박스가 아니다. 배포 환경에서는 로컬 CLI를 비활성화한다.
- **사용자 보고, 이번 검증에서 재실행하지 않음:** 두 CLI의 별도 오염 점검 응답에 모두 `WORKING_PRINCIPLES`, `hermes`, `D-20`가 나타났다. 전역 설정, 상위 지침·메모리, 다른 유입 경로 중 무엇이 원인인지는 확인하지 못했다. 모든 전역 지침·훅·스킬이 차단됐다고 보지 않는다. 한 공급자 안에서 같은 모델·실행 설정으로 원본과 무스킬을 비교했으며, 이를 환경 영향을 배제한 공급자 간 우열 증거로 쓰지 않는다.
- **실행 중 방어:** 구조화된 출력·오류 스트림에서 도구 호출 흔적이 발견되면 `tool_use_detected`로 제외한다. [어댑터 테스트](../tests/test_providers.py)는 확인 가능한 흔적을 차단하는지 검증한다. Claude의 최종 JSON 요약에 흔적이 없다는 것만으로 기록되지 않은 도구 실행까지 없었다고 증명할 수 없다.

**실행으로 확인한 범위.** 11:58:15~11:59:44 승인된 Codex 개발 예비 실험에서 무스킬과 MIT 후보 1개를 개발 문제 3개에 비교했다. 공개 후보 조회 1건, 편집 6건, 판정 6건이 성공했고 상태는 `WAITING_REVIEW`였다. 요청 모델 ID는 `gpt-6.3-astra`이며 제공자가 최종 모델 ID를 응답에 기재하지 않아 실측 선택 모델은 별도 확인하지 못했다. [예비 실험 메타데이터](../runs/pilot/6ffbcbe9b680480db1851dd5828c6779/benchmark.json). 이 기록은 Claude 실제 비교, 미공개 최종 문제 평가, 전체 흐름 수용 시험, 공개 배포 완료를 입증하지 않는다. 별도 실험 결과는 `docs/EXPERIMENTS.md`에 기록한다.

## 12:11 이후 · 우편함 #2 고정 모델 재확인

12:11에 [모델 목록](https://platform.claude.com/docs/en/models/overview)과 [CLI 모델 옵션](https://code.claude.com/docs/en/model-config)에서 Haiku 5.5의 고정 식별자 `claude-haiku-5-5`와 필요한 CLI 버전을 확인했다. Opus라는 이전 고정값과 요청한 Haiku가 달라 실행 전 멈춘 시도는 모델 실행으로 세지 않는다. 고정값만 교체하고 보호 옵션은 그대로 두었다. 12:13~12:14 [개발 무스킬 실행](../runs/baseline/dd2e3241cddb468cb81d6b07c4fe2afc/benchmark.json)에서 실제 편집 세 건의 응답 모델 ID까지 `claude-haiku-5-5`를 확인했다. 익명 판정에는 기존 `gpt-6.3-astra`를 요청했다. Claude 구독의 모든 자동 호출이 허용되거나, 공개 서비스에서 사용할 수 있다는 뜻이 아니다.

## 배포 구성 확인 · 12:29 KST

[Render 무료 서비스](https://render.com/docs/free)는 15분간 유입이 없으면 중지될 수 있고 로컬 파일이 재시작 때 사라진다. 워크스페이스의 무료 인스턴스 시간은 월 750시간을 공유한다. 트래픽·빌드 한도를 넘겼을 때의 요금이나 중단 조건을 확인하고 유료 초과 사용을 켜지 않는다. [Blueprint 문서](https://render.com/docs/blueprint-spec)를 참고했다.

[Supabase 플랜](https://supabase.com/docs/guides/platform/billing-on-supabase)은 조직 단위다. 계정에 무료 프로젝트가 남아 있는지 별도 확인해야 한다. [DB 연결 안내](https://supabase.com/docs/guides/database/connecting-to-postgres)에 따라 IPv4가 필요하면 별도 유료 IPv4 추가 옵션 대신 공유 풀러의 **session mode / 5432** 주소를 쓸 수 있다. 앱은 SQLAlchemy·psycopg 한 프로세스로 설정한다. 실제 계정 한도·접속·과금·재시작은 배포 전이므로 확인 못 함.

12:32 KST [Supabase Data API 보안](https://supabase.com/docs/guides/api/securing-your-api)과 [SSL 검증](https://supabase.com/docs/guides/platform/ssl-enforcement)을 확인했다. 이 앱은 DB에 직접 연결하므로 공개 체험용 새 프로젝트에서 Data API를 끄고 외부 테이블 노출을 확인한다. 연결에는 신뢰할 CA와 호스트까지 확인하는 `verify-full` 구성을 권한다. 로컬 SQL 문법 검사는 Supabase의 실제 설정·접속·권한 검사가 아니다.


## 14:13 KST / Review inbox #10: Gemini verdict and Markdown URL checks

- The current REST `v1beta/models/{model}:generateContent` judge requests `generationConfig.responseMimeType = "application/json"` plus `responseSchema`, with separate schemas for the original and rubric-only verdicts. See Google's [v1beta REST discovery document](https://generativelanguage.googleapis.com/$discovery/rest?version=v1beta) (GenerationConfig and Schema). Google marks these legacy fields deprecated; this change keeps the existing model and endpoint and does not migrate to the Interactions API. Editor and planner requests stay unchanged.
- Local strict checks still validate each verdict. A schema failure may get one explicit correction with the same blinded input and schema, only if the existing call/time budget allows. The correction is separately counted in the checkpoint trace; it does not resend a failed answer or restart an unknown request.
- `[URL](URL)` already collapses to one URL without adjacent text. A Markdown table delimiter or suffix immediately after the closing parenthesis reproduced the false extra-URL finding. The checker now isolates the destination at its closing delimiter, preserves balanced parentheses inside URLs, and still flags a truly different destination. This is a checker false positive (Markdown URL), not a model editing error in that reproduced shape.
- Regressions are mock-only. No Gemini generation, deploy, or live re-check was performed here.
