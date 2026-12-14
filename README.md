# Skill Fusion

**기술 문서를 쉽게 고칠 때 공개 스킬이 정말 도움이 될까?** 같은 원문을 스킬 없이, 공개 스킬로, 개발 결과에 따라 다듬은 지침으로 편집한 뒤 수치·인용·URL·비교 조건이 살아 있는지 대조합니다. 인기도는 탐색에만 씁니다. 스킬이 열세라면 쓰지 않는 방법을 추천합니다.

**테스트 버전 · 과제용 데모** · 배포: **https://skill-fusion.onrender.com** (Render 무료, 첫 접속은 서버가 깨어나는 데 최대 50초) | [PRD v1.1](PRD.md) · [실험과 실패](docs/EXPERIMENTS.md) · [검사·약관](docs/CHECKS.md) · [결정 이유](docs/DECISIONS.md) · [명령·증거](docs/EVIDENCE.md)

> 최소 구현 버전, 목표는 링크만으로 바로 실행되는 것. API 키가 생기면 설정만 바꾼다.
>
> 공개 체험은 **Gemini만** 사용합니다. 구독 CLI는 본인의 로컬 실험 전용이며 웹 서비스가 다른 사람의 구독을 중계하지 않습니다. API 키와 배포 계정은 이 저장소에 없습니다.

## 1. 로컬에서 열어 보기

Windows PowerShell에서 저장소 루트로 이동합니다. Python 3.14.0으로 검증했습니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -B -m uvicorn web.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

