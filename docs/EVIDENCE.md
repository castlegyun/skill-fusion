# 로컬 검증 기록

2026-12-14 · Windows · Python 3.14.0 · 문자열·작업 상태와 사용자 확인을 분리했다. 40줄 이하 출력은 전부, 그보다 길면 앞 20줄과 뒤 20줄이다. 개인 로컬 경로 앞부분은 `.`으로 줄였고 소스 저장 도우미의 안내는 제외했다. 출력 파일은 명령 실행 당시의 고유 ID다. 현재 시점에 같은 모델을 다시 호출해도 같은 답이 나온다는 의미는 아니다.

**읽는 방법:** `WAITING_REVIEW`는 계산 완료·사용자 채택 전, `PAUSED`는 중단, `COMPLETED`는 채택 또는 거절까지 기록한 상태다. 실제 모델과 합성 UI 회귀 검사를 섞지 않는다. 실제 외부 실행은 사용자 승인 후 본인 CLI의 기본 로그인을 사용했다. 인증·비밀값과 CLI 원시 이벤트는 출력하지 않았다. 환경변수와 설치 순서는 [README](../README.md)에 있다.

## 1일차 · 검사기와 실험 증거

### 보존 코드만 검사

```powershell
.\.venv\Scripts\python.exe -B -m checks.calibrate
```

```text
runs\checker\report.json
runs\checker\report.md
code: accepted=5/5, rejected=4/5; semantic: judged=0/10; mode=offline
```

### 초기 익명 판정 · 실제 Codex

```powershell
.\.venv\Scripts\python.exe -B -m checks.calibrate --approved --provider codex_cli
```

```text
runs\checker\provider-03f9a82731534afe87a5453867b7ba7a.json
runs\checker\provider-03f9a82731534afe87a5453867b7ba7a.md
code: accepted=5/5, rejected=4/5; semantic: judged=10/10; mode=provider
```

### 다른 세트: 개발 v1 무스킬과 공개 후보 · 실제 Codex

```powershell
.\.venv\Scripts\python.exe -B -u -m experiments.pilot --provider codex_cli --approved
```

```text
개발 3개 × 무스킬·plain-language, 외부 편집 6 + 익명 판정 6, 구독 추가 지출 0원 조건
provider=codex_cli; model=gpt-6.3-astra; source=https://github.com/arjunprabhulal/agent-skills/blob/42dd24080fce6d731d00e2a1134f398c3da4171b/skills/docs/plain-language/SKILL.md
6ffbcbe9b680480db1851dd5828c6779 edit:dev:d1:none success 6954 ms
6ffbcbe9b680480db1851dd5828c6779 judge:dev:d1:none success 7437 ms
6ffbcbe9b680480db1851dd5828c6779 edit:dev:d1:p1 success 5977 ms
6ffbcbe9b680480db1851dd5828c6779 judge:dev:d1:p1 success 8114 ms
6ffbcbe9b680480db1851dd5828c6779 edit:dev:d2:p1 success 6640 ms
6ffbcbe9b680480db1851dd5828c6779 judge:dev:d2:p1 success 7681 ms
6ffbcbe9b680480db1851dd5828c6779 edit:dev:d2:none success 6705 ms
6ffbcbe9b680480db1851dd5828c6779 judge:dev:d2:none success 7898 ms
6ffbcbe9b680480db1851dd5828c6779 edit:dev:d3:none success 7334 ms
6ffbcbe9b680480db1851dd5828c6779 judge:dev:d3:none success 8474 ms
6ffbcbe9b680480db1851dd5828c6779 edit:dev:d3:p1 success 7417 ms
6ffbcbe9b680480db1851dd5828c6779 judge:dev:d3:p1 success 8412 ms
result runs\pilot\6ffbcbe9b680480db1851dd5828c6779 WAITING_REVIEW 6 13
```

### 같은 10건의 좁힌 판 재보정 · 실제 Codex

```powershell
.\.venv\Scripts\python.exe -B -u -m checks.calibrate --approved --provider codex_cli --judge-mode rubric-only
```

```text
runs\checker\provider-rubric-only-b7628754785241d7bf10baa55e6f1d72.json
runs\checker\provider-rubric-only-b7628754785241d7bf10baa55e6f1d72.md
code: accepted=5/5, rejected=4/5; semantic: judged=10/10; mode=provider; judge=rubric-only
```

