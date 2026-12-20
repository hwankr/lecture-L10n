---
version: 1
slug: "web-static-index-html"
primary_target: "web/static/index.html"
related_targets: ["web/static/app.js","web/static/style.css"]
---

# Surface brief: 강의 현지화 웹 (web/static)

Scope: 차시 목록, 새 차시, 차시 하나. 세 화면 모두 web/static/index.html + app.js + style.css.
Mode: Operate.
Audience: 연구팀과 교수·조교 (PRODUCT.md).
Job: 입력 올리기, 실행·멈추기, 진행 상태 읽기, 결과 받기.
Constraints: 기능·문구·API 그대로. 빌드 없음. 흰 바탕만, 다크 모드 없음.

## Direction contract

- THESIS: 은행 앱이 송금 진행을 보여 주듯, 차시 하나의 진행을 숫자와 막대 하나로 또렷하게 보여 준다. 연구 도구의 회색 상자·테두리 투성이 화면을 거부한다.
- OWN-WORLD: 흰 바탕, 회색 단계(#f2f4f6 채움, #e5e8eb 선)와 짙은 남색 글자, 파란 강조 하나. 테두리 대신 회색 채움과 넉넉한 여백으로 묶는다. 둥근 12px 버튼(채움/연한 회색), 회색으로 채운 입력칸, 알약 모양 세그먼트 탭, 숫자는 고정폭 숫자.
- STORY: 목록에서 어느 차시가 어디까지 왔는지 한눈에 보고, 차시에 들어가 진행률과 지금 단계를 읽고, 실행하거나 멈추고, 끝나면 결과를 재생·내려받는다.
- FIRST VIEWPORT: 상단 흰 막대(브랜드 왼쪽, 메뉴 오른쪽). 차시 화면은 큰 제목(차시 이름+상태) 아래 진행률 숫자와 굵은 진행 막대, 오른쪽에 주 동작 버튼. 목록은 큰 제목과 새 차시 버튼, 그 아래 줄 목록.
- FORM: seed: none (pinned) "흰색 배경에 깔끔 담백 핀테크 느낌으로"
- FINISH: "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
