# Skill Fusion 실험 보고서

실험: 5daed9b6ff304506a932ca2102f8b52e · PAUSED
유형: 실제 로컬 구독 CLI · claude_cli / claude-haiku-5-5

**추천:** hold

편지 #3: 인용 모양 판정 개정으로 구판 배치 중단

편집 11회 · 도구·모델 총 27회 · 211860 ms
추가 비용(USD): 0.0 · 구독료 별도

| 방식 | 필수 조건 통과 | 미판정 | 가독성(5점) |
|---|---:|---:|---:|

## 관찰과 다음 행동

- 선택: fetch_skill. 사용자가 지정한 주소가 1개이므로 해당 후보만 읽는다.
- 계획에서 승인한 후보만 조회합니다.
- 1개 원본 확정
- 개발 문제에서 필수 위반을 발견해 보존 지침을 보완합니다.
- 첫 개선안의 미해결 위반을 근거로 한 번 더 수정합니다.

## 한계

- 표본이 작아 다른 모델·문서 전체로 일반화할 수 없습니다.
- 외부 스킬은 텍스트 원칙만 검토하며 스크립트·설치·외부 명령은 실행하지 않습니다.
- 두 CLI 모두 전역 지침의 영향을 받을 수 있습니다. 같은 공급자 안에서는 설정을 고정했지만 완벽한 격리나 공급자 간 동등성을 입증하지 않았습니다.
- 출력에 도구 사용 흔적이 있으면 실패 처리합니다. 완전한 도구 감사는 아닙니다.

## 실행 순서

| 순서 | 도구 | 목적 | 상태 | ms |
|---|---|---|---|---:|
| 1 | plan | 목표에 맞는 첫 도구 선택 | success | 5201 |
| 2 | fetch_skill | 버전·본문 무결성·재사용 권한 확인 | success | 11 |
| 3 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 7142 |
| 4 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 12554 |
| 5 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 8633 |
| 6 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 10933 |
| 7 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 3973 |
| 8 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11915 |
| 9 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 7265 |
| 10 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11025 |
| 11 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 5629 |
| 12 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11595 |
| 13 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 8536 |
| 14 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 10215 |
| 15 | optimize | 개발 관찰로 개선안 작성 | success | 11697 |
| 16 | save_variant | 개선안을 새 버전으로 저장 | success | 7 |
| 17 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 3286 |
| 18 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 14148 |
| 19 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4137 |
| 20 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 9942 |
| 21 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 3953 |
| 22 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11635 |
| 23 | optimize | 개발 관찰로 개선안 작성 | success | 13317 |
| 24 | save_variant | 개선안을 새 버전으로 저장 | success | 8 |
| 25 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 8876 |
| 26 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11299 |
| 27 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4048 |

실제 출력과 각 판정의 근거는 benchmark.json에서 확인할 수 있습니다.