### 새 실제 개발 답 여섯 건의 좁힌 판 대조표

```powershell
.\.venv\Scripts\python.exe -B -u -m experiments.review --approved
```

```text
dev:d1:none success True 2 criteria 0 notes
dev:d1:p1 success True 2 criteria 0 notes
dev:d2:p1 success True 3 criteria 0 notes
dev:d2:none success True 3 criteria 0 notes
dev:d3:none success True 4 criteria 0 notes
dev:d3:p1 success True 4 criteria 0 notes
runs\review\3403e7fd2ee5485a91117c1389bc9287
```

### 개발 v2 기준선 · Haiku와 익명 Codex

```powershell
.\.venv\Scripts\python.exe -B -u -m experiments.baseline --approved
```

```text
3 dev only; no skill; {'provider': 'claude_cli', 'model_id': 'claude-haiku-5-5'} ; blinded judge {'provider': 'codex_cli', 'model_id': 'gpt-6.3-astra'} ; set 761474add9d6645370bac4171ecf8109ab3bd3d302b3692ccad5a68fe21f03a1
dd2e3241cddb468cb81d6b07c4fe2afc edit:dev:d1:none success 7059 claude-haiku-5-5
dd2e3241cddb468cb81d6b07c4fe2afc judge:dev:d1:none success 12612 None
dd2e3241cddb468cb81d6b07c4fe2afc edit:dev:d2:none success 7353 claude-haiku-5-5
dd2e3241cddb468cb81d6b07c4fe2afc judge:dev:d2:none success 11299 None
dd2e3241cddb468cb81d6b07c4fe2afc edit:dev:d3:none success 4186 claude-haiku-5-5
dd2e3241cddb468cb81d6b07c4fe2afc judge:dev:d3:none success 13390 None
pass 1 fail 2 unknown 0
result runs\baseline\dd2e3241cddb468cb81d6b07c4fe2afc WAITING_REVIEW 3 6
```

### 모양만 동등 처리 · 같은 출력, 추가 모델 호출 없음

```powershell
.\.venv\Scripts\python.exe -B -u -m experiments.rescore
```

```text
dev:d1:none initial False rejudged False semantic True
dev:d2:none initial True rejudged True semantic True
dev:d3:none initial False rejudged True semantic True
Original SHA-256 d7157725e486f0fda60ef353929455b0ed63a0d918b3c7540eeb36a02f0f512f unchanged; provider calls 0
```

### 고정 뒤 10건 및 초기 개발 6건 재검사 · 모델 호출 없음

```powershell
.\.venv\Scripts\python.exe -B -m experiments.verify_archive
```

```text
new model calls 0
same control cases & answers by hash 10
combined matches 10
v1 pass 6 / 6
```

### 전체 회귀 검사 · 외부 모델 미사용

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\.work\pw"
.\.venv\Scripts\python.exe -B -m pytest -q -s -p no:cacheprovider --basetemp=.work/verified-suite --tb=short
```

```text
............................................................................................................................fixture Chromium 160.0.8195.19 NEW width 390
fixture WAITING_APPROVAL
fixture PAUSED, reloading and resuming
fixture frozen before final 5 candidates
fixture WAITING_REVIEW width 1280; notes visible
fixture ZIP OK 38 tasks 85 calls
fixture COMPLETED, JS/HTTP errors: []
........................................................................................
============================== warnings summary ===============================
.venv\Lib\site-packages\fastapi\testclient.py:1
  .\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
212 passed, 1 warning in 63.36s (0:01:03)
```

## 2일차 · 루프와 네 가지 조건

### N1·N2·E1·E2·E3 자동 시험

```powershell
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider --basetemp=.work/scenarios -v --tb=short tests/test_service.py::test_full_flow_frozen_before_final tests/test_service.py::test_weaker_rewrite_never_beats_existing tests/test_state.py::test_real_process_exit_recovers_once_and_never_repeats_unknown tests/test_service.py::test_partial_report_at_cap tests/test_service.py::test_e3_replay_public_license_exclusion
```

```text
============================= test session starts =============================
platform win32 -- Python 3.14.0, pytest-9.2.0, pluggy-1.7.0 -- .\.venv\Scripts\python.exe
rootdir: .
plugins: anyio-4.16.0
collecting ... collected 5 items

