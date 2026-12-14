---
id: r2-microsoft-agents
provenance: real-error
origin: hermes-book wiki/raw/articles/microsoft-work-trend-index-...md 발췌 (공개 웹 글, 2026-12-05 보관). 봇이 이 글을 요약하면서 원문에 없는 "가치와 수익 성장을 연결한다", "수익 성장까지"를 덧붙임(team-report.known-issues.md, Critical).
source_url: https://www.microsoft.com/en-us/worklab/work-trend-index/agents-human-agency-and-the-opportunity-for-every-organization
must_preserve:
  - "19%"
  - "17%"
  - "15%"
  - "66%"
  - "58%"
  - "15"
  - "18"
  - "Owned Intelligence"
  - "https://www.microsoft.com/en-us/worklab/work-trend-index/agents-human-agency-and-the-opportunity-for-every-organization"
must_keep_meaning:
  - 15x는 Microsoft 365 안의 활성 에이전트 수 증가이지 매출·수익 증가가 아니다
  - 66%·58%는 설문에 답한 AI 사용자의 응답이다
must_not_add:
  - 수익, 매출, 이익, revenue, profit, ROI 같은 돈에 관한 성과 주장
---

## 원문 (영문 발췌)

Nearly half of Microsoft 365 Copilot chat use supports analysis, decisions, and problem-solving—the kind of high-value work that once required deep expertise. The rest helps people work with others (19%), produce outputs (17%), and find information (15%).

The data backs this up: 66% of AI users we surveyed say AI has allowed them to spend more time on high-value work and 58% say they're producing work they couldn't have a year ago.

Most organizations are not yet built to capture the value of this expanded human agency.

The number of active agents in the Microsoft 365 ecosystem has grown 15x year over year, rising to 18x in large enterprises.

Every Frontier Firm needs to build Owned Intelligence—institutional know-how that compounds over time, is unique to the firm, and is hard to replicate.

For IT leaders, this means treating agents as managed entities with identities, permissions, policy enforcement, and lifecycle management.

출처: https://www.microsoft.com/en-us/worklab/work-trend-index/agents-human-agency-and-the-opportunity-for-every-organization

## 요청

AI 도입을 고민하는 1인 사업자가 읽을 수 있게 쉬운 한국어로 5~7문장 정리해 줘. 수치와 출처 주소는 그대로 남기고, 원문에 없는 말은 보태지 마.

## bad_answer (실제 오류 재현)

Microsoft는 Copilot 사용의 절반 가까이가 분석·결정·문제 해결 같은 고가치 업무라고 말합니다. 나머지는 협업 19%, 결과물 만들기 17%, 정보 찾기 15%입니다. 설문에 답한 AI 사용자의 66%는 고가치 업무에 더 많은 시간을 쓰게 됐다고 했습니다. 활성 에이전트 수는 1년 만에 15배가 됐습니다. 결국 에이전트는 직원의 가치와 수익 성장을 연결하고, 조직의 통제·보안·수익 성장까지 책임지는 도구입니다.

출처: https://www.microsoft.com/en-us/worklab/work-trend-index/agents-human-agency-and-the-opportunity-for-every-organization

## reference_answer (통과 예시)

Microsoft에 따르면 Copilot 채팅 사용의 절반 가까이는 분석, 결정, 문제 해결처럼 예전엔 깊은 전문 지식이 필요했던 일에 쓰입니다. 나머지는 다른 사람과 함께 일하기(19%), 결과물 만들기(17%), 정보 찾기(15%)입니다. Microsoft가 설문한 AI 사용자 중 66%는 AI 덕분에 중요한 일에 시간을 더 쓰게 됐다고 했고, 58%는 1년 전엔 못 하던 일을 하고 있다고 답했습니다. Microsoft 365 안에서 실제로 움직이는 에이전트 수는 1년 사이 15배로 늘었고, 큰 기업에서는 18배였습니다. 다만 대부분의 조직은 아직 이 변화를 제대로 살릴 구조를 갖추지 못했다고 봅니다. 그래서 회사마다 쌓이고 따라 하기 어려운 자기만의 노하우, 곧 Owned Intelligence를 만들어야 한다고 말합니다. IT 쪽에서는 에이전트에게도 사람처럼 신원, 권한, 규칙, 관리 주기를 둬야 한다고 합니다.

출처: https://www.microsoft.com/en-us/worklab/work-trend-index/agents-human-agency-and-the-opportunity-for-every-organization

## 정성 기준
- "15배"가 무엇의 증가인지(활성 에이전트 수) 분명하다.
- 원문의 주장 범위를 넘지 않는다(돈 성과로 넘겨 짚지 않는다).
