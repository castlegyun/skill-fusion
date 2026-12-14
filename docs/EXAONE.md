# EXAONE 개인 로컬 비교

2026-12-14 13:02 KST 사용자 승인: 표준 공급자 세 개와 공개 체험 흐름은 그대로 둔다. 별도 개인 로컬 진입점 코드와 합성 HTTP 검증까지만 한다. 이번 작업의 실제 EXAONE 호출은 **0회**다. 키 생성·조회·등록, 공개 제공, 실제 모델 통과 수는 검증하지 않았다.

## 확인한 공식 문서

- [K-EXAONE 요청·응답](https://docs.exaone.ai/en/docs/k-exaone): `POST https://api.exaone.ai/v1/chat/completions`, 모델 `k-exaone`, reasoning은 항상 활성화된다. 이 예비 비교는 `reasoning_effort=low`로 고정한다. 최종 답인 `message.content`만 받는다. 추론 과정(`message.reasoning_content`)은 표시하거나 기록하지 않는다.
- [모델 안내](https://docs.exaone.ai/en/docs/models): 한국어·영어 텍스트 모델. 실제 편집 성능은 미확인이다.
- [인증](https://docs.exaone.ai/en/docs/authentication)과 [이용약관](https://docs.exaone.ai/ko/terms/terms-of-service) 제2·3·7·9조: 제3자에게 호출을 제공하지 않는 비상업적 개인 사용으로 제한한다. 키 공유 금지, 30일 만료, 입력·출력의 학습 사용 가능성이 있다. Render·공개 폼·다른 사람의 구독 및 API 프록시 대상이 아니다. 개인 자료·업무 문서·사용자 입력·최종 문제는 보내지 않는다.
- [변경 기록](https://docs.exaone.ai/en/docs/changelog), [요청 한도](https://docs.exaone.ai/en/docs/rate-limits), [오류 코드](https://docs.exaone.ai/en/docs/error-codes): 확인 시 변경 기록은 무료라고 안내했다. 사용자의 분·일별 실제 할당량과 청구는 확인하지 않았다. 실제 실행 전에 현행 무료 조건을 다시 확인하고 별도 승인한다. 401/403은 인증·권한, 429는 한도 초과로 기록하고 멈춘다. 응답 불명과 실패를 자동으로 재시도하지 않는다.

## 실행 계획을 읽는 법

```powershell
.\.venv\Scripts\python.exe -B -m experiments.exaone
```

이 명령은 **계획만** 출력한다. 실험은 고정 SHA의 합성 개발 3문제 × 무스킬·MIT 공개 원본 plain-language = 최대 6회, 단독 로컬, 별도 승인된 무료 확인을 전제로 한다. 플랜·개선·익명 모델 판정을 추가로 호출하지 않는다. 숫자·URL·인용의 고정 검사만 표에 표시한다. 의미·가독성 칸은 독립 평가 없이 만들지 않는다.

실제 승인 이후에만 사용자가 자신의 프로세스 환경에 키를 넣는다. 비밀 파일 `.env`를 열거나 출력·복사하지 않으며 코드도 그 파일을 읽지 않는다. CLI는 사용자 런처가 이미 넣은 `EXAONE_API_KEY` 환경변수만 사용한다. 없는 경우 전송하지 않는다. 시험 자료 확인·조건 동의·무료 범위 확인을 대체하는 플래그나 웹 기능은 없다. 실제 시도는 로컬에서만 별도 기록하고 자동 재호출하지 않는다. 응답의 실제 모델 ID와 확인 가능한 분·일 요청 한도 숫자만 보관한다. 인증 실패나 한도 차단 뒤 남은 칸은 미실행으로 표시한다. **실측하지 않은 결과를 기존 A–D 표에 추가하지 않는다.** 실제 6건이 끝난 뒤에도 평가 방식 차이를 표시한다.

출처 확인 시각: 2026-12-14 13:00~13:03 KST. 공식 안내가 바뀌면 지금의 무료·사용 가능 상태로 가정하지 않는다.
