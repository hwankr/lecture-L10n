---
name: 강의 현지화
description: 한국어 강의 영상·강의자료를 영어로 옮기는 실행을 올리고, 지켜보고, 결과를 받는 흰 화면.
colors:
  bg: "#ffffff"
  surface: "#f9fafb"
  fill: "#f2f4f6"
  fill-hover: "#e8ebee"
  line: "#eef0f3"
  line-strong: "#e3e7eb"
  idle: "#e5e8eb"
  text: "#191f28"
  text-2: "#4e5968"
  muted: "#5f6b78"
  faint: "#b0b8c1"
  accent: "#2563eb"
  accent-hover: "#1d4fd8"
  accent-soft: "#edf3ff"
  accent-ink: "#1a47c4"
  ok: "#0b7a52"
  ok-soft: "#e8f6ef"
  warn: "#a8530a"
  warn-soft: "#fff5e6"
  err: "#d12a3c"
  err-soft: "#fff0f1"
typography:
  display:
    fontFamily: "Pretendard Variable, Pretendard, -apple-system, Apple SD Gothic Neo, Malgun Gothic, Segoe UI, system-ui, sans-serif"
    fontSize: "26px"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.025em"
  figure:
    fontFamily: "Pretendard Variable, Pretendard, sans-serif"
    fontSize: "28px"
    fontWeight: 700
    letterSpacing: "-0.03em"
    fontFeature: "\"tnum\""
  headline:
    fontFamily: "Pretendard Variable, Pretendard, sans-serif"
    fontSize: "17px"
    fontWeight: 700
    lineHeight: 1.4
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Pretendard Variable, Pretendard, sans-serif"
    fontSize: "16px"
    fontWeight: 700
    letterSpacing: "-0.015em"
  body:
    fontFamily: "Pretendard Variable, Pretendard, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.6
    letterSpacing: "-0.005em"
    fontFeature: "\"tnum\""
  label:
    fontFamily: "Pretendard Variable, Pretendard, sans-serif"
    fontSize: "13px"
    fontWeight: 600
    letterSpacing: "-0.01em"
  mono:
    fontFamily: "ui-monospace, Cascadia Mono, Consolas, D2Coding, monospace"
    fontSize: "13px"
    letterSpacing: "0"
rounded:
  xs: "6px"
  badge: "8px"
  control: "10px"
  sm: "12px"
  notice: "14px"
  md: "16px"
  pill: "99px"
spacing:
  xs: "8px"
  sm: "12px"
  md: "16px"
  lg: "24px"
  xl: "28px"
  section: "48px"
components:
  button:
    backgroundColor: "{colors.fill}"
    textColor: "{colors.text-2}"
    rounded: "{rounded.sm}"
    height: "44px"
    padding: "0 18px"
  button-hover:
    backgroundColor: "{colors.fill-hover}"
    textColor: "{colors.text}"
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.bg}"
    rounded: "{rounded.sm}"
    height: "44px"
    padding: "0 18px"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
  button-danger:
    backgroundColor: "{colors.err-soft}"
    textColor: "{colors.err}"
    rounded: "{rounded.sm}"
    height: "44px"
    padding: "0 18px"
  button-small:
    rounded: "{rounded.control}"
    height: "34px"
    padding: "0 12px"
  input:
    backgroundColor: "{colors.fill}"
    textColor: "{colors.text}"
    rounded: "{rounded.sm}"
    height: "50px"
    padding: "0 16px"
  input-focus:
    backgroundColor: "{colors.bg}"
  badge:
    backgroundColor: "{colors.fill}"
    textColor: "{colors.text-2}"
    typography: "{typography.label}"
    rounded: "{rounded.badge}"
    height: "26px"
    padding: "0 10px"
  badge-running:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.accent-ink}"
  badge-done:
    backgroundColor: "{colors.ok-soft}"
    textColor: "{colors.ok}"
  badge-failed:
    backgroundColor: "{colors.err-soft}"
    textColor: "{colors.err}"
  badge-stopped:
    backgroundColor: "{colors.warn-soft}"
    textColor: "{colors.warn}"
  progress-panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.md}"
    padding: "24px"
  meter:
    backgroundColor: "{colors.idle}"
    rounded: "{rounded.pill}"
    height: "6px"
  segmented-tabs:
    backgroundColor: "{colors.fill}"
    rounded: "{rounded.sm}"
    padding: "3px"
  notice:
    backgroundColor: "{colors.fill}"
    textColor: "{colors.text}"
    rounded: "{rounded.notice}"
    padding: "18px 20px"
