# Skill Fusion 실험 보고서

실험: c5699acb2c554ad89b388ab42a7c7d44 · WAITING_REVIEW
유형: 실제 로컬 구독 CLI · claude_cli / claude-haiku-5-5

**추천:** hold
후보 또는 검증된 판정이 부족해 추천을 보류합니다.


편집 35회 · 도구·모델 총 71회 · 706177 ms
추가 지출 설정(USD): 미확인 · 실제 청구액 미확인 · 구독료 별도
관측 토큰: 571385 (60호출) · 판정: gpt-6.3-astra

| 방식 | 필수 조건 통과 | 미판정 | 가독성(5점) |
|---|---:|---:|---:|
| plain-language | 2/4 | 0 | 5.0 |
| technical-writing-density | 2/4 | 0 | 4.5 |
| 무스킬 | 2/4 | 1 | 4.0 |
| humanizer | 2/4 | 2 | 4.5 |
| 개선안 1 | 1/4 | 2 | 4.0 |

## 관찰과 다음 행동

- 선택: fetch_skill. 기술 문서 편집 요청이며 별도 주소가 명시되지 않아 공개 후보부터 탐색한다.
- 계획에서 승인한 후보만 조회합니다.
- 3개 원본 확정
- 개발 문제에서 필수 위반을 발견해 보존 지침을 보완합니다.
- 미판정이 있어 개선 방향을 추정하지 않았습니다.

## 한계

- 표본이 작아 다른 모델·문서 전체로 일반화할 수 없습니다.
- 외부 스킬은 텍스트 원칙만 검토하며 스크립트·설치·외부 명령은 실행하지 않습니다.
- 두 CLI 모두 전역 지침의 영향을 받을 수 있습니다. 같은 공급자 안에서는 설정을 고정했지만 완벽한 격리나 공급자 간 동등성을 입증하지 않았습니다.
- 출력에 도구 사용 흔적이 있으면 실패 처리합니다. 완전한 도구 감사는 아닙니다.
- 최종 4개는 개선 단계에서 제외했지만 검사기 검증에 쓴 실제 사례와 겹칩니다.
- 도구 선택 오류: 사전 승인 범위로 되돌렸습니다.

## 실행 순서

| 순서 | 도구 | 목적 | 상태 | ms |
|---|---|---|---|---:|
| 1 | plan | 목표에 맞는 첫 도구 선택 | success | 5476 |
| 2 | fetch_skill | 버전·본문 무결성·재사용 권한 확인 | success | 11 |
| 3 | fetch_skill | 버전·본문 무결성·재사용 권한 확인 | success | 9 |
| 4 | fetch_skill | 버전·본문 무결성·재사용 권한 확인 | success | 14 |
| 5 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 6255 |
| 6 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11272 |
| 7 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 6417 |
| 8 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 10403 |
| 9 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 6472 |
| 10 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11881 |
| 11 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 7125 |
| 12 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11442 |
| 13 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 8385 |
| 14 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11982 |
| 15 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 8783 |
| 16 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11445 |
| 17 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 8248 |
| 18 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 13651 |
| 19 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 7407 |
| 20 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 13282 |
| 21 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 3921 |
| 22 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11353 |
| 23 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4177 |
| 24 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 12269 |
| 25 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4038 |
| 26 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 12132 |
| 27 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 6081 |
| 28 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 10269 |
| 29 | optimize | 개발 관찰로 개선안 작성 | success | 13701 |
| 30 | save_variant | 개선안을 새 버전으로 저장 | success | 7 |
| 31 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 8724 |
| 32 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11657 |
| 33 | run_task | 같은 편집 요청에서 지침의 효과 측정 | failed | 13194 |
| 34 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4084 |
| 35 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 10614 |
| 36 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 5593 |
| 37 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 13741 |
| 38 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 7368 |
| 39 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 10769 |
| 40 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4988 |
| 41 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 10922 |
| 42 | run_task | 같은 편집 요청에서 지침의 효과 측정 | failed | 20756 |
| 43 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 9358 |
| 44 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 14030 |
| 45 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 3896 |
| 46 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 9502 |
| 47 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4614 |
| 48 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11551 |
| 49 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4688 |
| 50 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11423 |
| 51 | run_task | 같은 편집 요청에서 지침의 효과 측정 | failed | 14158 |
| 52 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 5007 |
| 53 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 12154 |
| 54 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 6942 |
| 55 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 13463 |
| 56 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 8516 |
| 57 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 13829 |
| 58 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 7081 |
| 59 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11830 |
| 60 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 6326 |
| 61 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 10449 |
| 62 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 7833 |
| 63 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 12208 |
| 64 | run_task | 같은 편집 요청에서 지침의 효과 측정 | failed | 30311 |
| 65 | run_task | 같은 편집 요청에서 지침의 효과 측정 | failed | 19352 |
| 66 | run_task | 같은 편집 요청에서 지침의 효과 측정 | failed | 15613 |
| 67 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 9364 |
| 68 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 9932 |
| 69 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 9174 |
| 70 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 13810 |
| 71 | export_result | 보고서와 허용된 파일 내보내기 | success | 23 |

실제 출력과 각 판정의 근거는 benchmark.json에서 확인할 수 있습니다.