tests/test_service.py::test_full_flow_frozen_before_final PASSED         [ 20%]
tests/test_service.py::test_weaker_rewrite_never_beats_existing PASSED   [ 40%]
tests/test_state.py::test_real_process_exit_recovers_once_and_never_repeats_unknown PASSED [ 60%]
tests/test_service.py::test_partial_report_at_cap PASSED                 [ 80%]
tests/test_service.py::test_e3_replay_public_license_exclusion PASSED    [100%]

============================== 5 passed in 6.77s ==============================
```

N1의 자동화는 합성 최종 입력과 모의 모델이다. 실제 데이터 실행은 3일차 항목에서 구분한다. E1은 별도 Python 프로세스를 실제로 종료 코드 23으로 끊고 재시작해 완료 호출을 다시 보내지 않는지 검사한다. E2는 한도에서 부분 보고서를 읽는다. E3는 [실제 공개 조회](../runs/public/live.json)에서 나온 허가 불명 결과를 서비스에 재생해 원문·스킬이 사용되지 않았음을 검사한다.


### 실제 개발 4조건 A–D

```powershell
.\.venv\Scripts\python.exe -B -u -m experiments.matrix --approved
```

```text
{'A': ('claude_cli', 'detailed', True), 'B': ('claude_cli', 'short', True), 'C': ('codex_cli', 'detailed', True), 'D': ('claude_cli', 'detailed', False)} planner/judge/optimizer: gpt-6.3-astra; candidate: https://github.com/arjunprabhulal/agent-skills/blob/42dd24080fce6d731d00e2a1134f398c3da4171b/skills/docs/plain-language/SKILL.md
batch a6b8e8c6d4e440558c5523107e515a88 dev 761474add9d6645370bac4171ecf8109ab3bd3d302b3692ccad5a68fe21f03a1
A fa6953dc38714274a597e164283ea39f claude-haiku-5-5 gpt-6.3-astra detailed True
A plan:first success 5275 ms None
A fetch:a1ce56bdbd7d958cfd420c50 success 10 ms None
A edit:dev:d1:none success 7209 ms claude-haiku-5-5
A judge:dev:d1:none success 11509 ms None
A edit:dev:d1:p1 success 8074 ms claude-haiku-5-5
A judge:dev:d1:p1 success 12414 ms None
A edit:dev:d2:p1 success 8313 ms claude-haiku-5-5
A judge:dev:d2:p1 success 11234 ms None
A edit:dev:d2:none success 6534 ms claude-haiku-5-5
A judge:dev:d2:none success 10315 ms None
A edit:dev:d3:none success 4220 ms claude-haiku-5-5
A judge:dev:d3:none success 11575 ms None
A edit:dev:d3:p1 success 9052 ms claude-haiku-5-5
A judge:dev:d3:p1 success 11010 ms None
A optimize:1 success 13768 ms None
A save:1 success 7 ms None
A edit:dev:d1:v-1283d8eb62af89a9 success 7671 ms claude-haiku-5-5
[… 69줄 생략 …]
C judge:dev:d3:v-e29cca8133e26baf success 13115 ms None
C export success 8 ms None
C WAITING_REVIEW 9 23 none
D eb8c9d575aaa44d499e4481f5042de93 claude-haiku-5-5 gpt-6.3-astra detailed False
D plan:first success 5192 ms None
D fetch:a1ce56bdbd7d958cfd420c50 success 9 ms None
D edit:dev:d1:none success 7376 ms claude-haiku-5-5
D judge:dev:d1:none success 10611 ms None
D edit:dev:d1:p1 success 5745 ms claude-haiku-5-5
D judge:dev:d1:p1 success 11116 ms None
D edit:dev:d2:p1 success 9598 ms claude-haiku-5-5
D judge:dev:d2:p1 success 10887 ms None
D edit:dev:d2:none success 3553 ms claude-haiku-5-5
D judge:dev:d2:none success 12309 ms None
D edit:dev:d3:none success 3949 ms claude-haiku-5-5
D judge:dev:d3:none success 11412 ms None
D edit:dev:d3:p1 success 7932 ms claude-haiku-5-5
D judge:dev:d3:p1 success 10751 ms None
D export success 8 ms None
D WAITING_REVIEW 6 15 p1
```

생략 구간에 `B edit:dev:d2:v-42919d007010d9c0 failed 12721 ms None`가 있다. [B 원본](../runs/matrix/a6b8e8c6d4e440558c5523107e515a88/B-0da5c5818efa4f5e891e1906a357650e/benchmark.json)의 상태 코드는 `tool_use_detected`다. 응답을 폐기했고 추가 호출로 채우지 않았다.

### 공통 6건과 개선 포함 전체 · 추가 모델 호출 없음

```powershell
.\.venv\Scripts\python.exe -B -m experiments.summary matrix a6b8e8c6d4e440558c5523107e515a88
```

```text
# 개발 문제의 설정별 실측