---

# Design System: 강의 현지화

## Overview

**Creative North Star: "The Transfer Tracker"**

은행 앱이 송금 한 건의 진행을 보여 주듯, 차시 하나가 어디까지 왔는지를 큰 숫자 하나와 굵은 막대 하나로 보여 준다. 흰 바탕 위에 회색 단계와 짙은 남색 글자, 파란색 하나만 있다. 묶음은 테두리 상자가 아니라 회색 채움과 넉넉한 여백이 만든다.

화면을 보는 사람은 연구팀과, 기술을 잘 모르는 교수·조교다. 그래서 상태는 색 이름이 아니라 한국어 낱말이 달린 알약(배지)으로 말하고, 숫자는 고정폭 숫자로 흔들리지 않게 둔다. 로그 같은 세부는 한 겹 들어간 회색 판 안에 가둔다.

거부하는 것: 이전의 누런 바탕, 연구 도구식 회색 테두리 상자 투성이 화면, 다크 모드 자동 전환.

**Key Characteristics:**
- 흰 바탕만 (`color-scheme: light`), 다크 모드 없음.
- 강조색은 파랑 하나; 상태색(초록·주황·빨강)은 배지·막대·글자에만.
- 테두리 대신 채움: 입력칸, 보조 버튼, 알림, 진행 요약이 모두 회색 채움 위에 놓인다.
- 둥근 모서리 12–16px, 그림자는 세그먼트 탭의 흰 조각에만.
- Pretendard 한 가족, 숫자는 tabular-nums, 한국어 줄바꿈은 `keep-all`.

## Colors

흰 바탕과 쿨그레이 네 단계, 파란 강조 하나, 상태마다 짙은 글자색과 아주 연한 채움 한 쌍.

