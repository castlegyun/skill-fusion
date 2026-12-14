# Skill Fusion 실험 보고서

실험: fa6953dc38714274a597e164283ea39f · WAITING_REVIEW
유형: 실제 로컬 구독 CLI · claude_cli / claude-haiku-5-5

**추천:** p1
plain-language: 필수 조건 2/3건 통과. 같은 통과 수에서는 가독성, 이어서 짧은 지침을 우선했습니다. 이 표본에 한정한 잠정 추천입니다.


편집 12회 · 도구·모델 총 31회 · 253956 ms
추가 지출 설정(USD): 0.0 · 실제 청구액 미확인 · 구독료 별도
관측 토큰: 240523 (27호출) · 판정: gpt-6.3-astra

| 방식 | 필수 조건 통과 | 미판정 | 가독성(5점) |
|---|---:|---:|---:|
| plain-language | 2/3 | 0 | 5.0 |
| 개선안 1 | 2/3 | 0 | 4.67 |
| 무스킬 | 1/3 | 0 | 4.67 |

## 관찰과 다음 행동

- 선택: fetch_skill. 사용자가 별도 주소 1개를 승인했으므로 해당 후보만 읽는다.
- 계획에서 승인한 후보만 조회합니다.
- 1개 원본 확정
- 개발 문제에서 필수 위반을 발견해 보존 지침을 보완합니다.
- 첫 개선안의 미해결 위반을 근거로 한 번 더 수정합니다.
- 개선 1회와 후속 수정 1회를 마쳐 후보를 고정했습니다.

## 한계

- 표본이 작아 다른 모델·문서 전체로 일반화할 수 없습니다.
- 외부 스킬은 텍스트 원칙만 검토하며 스크립트·설치·외부 명령은 실행하지 않습니다.
- 두 CLI 모두 전역 지침의 영향을 받을 수 있습니다. 같은 공급자 안에서는 설정을 고정했지만 완벽한 격리나 공급자 간 동등성을 입증하지 않았습니다.
- 출력에 도구 사용 흔적이 있으면 실패 처리합니다. 완전한 도구 감사는 아닙니다.

## 실행 순서

| 순서 | 도구 | 목적 | 상태 | ms |
|---|---|---|---|---:|
| 1 | plan | 목표에 맞는 첫 도구 선택 | success | 5275 |
| 2 | fetch_skill | 버전·본문 무결성·재사용 권한 확인 | success | 10 |
| 3 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 7209 |
| 4 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11509 |
| 5 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 8074 |
| 6 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 12414 |
| 7 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 8313 |
| 8 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11234 |
| 9 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 6534 |
| 10 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 10315 |
| 11 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4220 |
| 12 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11575 |
| 13 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 9052 |
| 14 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11010 |
| 15 | optimize | 개발 관찰로 개선안 작성 | success | 13768 |
| 16 | save_variant | 개선안을 새 버전으로 저장 | success | 7 |
| 17 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 7671 |
| 18 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11860 |
| 19 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 5008 |
| 20 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11370 |
| 21 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4169 |
| 22 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 11164 |
| 23 | optimize | 개발 관찰로 개선안 작성 | success | 13811 |
| 24 | save_variant | 개선안을 새 버전으로 저장 | success | 7 |
| 25 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 7849 |
| 26 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 13003 |
| 27 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 9211 |
| 28 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 12031 |
| 29 | run_task | 같은 편집 요청에서 지침의 효과 측정 | success | 4171 |
| 30 | evaluate_result | 후보명을 가린 채 보존 조건과 의미 검사 | success | 10972 |
| 31 | export_result | 보고서와 허용된 파일 내보내기 | success | 8 |

실제 출력과 각 판정의 근거는 benchmark.json에서 확인할 수 있습니다.