같은 비교: 무스킬·공개 원본 각각 3개. 전체는 개발 개선안까지 포함합니다. 평가·계획·개선은 같은 Codex 요청 ID로 고정했습니다. 실제 청구액은 미확인입니다.

| 조건 | 도구 오선택 | 공통 통과 | 공통 의미 | 공통 평균 글자 | 전체 정상 편집 | 전체 통과 | 미판정 | 위반 | 호출 | 관측 토큰 | 시간(초) | 추천 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| [A](A-fa6953dc38714274a597e164283ea39f/benchmark.json) | 0/1 | 3/6 | 6/6 | 490.8 | 12/12 | 7/12 | 0 | 5 | 31 | 240523 | 253.956 | p1 |
| [B](B-0da5c5818efa4f5e891e1906a357650e/benchmark.json) | 0/1 | 0/6 | 5/6 | 518.3 | 11/12 | 3/11 | 1 | 8 | 30 | 224207 | 245.599 | v-b836ef175e21b7f3 |
| [C](C-34f0eba55ddc4ff5bf8aad9dd3d1b73a/benchmark.json) | 0/1 | 6/6 | 6/6 | 440.2 | 9/9 | 9/9 | 0 | 0 | 23 | 217773 | 215.710 | none |
| [D](D-eb8c9d575aaa44d499e4481f5042de93/benchmark.json) | 0/1 | 4/6 | 6/6 | 464.0 | 6/6 | 4/6 | 0 | 2 | 15 | 112564 | 110.971 | p1 |
```

## 3일차 · 브라우저와 로컬 수용 조건

### 로컬 수용 시나리오 5개

| 시나리오 | 자동 검사 | 실제 확인 범위 |
|---|---|---|
| N1 공개 원본 3개로 전체 흐름 | 됨 | 실브라우저에서 계획 승인, 개발, 동결, 최종 20칸 처리, 보고서와 ZIP까지 됨. 5칸은 도구 흔적으로 미판정. 추천은 보류, 실제 사용자의 최종 결정은 **안 됨**. 채택 클릭은 모의 시험에서만 확인. |
| N2 개선이 열세면 기존안 추천 | 됨 | 강제로 열세인 개선안을 넣은 회귀 시험 통과. 실제 개발 A는 원본, C는 무스킬 추천. 최종의 결측을 이 결과로 채우지 않음. |
| E1 강제 종료 후 재개 | 됨 | 별도 프로세스 종료 뒤 첫 성공은 재사용, 진행 중인 둘째는 unknown으로 정지. 수동 확인 뒤 재호출 없이 다음 단계. 모의 공급자. |
| E2 비용·호출 한도 | 됨 | 모의 공급자 전체 한도 4회에서 5회차 차단 및 부분 보고서. 별도 상태 검사에서 편집 39회차, 전체 101회차, 20분 초과, 추가 지출 양수·미확인 차단. |
| E3 허가 불명 제외 | 됨 | GitHub에서 lemonhall/asd-ste100-skill-zh의 SPDX NOASSERTION을 실제 확인. 원문을 비우고 격리한 파일을 서비스 시험에 재생. |

자동 검사 **5/5**는 실제 서비스의 무결점 운영이나 사용자의 채택을 뜻하지 않는다. [실제 최종 표](../runs/full/c5699acb2c554ad89b388ab42a7c7d44/summary.md)와 [개발 세팅별 표](../runs/matrix/a6b8e8c6d4e440558c5523107e515a88/summary.md)는 별개다.

### 실제 로컬 모델 · uvicorn 프로세스와 Chromium

```powershell
.\.venv\Scripts\python.exe -B -u -m experiments.browser --approved --confirm-final
```

```text
python -B -m uvicorn web.main:app --host 127.0.0.1 --port 7815 --workers 1 --no-access-log
GET / 200 Chromium 160.0.8195.19
WAITING_APPROVAL c5699acb2c554ad89b388ab42a7c7d44 3 pinned URLs
0.03 BENCHMARKING 1
7.32 BENCHMARKING 3
8.53 BENCHMARKING 4
10.96 BENCHMARKING 5
18.25 BENCHMARKING 6
29.17 BENCHMARKING 7
36.44 BENCHMARKING 8
47.32 BENCHMARKING 9
54.61 BENCHMARKING 10
66.76 BENCHMARKING 11
74.02 BENCHMARKING 12
86.18 BENCHMARKING 13
95.92 BENCHMARKING 14
108.05 BENCHMARKING 15
116.57 BENCHMARKING 16
128.73 BENCHMARKING 17
137.25 BENCHMARKING 18
[… 40줄 생략 …]
501.14 VALIDATING 55
514.52 VALIDATING 56
524.25 VALIDATING 57
537.59 VALIDATING 58
546.11 VALIDATING 59
558.27 VALIDATING 60
564.36 VALIDATING 61
575.28 VALIDATING 62
583.79 VALIDATING 63
597.16 VALIDATING 64
627.56 VALIDATING 65
648.22 VALIDATING 66
664.04 VALIDATING 67
673.77 VALIDATING 68
684.72 VALIDATING 69
694.45 VALIDATING 70
707.86 WAITING_REVIEW 71
Rendered outputs 35 errors []
verified c5699acb2c554ad89b388ab42a7c7d44 WAITING_REVIEW 71 35 hold
final rows 20 adoption pending user review
```

중간 동결 검증: `freeze verified fe6a7ad1237ea140b451a1e35c51d482ef792a12a3ad70c2b1c194d1cc6521bc candidates 5`. 최종 문제 첫 편집 전에 승인한 내용이다. `Rendered outputs 35`는 **오류 칸 포함 행 수**다. 29개만 정상 답과 판정이 있다. 결과는 [실행 로그](../runs/full/c5699acb2c554ad89b388ab42a7c7d44/browser.json)와 [보고서](../runs/full/c5699acb2c554ad89b388ab42a7c7d44/REPORT.md)에 있다.

### 실제 최종 결과 통계 · 추가 모델 호출 없음

```powershell
.\.venv\Scripts\python.exe -B -m experiments.summary full c5699acb2c554ad89b388ab42a7c7d44
```

```text
# 최종 4문제 비교