[로컬 화면](http://127.0.0.1:8000/)에서 목표를 입력하고 계획까지만 봅니다. 계획을 승인하기 전에는 모델과 공개 검색을 호출하지 않습니다. 구독·권한 확인이 없으면 실제 실행은 차단합니다. 중단은 `Ctrl+C`입니다.

### 실제 구독 실험을 할 때만

1. 본인 PC의 공식 CLI에서 직접 로그인합니다. 이 앱은 로그인 파일이나 API 키를 요구하지 않습니다. 공급자 약관, 추가 요금 비활성화, 기본 도구 차단, 전역 설정 혼입 가능성을 [먼저 확인](docs/CHECKS.md)합니다.
2. 서버 시작 **전에** 아래에서 확인한 권한만 같은 셸에 설정합니다. 공유 PC·공개 호스트에서는 로컬 실행 옵션을 켜지 마세요. 값은 자동으로 `.env`에서 읽지 않습니다.
3. 위의 `uvicorn` 명령으로 다시 시작합니다. 세션을 재시작 뒤에도 유지하려면 `SECRET_KEY`에 안전하게 생성한 32자 이상 고정값을 별도로 설정합니다. 미설정 시 현재 프로세스에서만 유효합니다. 비밀번호·키·민감 문서를 입력창에 넣지 마세요.

```powershell
$env:SKILL_FUSION_MODE = 'local'
$env:SKILL_FUSION_LOCAL_CLI = '1'
$env:SKILL_FUSION_ALLOW_NATIVE_CACHE = '1'
# 본인 구독·사용 범위와 추가 요금 없음이 확인된 CLI만 선택
$env:CLAUDE_CLI_VERIFIED = '1'
$env:CODEX_CLI_VERIFIED = '1'
```

검증한 예시 목표: **수치·URL·인용·제한 조건은 유지하고 기술 문서를 초보자도 쉽게 읽도록 편집해 줘.**

- 로컬에서 URL을 비워 두면 승인 후 공개 후보를 탐색합니다. 주소를 직접 주면 그 범위에서만 읽습니다. 아래 비교를 재현하려면 [검증된 원본 세 개](runs/public/evidence.json)의 커밋 고정 주소를 한 줄에 하나씩 붙입니다.
- 실행 모델은 Claude CLI · Haiku 5.5를 고르고 **계획·익명 판정·개선만 Codex로 고정**을 선택합니다. 이 조합은 두 공급자에 자료를 전송합니다. 도구 설명은 자세히, 개선은 켭니다.
- 계획 승인 → 실행 기록 → 개발 조건 고정 내역 확인 → 최종 평가 → 실제 출력과 판정 검토 → 채택 또는 거절 순서입니다. 다운로드만으로 설치·채택하지 않습니다.
- 실행 중에는 탭을 열어 두세요. 닫은 뒤 다시 열면 저장된 단계부터 진행합니다. 응답 불명은 자동으로 재호출하지 않습니다. 별도 확인 후 건너뛰면 그 답은 미판정으로 남습니다.
- 추가 지출 한도 $0, 편집 최대 38회, 모델·도구 전체 최대 100회, 실제 작업 최대 20분입니다. 별도 구독료와 최종 청구액을 조회한 것은 아닙니다.

## 2. 실제 결과

**공개 스킬 채택 보류.** 2026-12-14 한국 시각, 실제 브라우저에서 개인 구독 CLI로 실험했습니다. 공개 후보 3개와 무스킬을 비교하고, 개발 결과만 보고 개선안을 한 번 만든 뒤 대상을 고정했습니다. 최종 20칸 중 9개 통과, 6개 탈락, 5개 미판정입니다. 무스킬도 한 칸이 빠져 공정한 순위를 확정할 수 없습니다.

| 최종 4문제 | 통과 | 탈락 | 미판정 | 판정된 답의 가독성 / 5 |
|---|---:|---:|---:|---:|
| 무스킬 | 2 | 1 | 1 | 4.0 |
| plain-language | 2 | 2 | 0 | 5.0 |
| technical-writing-density | 2 | 2 | 0 | 4.5 |
| humanizer | 2 | 0 | 2 | 4.5 |
| 개선안 1 | 1 | 1 | 2 | 4.0 |

최종에서 판정된 15건은 모두 명시한 의미 조건을 지켰습니다. 하지만 6건이 별도의 수치·인용·필수 문구·URL 검사에 걸렸습니다. 예컨대 분모를 정확히 설명했더라도 원문의 링크가 빠지면 통과가 아닙니다. 최종 목표는 단순히 읽기 좋게 고치는 것만이 아닙니다.

[실제 보고서](runs/full/c5699acb2c554ad89b388ab42a7c7d44/REPORT.md) · [전체 출력과 근거 JSON](runs/full/c5699acb2c554ad89b388ab42a7c7d44/benchmark.json) · [동결 기록](runs/full/c5699acb2c554ad89b388ab42a7c7d44/freeze.json) · [다운로드 ZIP](runs/full/c5699acb2c554ad89b388ab42a7c7d44/bundle.zip)

- 개발까지 합쳐 35회 편집 시도, 71회 전체 호출, 706.177초. 60회에서 571,385토큰이 관측됐습니다. 미측정값은 0으로 바꾸지 않았습니다. 자동 채택하지 않아 ZIP에 추천 스킬은 없습니다.
- 계획 모델은 주소를 이미 줬는데도 새 탐색을 제안했습니다. 실행기는 승인된 주소만 읽었습니다. 개발 1건과 최종 5건은 도구 사용 신호 때문에 폐기했습니다. 이 신호만으로 실제 파일 접근 여부는 알 수 없습니다.
- 별도 [개발 비교표](runs/matrix/a6b8e8c6d4e440558c5523107e515a88/summary.md)의 공통 여섯 답은 기본 3/6, 도구 설명만 짧게 0/6, 편집만 Codex 6/6, 개선만 끔 4/6이었습니다. **무스킬을 추천한 조건도 있었습니다.** 동일 문서라도 새 호출마다 출력이 달라 설명 길이나 모델의 효과를 확정할 수 없습니다.
- [검사기](docs/EXPERIMENTS.md)는 처음 정상 5개 중 4개를 잘못 탈락시켰습니다. 명시된 의미·추가 금지 조건으로 좁힌 뒤 같은 10건에서 정상 5/5 인정, 오답 5/5 검출입니다. [인용부호 수정](runs/baseline/dd2e3241cddb468cb81d6b07c4fe2afc/quote-rescore.json)은 같은 응답에서 모양 오탐만 바로잡아 1/3을 2/3으로 바꿨습니다. 스킬의 성과로 세지 않았습니다.
- [자동 시험과 로컬 점검표](docs/EVIDENCE.md)의 최신 로컬 회귀는 235개 통과, 경고 1개입니다. 대표 시나리오의 자동 검사는 5/5지만, 실제 사용자의 최종 결정과 공개 배포는 별도입니다.

## 3. 테스트와 재현

```powershell
# 테스트용 Chromium은 한 번 설치합니다. 실제 모델·서비스 계정이 필요 없는 회귀 시험입니다.
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\.work\pw"
.\.venv\Scripts\python.exe -B -m playwright install chromium --only-shell
.\.venv\Scripts\python.exe -B -m pytest -q -s -p no:cacheprovider --basetemp=.work/verified-suite --tb=short

# 아래는 기존 파일의 통계 재계산입니다. 모델을 호출하지 않습니다.
.\.venv\Scripts\python.exe -B -m experiments.summary matrix a6b8e8c6d4e440558c5523107e515a88
.\.venv\Scripts\python.exe -B -m experiments.summary full c5699acb2c554ad89b388ab42a7c7d44
```

실제 모델 명령과 출력은 [증거](docs/EVIDENCE.md)에서 확인할 수 있습니다. `--approved`는 외부 전송, `--confirm-final`은 동결 뒤 최종 평가까지 명시적으로 허용합니다. 재실행하면 구독 사용량이 추가로 소모됩니다. 숫자를 확인하려고 다시 호출할 필요는 없습니다. UI 회귀 시험은 실제 Chromium에서 모의 모델·합성 최종 입력을 사용하며 실제 품질을 입증하지 않습니다.

## 4. 무료 배포 준비와 사용자 할 일

| 환경변수 | 설정 |
|---|---|
| `SKILL_FUSION_MODE` | 로컬 `local`, 공개 체험 `trial`. Render에서 CLI는 강제 차단합니다. |
| `DATABASE_URL` | 로컬과 Render 무료 체험 모두 기본 `sqlite:///./skill_fusion.db`. PostgreSQL은 선택 사항이며 이번에는 Supabase가 필요 없습니다. |
| `SECRET_KEY` | 32자 이상 비밀값. Render Blueprint의 `generateValue`를 사용합니다. |
| `SKILL_FUSION_LOCAL_CLI`, `SKILL_FUSION_ALLOW_NATIVE_CACHE` | 개인 로컬에서만 승인. CLI가 기존 인증·필수 캐시를 자체 관리합니다. |
| `CLAUDE_CLI_VERIFIED`, `CODEX_CLI_VERIFIED` | 각자의 사용 조건과 추가 결제 없음을 확인한 CLI만 `1`. |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_FREE_VERIFIED` | 서버에만 저장합니다. 실제 모델·무료 한도·결제 미연결 확인 후에만 마지막 값 `1`. |
| `TRIAL_MAX_RUNS_PER_VISITOR`, `TRIAL_GLOBAL_DAILY_LIMIT` | 서명 쿠키 방문자당 3회, 서버 전체 UTC 일 20회. 계획 생성 시 차감합니다. |

1. GitHub에 올릴 파일과 공개 범위를 먼저 검토합니다. 원격 업로드는 지정한 리드가 합니다. `.env`, DB, 캐시·개인 기록은 올리지 않습니다.
2. [render.yaml](render.yaml)로 Render 무료 웹 서비스 한 개를 구성합니다. SQLite 기본값을 쓰고 로컬 CLI 옵션은 켜지 않습니다. 키 없이 먼저 띄우면 **체험 실행 불가 — 저장된 실험 기록 보기**로 열립니다. 읽기 전용 요약이며 새 모델 호출은 없습니다.
3. Gemini 개발자 콘솔에서 무료 대상 모델과 실제 한도·결제 상태를 확인합니다. 키는 로컬 `.env`, 채팅, 코드 대신 Render의 서버 비밀 설정에 직접 입력합니다. 확인하고 나서만 `GEMINI_FREE_VERIFIED`를 켭니다.
4. 배포 후 `/healthz` 응답에 그치지 말고 무스킬과 고정 원본 한 개 × 개발 두 문서, 미승인 차단, 다른 방문자의 파일 접근 차단, 재시작 복구와 체험 한도를 확인합니다. 그때 공개 URL과 실제 캡처를 제출합니다.

공개 전 [Gemini API 약관](https://ai.google.dev/gemini-api/terms)을 확인합니다. 무료 입력·출력이 제품 개선에 사용될 수 있으니 민감한 문서를 받지 않습니다. 서비스 대상은 만 18세 이상과 지원 지역으로 제한해야 하며, EEA·영국·스위스에 제공할 경우 유료 조건을 확인합니다. 화면 안내만으로 연령·지역이 검증되지 않습니다. 조건을 충족하지 못하면 무료 실행을 공개하지 말고 읽기 전용 요약만 제공합니다.

**배포 URL:** https://skill-fusion.onrender.com

### 배포 후 실측 (2026-12-14, 리드가 Chrome에서 직접 실행, 커밋 fbc7ab4)

| 회차 | 커밋 | 작업 | 호출 | 시간 | 비용 | 결과 |
|---|---|---|---|---|---|---|
| 1 | fd9e2c6 | 4/4 | 12/16 | 27.2초 | $0 | 판단 보류 — 미판정 2/4 (원인: Gemini 판정 JSON 형식 오류, 마크다운 링크 URL 오탐) |
| 2 | fbc7ab4 | 4/4 | 10/16 | 24.5초 | $0 | 추천: plain-language (필수 조건 2/2, 무스킬 1/2), 미판정 0 |

1회차 실패 두 가지는 [실험과 실패](docs/EXPERIMENTS.md)에 원인 단계와 함께 남기고, 2회차 전에 고쳤습니다(JSON 응답 형식 강제·1회 보정, 마크다운 링크 URL 정규화). 표본은 개발 문제 2개뿐이라 잠정 추천입니다.

### 배포판 화면 (2026-12-14, 배포 사이트에서 체험 1회 실행하며 캡처)

| 첫 화면 | 계획 확인 | 실행 중 |
|---|---|---|
| ![첫 화면](docs/screens/01-home.png) | ![계획 확인](docs/screens/02-plan.png) | ![실행 중](docs/screens/03-run.png) |

결과 화면: 추천 plain-language(스킬 2/2 통과, 스킬 없이 1/2), 채점 안 된 칸 0, 스킬 쓰는 법 3단계.

![결과 화면](docs/screens/04-result.png)

휴대폰 폭(390px) 첫 화면: [05-home-mobile.png](docs/screens/05-home-mobile.png)

## 과제 평가 문항별 근거

| 평가 문항 | 이 저장소에서 확인할 곳 |
|---|---|
| 1. 도메인 워크플로 기획 | [PRD](PRD.md) 2절 문제와 사용자, 5절 워크플로 9단계(에이전트 판단과 도구 처리 구분), 6절 도구 계획, 7절 "사용자 개입과 종료"(승인 지점) |
| 2. 도구 연결·스키마·실패 처리·권한 최소화 | 도구 6개(search_skills, fetch_skill, run_task, evaluate_result, save_variant, export_result)의 입출력·권한: [PRD 6절](PRD.md), 코드 [engine/schemas.py](engine/schemas.py). 실패 처리: 응답을 success·failed·unknown으로 나누고 인증 오류(401·403)·사용 한도(429)·스키마 오류를 따로 분류([engine/providers.py](engine/providers.py)), 결과가 불명확한 호출은 다시 부르지 않고 사람 확인까지 멈춤([tests/test_runner.py](tests/test_runner.py)), Gemini 판정 형식 오류는 1회만 보정. 중복 호출과 비용을 막으려고 모델 호출은 자동 재시도하지 않습니다(PRD 8절의 '재시도 2회'와 다른 점). 권한 최소화(외부 스킬은 텍스트로만 읽고 실행 안 함, 키는 서버 환경변수만): [engine/policy.py](engine/policy.py), [engine/confinement.py](engine/confinement.py) |
| 3. 에이전트 루프·상태·종료 조건 | 계획 → 도구 호출 → 결과 관찰 → 다음 행동(수정·추가 검색·중단): [engine/workflow.py](engine/workflow.py). 상태 머신과 호출 전후 DB 체크포인트: [PRD 8절](PRD.md), [tests/test_state.py](tests/test_state.py). 종료 조건: 작업 38회·호출 100회·20분·추가 지출 0원 상한, 개선 근거 없음, 사람 확인 필요(unknown) |
| 4. 사람 개입·관찰 가능성·평가 | 승인 지점 3곳: 실행 전 계획 승인, 개발 조건을 고정한 뒤 최종 문제 실행 확인([engine/workflow.py](engine/workflow.py)), 결과 화면의 추천 채택/거절([web/templates/result.html](web/templates/result.html)). 실행 로그: 실행 화면에 도구 이름·목적·입출력 요약·상태·토큰·시간을 시간순 표시. 세팅 변화 비교표(도구 설명 길이, 실행 모델, 개선 단계 유무): [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) 6절. 실패 사례 표: 같은 문서 4·5절, 검사기 정상 5/오답 5 보정은 1절 |
| 5. 배포·수용 기준 재확인·확장 | 배포 URL: https://skill-fusion.onrender.com (위 "배포 후 실측" 2회). 수용 시나리오 5개(정상 2, 예외 3) 자동 검사 5/5: [docs/EVIDENCE.md](docs/EVIDENCE.md) 3일차. 확장으로 시도한 것: 역할 분리 다중 에이전트(탐색·편집·익명 평가·개선을 별도 호출로 나누고, 평가자는 후보 이름·인기도를 모름)와 강제 종료 뒤 체크포인트 재개([PRD 5절](PRD.md)). **MCP 서버 제작과 자동 트리거는 이번에 하지 않았습니다.** |

## 알려진 문제

- 두 CLI에서 전역 사용자 지침이 보일 수 있습니다. 사용자 측 리드가 두 실행 방식에서 `WORKING_PRINCIPLES`, `hermes`, `D-20`을 관찰했다고 전달했습니다. 이 프로젝트는 해당 검사를 다시 실행하지 않았습니다. 같은 공급자의 각 비교군에는 같은 모델·설정·도구 제한을 적용했지만 오염 없는 기준선이나 공급자 간 동등성을 뜻하지 않습니다.
- `evals/real/`의 일부 참고 답은 **Single Founder Company**, **BotPenguin** 등 출처 이름과 세부를 실제로 생략합니다. 원본은 수정하지 않았습니다. 익명 판정은 각 사례의 필수 의미와 추가 금지만 따지고 그 외 지적은 **참고(감점 없음)**로 나눕니다. 숫자·URL·필수 문자열 코드는 별도로 검사합니다.
- 같은 정상 5개·오답 5개로 기준을 다듬어 재보정했습니다. 최종 4문제는 개선 모델에 주지 않지만 검사기 보정 자료와 겹칩니다. 설정에 따라 같은 공급자가 편집과 평가를 맡기도 하며, 한 번의 결과로 일반 성능을 보증하지 않습니다.
- 실제 개발 출력 6개는 [사람 대조표](./runs/review/3403e7fd2ee5485a91117c1389bc9287/review.md)에 원문과 근거를 함께 남겼습니다. 모델의 통과 판정과 사용자의 수용은 다릅니다.
- 후보의 설명 텍스트만 적용합니다. 외부 스킬의 명령이나 코드를 실행·설치하지 않습니다. GitHub 검색 결과가 없거나 인증이 필요한 경로에서는 고정된 원본 URL로 이어갈 수 있습니다. 연동 범위는 [확인 내역](docs/CHECKS.md)을 참조하세요.
- Codex가 실제 모델 ID를 돌려주지 않은 호출은 요청 ID만 남습니다. Claude의 요약 응답이 모든 도구 실행을 보여준다고 보장하지 않습니다. 도구 신호가 감지된 응답은 `tool_use_detected`로 제외합니다.
- Render 무료 서버는 중지·재시작·재배포 시 SQLite에 적힌 방문자 체험 기록과 사용 횟수를 잃을 수 있습니다. 서버에 함께 포함한 읽기 전용 요약은 남습니다. 이번에는 Supabase를 연결하지 않습니다. 배포 URL에서 전체 흐름은 확인했지만(위 실측 2회), 재시작 후 기록 초기화 동작은 직접 확인하지 않았습니다.
- 로컬 자동 검사에서 Starlette TestClient의 httpx 관련 지원 중단 예고가 1회 있었습니다. 선택 가능한 PostgreSQL 운영 연결은 실제로 검사하지 않았습니다.

## 로드맵

구독 계정의 공개 웹 연동은 이번 범위가 아닙니다. 향후 공식 지원과 사용 조건이 확인되면 별도로 검토합니다. 독립 평가자 비교, MCP 연동, 새 업무·새 모델로 다시 검증하는 기능도 이후 후보입니다. 다른 사용자의 구독을 대신 이용하거나 공개 스킬을 자동으로 실행하는 기능은 제공하지 않습니다.

### 한국어 모델 개인 로컬 비교

[EXAONE 실험 준비](docs/EXAONE.md)는 표준 공급자 세 개와 별개입니다. `k-exaone` 저강도 추론으로 공개 합성 개발 자료만 비교하도록 제한했습니다. 약관상 공개 체험에는 넣지 않습니다. 합성 HTTP 시험만 수행했고 실제 API 결과는 없습니다.

## 참고 프로젝트

- [Anthropic Skill Creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator)
- [NVIDIA SkillEvaluator](https://developer.nvidia.com/blog/evaluating-ai-agent-skill-performance-with-nvidia-skillevaluator/)
- [Skills.sh](https://skills.sh/)

각 프로젝트의 설계와 재사용 가능성을 조사하되, 실제 효과는 실험으로 판단합니다. 외부 코드·스킬을 사용하면 해당 라이선스 및 출처를 유지합니다.