### Primary
- **Transfer Blue** (#2563eb): 주 동작 버튼, 진행 막대 채움, 링크, 포커스 링, 체크박스. 누르면 #1d4fd8.
- **Blue Wash / Blue Ink** (#edf3ff / #1a47c4): 실행 중·대기 중 배지, 지금 도는 단계 줄, 안내 알림. 연한 판 위 글자는 반드시 Blue Ink.

### Neutral
- **Paper** (#ffffff): 페이지 바탕, 포커스 받은 입력칸, 세그먼트 탭의 선택 조각.
- **Mist** (#f9fafb): 한 겹 들어간 곳 (진행 요약, 로그, 빈 영상 자리, 줄 hover).
- **Fill** (#f2f4f6 → hover #e8ebee): 입력칸, 보조 버튼, 기본 배지, 세그먼트 판, 기본 알림.
- **Hairline** (#eef0f3): 목록 줄 사이, 상단 막대 아래. 표 머리 아래만 #e3e7eb.
- **Idle Track** (#e5e8eb): 진행 막대의 빈 부분.
- **Navy Ink** (#191f28), **Slate** (#4e5968), **Muted** (#5f6b78): 본문, 보조 글자, 설명·메타. **Faint** (#b0b8c1)는 글자가 아닌 것(꺾쇠, 빈 칸)에만.

### Status
- **Done** #0b7a52 on #e8f6ef, **Stopped / Needs input** #a8530a on #fff5e6, **Failed / Error** #d12a3c on #fff0f1.

### Named Rules
**The One Blue Rule.** 파랑은 "할 수 있는 것"과 "지금 도는 것"에만 쓴다. 다른 강조색을 더하지 않는다.

**The Fill-Not-Frame Rule.** 묶음은 회색 채움(#f2f4f6, #f9fafb)과 여백으로 만든다. 상자 테두리는 쓰지 않고, 선은 목록 줄 사이 1px 머리카락 선(#eef0f3)뿐이다.

**The Paired Status Rule.** 상태색은 언제나 짙은 글자 + 같은 색조의 연한 채움 쌍으로 나온다. 연한 채움 위에 회색이나 검은 글자를 얹지 않는다.

## Typography

**Sans:** Pretendard Variable (Pretendard, -apple-system, Apple SD Gothic Neo, Malgun Gothic, Segoe UI, system-ui). 한국어 핀테크 앱의 담백한 고딕; 무게는 400/500/600/700, 자간은 크기가 클수록 조인다.
**Mono:** ui-monospace, Cascadia Mono, Consolas, D2Coding. 단계 이름과 로그에만.

### Hierarchy
- **Display** (700, 26px, 1.3, -0.025em; 640px 이하 23px): 화면 제목 하나. 차시 화면에서는 상태 배지가 제목 옆에 붙는다.
- **Figure** (700, 28px, -0.03em, tabular): 진행 요약의 "끝난 단계 수" 숫자. 화면에서 가장 큰 숫자는 이것 하나.
- **Headline** (700, 17px, 1.4, -0.015em): 구역 제목. 브랜드 글자도 같은 크기.
- **Title** (700, 16px): 목록의 차시 이름, 진행 요약의 "지금 단계".
- **Body** (400, 15px, 1.6, -0.005em, tabular-nums): 본문. 버튼·라벨은 같은 크기에 600.
- **Label** (600, 13px): 배지, 표 머리(500), 메타 설명(13.5–14px muted).
- **Mono** (13px; 로그·표 안에서는 12.5px).

**The Steady Digits Rule.** 모든 숫자는 tabular-nums로 둔다. 진행률이 바뀌어도 글자 폭이 흔들리지 않아야 한다.

## Layout

- 한 줄 960px 컨테이너, 좌우 24px (640px 이하 20px). 상단 막대는 60px, sticky, 같은 960px 열에 맞춘다.
- 본문 위 40px, 화면 머리 아래 28px, 구역 사이 48px. 목록 줄 안쪽 20px 16px.
- 차시 화면은 2열 격자(5fr : 7fr, 간격 48px); 820px 이하 1열.
- 차시 목록은 줄 격자(이름 · 상태 · 막대 · 설명 · 꺾쇠); 720px 이하 이름/상태/꺾쇠 한 줄 + 막대·설명 아래 줄.
- 단계 표는 640px 이하에서 표 머리를 숨기고 한 단계 = 두 줄 묶음 격자로 바뀐다.
- 새 차시 폼은 560px 폭 한 열, 라벨 사이 26px, 맨 아래 폭 전체 제출 버튼.

## Elevation & Depth

평평하다. 깊이는 채움의 밝기 단계(흰 → #f9fafb → #f2f4f6)로 만든다.

**Shadow Vocabulary**
- `0 1px 3px rgba(25, 31, 40, 0.1)`: 세그먼트 탭의 선택된 흰 조각.
- `0 1px 2px rgba(25, 31, 40, 0.08)`: 폼 안 파일 고르기 버튼의 흰 조각.
- `inset 0 0 0 2px var(--accent)`: 포커스 받은 입력칸 (오류는 같은 모양에 --err).
- 상단 막대는 그림자 대신 rgba(255,255,255,0.94) + blur(10px) + 1px 머리카락 선.

**The Lifted Chip Rule.** 그림자는 회색 판 위에 올라온 흰 조각에만 쓴다. 카드·버튼·알림에는 그림자가 없다.

## Shapes

- 버튼·입력칸·영상·로그·빈 자리 12px, 진행 요약 16px, 알림 14px, 폼 제출 버튼 14px.
- 작은 버튼·메뉴 링크·지금 단계 줄 10px, 배지 8px, 태그 6px, 막대 99px(완전 알약).
- 브랜드 표시는 18px 사각(5px 모서리)을 대각선으로 나눈 파란 두 칸: 두 언어가 겹친 표.
- 목록 꺾쇠는 2px 선 두 개를 45° 돌린 것, 색은 Faint → hover 때 Muted.

## Components

**Buttons.** 담백한 채움 알약. 높이 44px, 모서리 12px, 15px/600, 테두리 없음. 보조는 Fill(#f2f4f6) 위 Slate 글자, 주 동작은 파랑 위 흰 글자, 멈추기는 연한 빨강 위 빨강 글자. hover는 한 단계 짙은 채움, 누를 때 scale(0.98), 비활성은 opacity 0.4. 작은 버튼 34px / 10px.

**Status badge.** 26px 높이, 8px 모서리, 13px/600, 앞에 6px 점(currentColor). 실행 중일 때만 점이 1.2s로 숨쉰다. 상태 → 색 쌍은 Paired Status Rule을 따른다.

**Meter (진행 막대).** 6px 알약, 빈 부분 #e5e8eb, 채움 파랑, 너비는 600ms ease로 늘어난다. 실패는 빨강. 실행 중이면 흰 빛줄기가 1.6s로 지나간다. 진행 요약 안에서는 12px로 굵어진다.

**Progress panel (signature).** Mist 판(16px 모서리, 24px 안쪽): 큰 숫자 + "단계 끝남" → 지금 단계(16px/600) → 굵은 막대 → 14px muted 메타. 빈 줄은 숨긴다.

**Lesson rows.** 위아래 머리카락 선 사이의 줄 목록, hover는 Mist 채움과 꺾쇠 진해짐. 포커스 링은 줄 안쪽(-2px).

**Inputs.** 회색 채움 입력칸 50px, 16px/500, 테두리 없음. hover는 #e8ebee, 포커스는 흰 바탕 + 안쪽 2px 파랑 선, 잘못된 값은 안쪽 2px 빨강 선. 파일 고르기 버튼은 회색 판 안의 흰 조각.

**Segmented tabs.** Fill 판(12px, 3px 안쪽) 위에 32px 투명 버튼, 선택된 것은 흰 조각 + Lifted Chip 그림자.

**Notice.** 14px 모서리 채움 상자: 기본 Fill(제목은 주황 글자), 나쁨 err-soft(제목 빨강), 안내 accent-soft(글자 Blue Ink). 긴 목록은 `details`로 접는다.

**Steps table.** 머리 13px/500 muted, 줄 사이 머리카락 선, 지금 도는 단계 줄은 Blue Wash에 10px 둥근 끝 + 회전하는 11px 링. API 단계는 회색 6px 태그 "API"를 단다.

**확인할 곳 (원본과 결과 나란히).** 같은 순간의 화면 두 장을 놓고 왼쪽에서 필기를, 오른쪽에서 영어 낱말을 고른다. 이 구역만 본문보다 넓게(최대 1360px) 펴고 820px 이하에서는 위아래로 쌓는다. 화면 위의 표시는 슬라이드와 펜의 파랑과 섞이지 않게 주황(#f07c00) 선으로 하고, 이 색은 그림 위에서만 쓴다. 의심스러운 필기는 점선, 고른 필기는 실선과 연한 채움. 지금 보는 시각은 Navy Ink 채움, 이미 본 시각은 채움 없이 Muted 글자.

**Log.** Mist 판, 12px 모서리, 12.5px 모노, 최대 320px 높이에서 스크롤.

**Focus.** 모든 조작 요소 `outline: 2px solid` 파랑, 2px 바깥 띄움.

## Do's and Don'ts

### Do:
- **Do** 묶음을 회색 채움(#f2f4f6 / #f9fafb)과 48px 구역 간격으로 만든다.
- **Do** 주 동작은 화면당 파란 채움 버튼(#2563eb) 하나로 두고, 나머지는 Fill 버튼으로 둔다.
- **Do** 멈추기처럼 되돌릴 수 없는 동작은 err-soft(#fff0f1) 위 빨강(#d12a3c) 버튼으로 실행 버튼과 구분한다.
- **Do** 상태는 한국어 낱말이 달린 배지로 쓰고, 색은 Paired Status Rule의 쌍을 지킨다.
- **Do** 숫자에 tabular-nums를, 한국어 본문에 `word-break: keep-all`을 둔다.
- **Do** 움직임은 `cubic-bezier(0.2, 0.8, 0.2, 1)` 150ms로 짧게, prefers-reduced-motion에서는 끈다.

### Don't:
- **Don't** 누런/베이지 바탕이나 다크 모드를 다시 들이지 않는다.
- **Don't** 상자에 1px 테두리를 둘러 묶지 않는다. 선은 줄 사이 머리카락 선(#eef0f3)뿐이다.
- **Don't** 파랑 말고 두 번째 강조색을 만들지 않는다.
- **Don't** 카드·버튼·알림에 그림자를 주지 않는다. 그림자는 회색 판 위 흰 조각에만.
- **Don't** Faint(#b0b8c1)를 글자색으로 쓰지 않는다.
- **Don't** 제목 위에 작은 머리말(eyebrow)이나 글리프 아이콘을 얹지 않는다.