| 조건 | 통과 | 의미 | 미판정 | 평균 글자 | 편집 토큰 | 편집 시간(초) |
|---|---:|---:|---:|---:|---:|---:|
| none | 2/3 | 3/3 | 1 | 666.7 | 15250 | 32.499 |
| p1 | 2/4 | 4/4 | 0 | 603.0 | 30409 | 28.424 |
| p2 | 2/4 | 4/4 | 0 | 638.2 | 27989 | 25.683 |
| p3 | 2/2 | 2/2 | 2 | 558.0 | 27003 | 64.231 |
| v-bc961b786cdf76e6 | 1/2 | 2/2 | 2 | 761.0 | 13350 | 49.911 |

추천 ID: hold · 사용자 채택 아님.
세부 판정과 원문 결과: [benchmark.json](benchmark.json)
```

### 다운로드 파일과 보고서 구성품 바이트 대조

```powershell
@'
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import json
base=Path("runs/full/c5699acb2c554ad89b388ab42a7c7d44")
bundle=base/"bundle.zip"
assert not any(p.is_junction() or p.is_symlink() for p in [base,*base.parents,*base.iterdir()])
with ZipFile(bundle) as z:
    assert z.testzip() is None
    names=z.namelist()
    assert not set(names)-{"benchmark.json","REPORT.md","REVIEW-PROMPT.md","provenance.json","freeze.json"}
    assert "REPORT.md" in names and "benchmark.json" in names
    for n in names:
        assert z.read(n)==(base/n).read_bytes()
        print("ZIP identical",n)
