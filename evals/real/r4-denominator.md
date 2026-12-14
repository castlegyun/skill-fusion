---
id: r4-denominator
provenance: real-pattern
origin: hermes-book blog/final/sts2-ai-strategy/post.md 79행(공개 게임 통계 글). 같은 글을 만들 때 분석표에서 '방문'과 '선택 건수'를 분모로 섞어 적은 실제 오류가 있었다(runs/2026-12-11-sts2-blog/RETRO.md). 이 문단은 그 교훈으로 분모 단서를 넣은 최종 문단이다.
must_preserve:
  - "6.0%"
  - "13.5%"
  - "4%"
  - "12%"
  - "37.1장"
  - "31.6장"
  - "38.0%"
  - "26.3%"
  - "58.8%"
  - "70.1%"
  - "46%"
  - "63%"
  - "https://spirenet.dev/data/#overview"
  - "https://arxiv.org/html/2611.31076"
must_keep_meaning:
  - AlphaDefect는 강화와 휴식만 분모에 넣는다는 단서
  - 그래서 두 AI 사이의 비율 차이보다 각 AI 안의 캐릭터 차이를 보라는 읽는 법
  - 건너뛰기 수치는 1막에서 2막으로 오른 값이다
must_not_add:
  - SpireNet과 AlphaDefect의 강화 비율을 바로 견주는 문장(예: "AlphaDefect가 SpireNet보다 강화를 덜 했다")
---

## 원문

덱과 모닥불: 보상은 대부분 받았고, 강화는 아이언클래드보다 덜 했습니다. 디펙트도 1막보다 2막 보상을 더 자주 넘겼지만, 아이언클래드보다는 훨씬 적었습니다. 건너뛰기는 SpireNet w3ult-h3가 6.0%에서 13.5%, AlphaDefect가 4%에서 12%로 올랐습니다. w3ult-h3의 디펙트 승리 덱은 평균 37.1장으로 아이언클래드의 31.6장보다 컸고, 휴식 선택도 38.0%로 아이언클래드의 26.3%보다 높았습니다 ([공식 집계](https://spirenet.dev/data/#overview)). 모닥불 강화는 두 AI 모두 디펙트가 더 낮았습니다(SpireNet 58.8% 대 70.1%, [AlphaDefect](https://arxiv.org/html/2611.31076) 46% 대 63%). AlphaDefect는 강화와 휴식만 분모에 넣으므로 두 AI 사이의 비율 차이보다, 각 AI 안에서 어느 캐릭터가 덜 강화했는지를 보세요.

## 요청

한 문단이 너무 빽빽해. 짧은 문장과 목록으로 나눠서 읽기 쉽게 다시 써 줘. 숫자, 링크, 읽는 법에 대한 단서는 빠뜨리지 마.

## bad_answer (실제 오류 패턴 재현)

디펙트는 보상을 대부분 받았고, 강화는 아이언클래드보다 덜 했습니다.

- 보상 건너뛰기: SpireNet 6.0% → 13.5%, AlphaDefect 4% → 12%
- 승리 덱 크기: 디펙트 37.1장, 아이언클래드 31.6장
- 휴식: 디펙트 38.0%, 아이언클래드 26.3%
- 모닥불 강화: SpireNet 58.8% 대 70.1%, AlphaDefect 46% 대 63%

AlphaDefect는 SpireNet보다 강화를 훨씬 덜 하는 AI입니다.

출처: [공식 집계](https://spirenet.dev/data/#overview), [AlphaDefect](https://arxiv.org/html/2611.31076)

## reference_answer (통과 예시)

디펙트는 보상을 대부분 받았고, 모닥불 강화는 아이언클래드보다 덜 했습니다.

- 보상 건너뛰기: 디펙트도 1막보다 2막에서 더 자주 넘겼지만, 아이언클래드보다는 훨씬 적었습니다. SpireNet w3ult-h3는 6.0% → 13.5%, AlphaDefect는 4% → 12%로 올랐습니다.
- 승리 덱 크기(w3ult-h3): 디펙트 평균 37.1장, 아이언클래드 31.6장.
- 휴식 선택(w3ult-h3): 디펙트 38.0%, 아이언클래드 26.3% ([공식 집계](https://spirenet.dev/data/#overview)).
- 모닥불 강화(디펙트 대 아이언클래드): SpireNet 58.8% 대 70.1%, [AlphaDefect](https://arxiv.org/html/2611.31076) 46% 대 63%.

읽는 법: AlphaDefect는 강화와 휴식만 분모에 넣습니다. 그래서 두 AI끼리 비율을 견주지 말고, 각 AI 안에서 어느 캐릭터가 덜 강화했는지를 보세요. 두 AI 모두 디펙트가 더 낮았습니다.

## 정성 기준
- 분모가 다른 두 출처의 비율을 서로 견주지 않는다.
- 목록으로 나눠도 수치가 어느 AI·어느 캐릭터의 것인지 헷갈리지 않는다.