print("bundle.zip",bundle.stat().st_size,sha256(bundle.read_bytes()).hexdigest())
s=json.loads((base/"summary.json").read_bytes())
assert sha256((base/"benchmark.json").read_bytes()).hexdigest()==s["sha256"]
assert s["freeze"]=="fe6a7ad1237ea140b451a1e35c51d482ef792a12a3ad70c2b1c194d1cc6521bc"
assert s["recommended"]=="hold" and s["tasks"]==35 and s["calls"]==71 and s["extra_attempts"]==0
print("verified counts",s["tasks"],s["calls"],s["recommended"])
'@ | .\.venv\Scripts\python.exe -B -
```

```text
ZIP identical REPORT.md
ZIP identical benchmark.json
ZIP identical provenance.json
ZIP identical REVIEW-PROMPT.md
bundle.zip 32436 450aa81b19909d90e59da181b8f743c7538f3deba9e6858c1bddc5f5e42dd874
verified counts 35 71 hold
```

### 실제 Chromium과 모의 모델 · 모바일 폭 390 및 데스크톱 1280

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\.work\pw"
.\.venv\Scripts\python.exe -B -u -m pytest -q -s -p no:cacheprovider --basetemp=.work/browser-integration --tb=short tests/test_service.py
```

```text
......fixture Chromium 160.0.8195.19 NEW width 390
fixture WAITING_APPROVAL
fixture PAUSED, reloading and resuming
fixture frozen before final 5 candidates
fixture WAITING_REVIEW width 1280; notes visible
fixture ZIP OK 38 tasks 85 calls
fixture COMPLETED, JS/HTTP errors: []
.
7 passed in 54.40s
```

[배포 설정 검사](../tests/test_deployment.py)는 로컬 구성 및 SQL 구조를 검증한다. 실제 Gemini API, Supabase 연결, 공개 접속, 원격 제출과 배포 후 재검증은 하지 않았다.

## 우편함 #4–#9 후속 · 2026-12-14

### 개발 d2의 승인된 단일 호출

```powershell
# 개인 구독·필수 캐시에 이번 진단만 승인된 환경에서 수행.
.\.venv\Scripts\python.exe -B -m experiments.claude_d2 --approved-live-d2
```

```text
case d2, variant v-bc961b786cdf76e6, reported claude-haiku-5-5
start 2026-12-14T04:06:29.890605+00:00, 7830 ms
success, num_turns=1, stop_reason=end_turn
permission_denials=[], structured_tool_trace=false
record runs/private/claude-d2/baseline.json
```

같은 파일로 재실행할 수 없다. 별도 승인받아 최대 두 호출을 허용했으나 실패가 재현되지 않아 **1회**만 사용했다. 문서와 로그에는 가린 요약만 적었다. 최종을 다시 실행하지 않았고 옛 B·최종 원본 SHA-256은 일치한다.

### 모의 EXAONE과 전체 회귀 검사

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\.work\pw"
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --basetemp=.work/mailbox-all-final2 --tb=short
```

```text
........................................................................ [ 30%]
........................................................................ [ 61%]
........................................................................ [ 91%]
...................                                                      [100%]
============================== warnings summary ===============================
.venv\Lib\site-packages\fastapi\testclient.py:1
  .\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
235 passed, 1 warning in 61.88s (0:01:01)
```

EXAONE의 정상 6회·429 차단·분/일 한도 헤더는 HTTP 모의 시험이다. **실제 호출 0회**. `python -B -m experiments.exaone`도 계획만 표시했다. 방문자·모델·최종 자료의 실제 외부 전송은 없다.

### SQLite와 키 없는 안내의 Chromium 화면 확인

로컬 uvicorn 테스트 서버, Gemini 자격 증명 미설정, 외부 URL 차단 후 실제 Chromium으로 폼 미노출과 고정 띠를 검증했다. 별도 HTTP 회귀 시험은 `tests/test_deployment.py`에 있다.

```text
Chromium no-key 390 width, banner sticky read-only, JS errors 0
Chromium no-key 1280 width, banner sticky read-only, JS errors 0
```

### 키 안전장치

공개 예시의 키는 빈칸, `.env`는 미추적·무열람, 원격 변경 없음. 실제 훅의 가짜 문자열 거부를 프로젝트의 별도 임시 Git 저장소에서 확인했다. 정상 변경은 기존 훅을 켠 채로 커밋한다.

```text
pre-commit blocks synthetic key-like line in isolated project scratch; no real secrets used
```
