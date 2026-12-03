# 4차 미팅 작업 묶음

대상: 디지털통신 1주 1차시 (47분 38초, 슬라이드 9장)

4차 미팅 과제에 쓴 스크립트와 결과를 과제별로 복사해 모은 폴더다. 실행은 원래 자리(`lessons\w01-1`)에서 한다.
1_subtitles는 2026-12-01, 2_ink는 2026-12-03에 복사한 것이라, 그 뒤에 원본이 바뀌면 다시 복사해야 한다.

## 과제

| 과제 | 폴더 | 상태 |
| --- | --- | --- |
| 1. 번역 음성·자막 입히기 | 1_subtitles | 전사, 영어 번역, 자막 입히기, 더빙 완료 |
| 2. 강의 내용에 맞춘 필기 입히기 | 2_ink | 필기 이벤트 표, 짝 목록, 대응표, 옮겨 그리기 완료 (2~9페이지, 47분 전체). 짝 목록을 수업 중에 받는 경우와, 전체를 한 번에 도는 프로그램도 만듦 |

## 1. 번역 음성·자막 입히기 (1_subtitles)

흐름: 전사 → 영어 번역 → 영상에 자막 입히기 → 더빙

| 단계 | 스크립트 | 상태 | 결과 |
| --- | --- | --- | --- |
| 전사 | scripts/transcribe.py | 완료 (47분 전체, 22분 걸림) | result/ko.json, result/ko.srt |
| 영어 번역 | scripts/translate_subs.py | 완료 (586문장, 4분 22초 걸림) | result/en.json, result/en.srt |
| 자막 입히기 | scripts/burn_subs.py | 완료 | out_en_subs.mp4 |
| 읽을 문장 만들기 | scripts/speech_text.py | 완료 (숫자·기호가 있는 150문장) | result/say.json |
| 더빙 | scripts/dub.py | 완료 (47분 전체, 합성 28분 37초) | out_en_dub.mp4, result/dub_report.csv |

### 먼저 볼 것

`out_en_dub.mp4` (47분 38초): 영문 화면 + 영어 자막 + 영어 음성. 이번 과제의 최종 결과.

`out_en_dub_bg.mp4` (47분 38초): 위와 같고, 원래 한국어 강의 소리를 작게 깔았다. 한국어 소리는 영어 음성보다 약 14dB 작다.

`out_en_subs.mp4` (47분 38초): 영문 화면 + 영어 자막, 소리는 원래 한국어 강의. 자막은 슬라이드 아래 검은 띠에 놓인다.

### 파일

| 파일 | 내용 |
| --- | --- |
| out_en_dub.mp4 | 영문 화면 + 영어 자막 + 영어 음성 영상 (전체) |
| out_en_dub_bg.mp4 | 위 영상에 원래 강의 소리를 작게 깐 것 (dub.py --bg 0.15) |
| out_en_subs.mp4 | 영문 화면 + 영어 자막 영상 (전체, 소리는 원래 강의) |
| input/terms_ko.txt | 전사와 번역에 주는 용어 29개 (슬라이드에서 뽑음) |
| result/ko.json | 전사 결과. 구간 339개, 단어 5,033개, 단어별 시작·끝 시각 |
| result/ko.srt | 한국어 자막 838개 |
| result/en.json | 번역 결과. 문장 586개의 시각, 한국어 원문, 영어 번역, 모델이 확신하지 못한 곳의 메모 |
| result/en.srt | 영어 자막 626개 |
| result/say.json | 음성으로 읽을 문장. 숫자·기호가 있는 150문장을 읽는 말로 바꾼 것 (f_X(x) → f sub X of x) |
| result/dub_report.csv | 문장별로 음성이 놓인 시각, 읽는 속도, 밀린 시간 |
| preview_en_subs.mp4 | 번역을 실행하기 전에 자막 위치를 보려고 만든 시험용 (처음 3분 20초). 영어 문장은 직접 써 넣은 예시이고 번역 결과가 아니다 |

### 전사 결과

- 음성 인식 모델: Whisper large-v3-turbo. 슬라이드 용어를 힌트로 함께 줌
- 자막 시각의 겹침·역전 없음. 말소리 구간의 97.7%에 전사가 있음. 반복되거나 지어낸 문장 없음
- 문맥상 잘못 받아쓴 것으로 보이는 단어가 수십 곳 남아 있음 (예: 랜덤 베리어블 → 랜덤베리블, 1차 함수 → 일치함수)
- 교정하지 않은 전사를 그대로 번역으로 넘겼다. 번역할 때 문맥과 슬라이드를 보고 바로잡도록 요청했다

### 번역 결과

- 모델: Claude Opus 5.5. 20문장씩 요청, 슬라이드 영어 문장과 용어 목록을 함께 보냄
- 586문장 모두 번역됨. 입력 101,732 토큰, 출력 29,343 토큰
- 영어 자막 626개: 한 줄 46자 이하, 최대 두 줄, 시각 겹침 없음
- 읽는 속도: 문장별 중앙값 초당 11자. 초당 17자를 넘는 문장 62개
- 잘못 받아쓴 단어를 문맥으로 바로잡아 옮긴 예: 일주일째 1차시 → Week 1, Lecture 1 / 감옥 → subject(과목) / 10부터 한거 → shift(평행이동) / 이기브런트 → equivalent
- 모델이 확신하지 못한 곳 40건은 `result/en.json`의 `note`에 있다

### 더빙 결과

- 음성 합성 모델: Kokoro, 목소리 am_michael. 컴퓨터에서 직접 돌리는 모델이라 합성에는 API가 필요 없다
- 문장마다 음성을 만들어 원래 그 말을 한 시각에 놓았다. 영어 음성만 있는 것과 원래 소리를 작게 깐 것, 두 가지를 만들었다. 음성의 배치는 둘이 같다
- 586문장 중 583문장을 읽음: 그대로 514개, 빠르게 69개(평균 1.28배, 그중 36개는 최대인 1.35배), 건너뜀 3개("Right?", "Why?", "No need.")
- 시간 맞춤: 가장 많이 밀린 문장이 0.5초. 음성끼리 겹치는 곳 없음
- 영어 음성 합계 30분 24초. 합성에 28분 37초 걸림 (CPU 2코어)
- 발음 확인: 합성한 음성을 음성 인식으로 다시 받아써 읽을 문장과 대조함. 수식이 많은 26~29분 구간에서 단어의 97.5%가 일치
- 사람이 들어서 확인할 것: 목소리와 속도가 자연스러운지, 교수님 이름과 학교 이름의 발음

### 사람이 확인할 곳

번역하면서 숫자나 용어를 전사와 다르게 옮긴 곳이다. 전사가 틀린 것인지 강의에서 실제로 그렇게 말한 것인지는 들어 봐야 안다.

| 시각 | 전사 | 번역 |
| --- | --- | --- |
| 07:51 | Density Function, 줄여서 CDF | Cumulative Distribution Function, or CDF |
| 19:01 | 1이 나올 확률이 1분의 1 | P(1) = 1/6 |
| 22:01 | 모든 X의 값에 대해서 적분 | integrate over all y values |
| 28:41 | 두 개 더하면 1이잖아요 | adding them gives 0 |
| 35:08 | 8씩 더해졌으니까 | each face +1 |
| 38:22 | 2부터 7까지 나오는 주사위 | a die showing 3 to 8 |

### 실행 순서 (lessons\w01-1 에서)

```
python ..\..\scripts\transcribe.py --terms terms_ko.txt
python ..\..\scripts\translate_subs.py
python ..\..\scripts\burn_subs.py --subs subs\en.srt --video runs\rt_prepared\out.mp4 --out out\out_en_subs.mp4
python ..\..\scripts\speech_text.py
python ..\..\scripts\dub.py --video out\out_en_subs.mp4 --out out\out_en_dub.mp4
```

## 2. 강의 내용에 맞춘 필기 입히기 (2_ink)

한글 단어에 친 필기(밑줄, 동그라미)를 영문 화면의 맞는 영어 구 자리로 옮겨 그린다. 표지를 뺀 2~9페이지, 47분 전체에 적용했다.

흐름: 필기 이벤트 표 → 짝 목록 → 대응표 → 옮겨 그리기

| 단계 | 스크립트 | 하는 일 | 결과 |
| --- | --- | --- | --- |
| 필기 이벤트 표 | scripts/ink_events.py | 필기를 획 단위로 떼어 시각, 위치, 아래 글자, 그때의 발화를 기록 | result/events.csv, result/summary.txt |
| 짝 목록 | scripts/make_pairs.py | 어느 한국어 구가 어느 영어 구인지 Claude API에 물어 적음 (수업 전에 페이지마다 한 번) | input/align_spec.json |
| 대응표 | scripts/align_phrases.py | 짝마다 양쪽 화면에서의 위치를 기록 | result/align/ |
| 옮겨 그리기 | scripts/move_ink.py | 필기를 영어 구 자리로 옮겨 그림 | out_en_ink.mp4 |
| 한 번에 돌리기 | scripts/realtime_ink.py | 위 네 단계를 영상을 한 번만 읽으며 한 프로그램에서 함 | realtime_full.mp4 |

### 먼저 볼 것

`out_en_ink.mp4` (47분 38초): 영문 화면 + 옮긴 필기. 화면을 4초 늦춰 내보내는 경우다. 이번 과제의 최종 결과.

`compare_ink_p2.mp4`, `compare_ink_p7.mp4`, `compare_ink_p8.mp4` (각 1분 40초쯤): 네 화면 비교. 왼쪽 위 원본, 오른쪽 위 필기를 제자리에 둔 영문 화면(3차 미팅의 방식), 왼쪽 아래 필기를 옮긴 영문 화면, 오른쪽 아래 화면을 4초 늦춰 내보내는 경우. 7·8페이지는 수식이 많은 페이지다.

`ink_still_0159.jpg`, `ink_still_1803.jpg`, `ink_still_3317.jpg`: 같은 비교를 한 장면으로 본 것 (2·7·8페이지).

`compare_ink_live_p7.mp4` (47초), `out_en_ink_live.mp4` (47분 38초): 짝 목록을 수업 전에 준비하지 않고 수업 중에 API로 받는 경우. 아래 "짝 목록을 수업 중에 받는 경우"에 설명이 있다.

`realtime_api_first5min.mp4` (4분 48초), `realtime_full.mp4` (47분 38초): 위 단계를 한 프로그램으로 합쳐, 영상을 한 번만 읽으며 만든 결과. 아래 "한 번에 도는 프로그램"에 설명이 있다.

### 결과

- 필기 분류 (890획): 영어로 다시 쓰인 줄 위에 있어 옮길 대상인 것 237획(26.6%), 수식 위나 빈 곳에 있어 그대로 두면 되는 것 653획(73.4%)
- 짝 목록: 2~9페이지에 짝 215개. 2페이지는 화면을 보고 적었고, 3~9페이지는 `make_pairs.py`로 만들었다 (Claude Opus 5.5, 입력 48,211 토큰, 출력 13,195 토큰)
- 옮겨 그리기: 옮길 대상 237획 중 217획(92%)을 영어 구 자리로 옮겼다. 그중 214획은 옮겨 그린 선의 90% 이상이 해당 영어 구 위에 놓였다
- 제자리에 둔 20획: 짝이 없는 글자 위의 획 15개(조사, 긴 구 안의 글자 하나에만 친 동그라미), 글자 위를 지나간 큰 그림·글씨 5개
- 옮기는 시점: 획이 끝나고 0.8초 뒤에 갈 곳이 정해진다. 그 전에는 제자리에 보였다가 옮겨진다 (그리기 시작부터 평균 2.1초)
- 화면을 늦춰 내보내면 그 사이에 갈 곳이 정해진 획은 처음부터 영어 자리에 그려진다
- 처리 시간: 프레임당 필기 추적 약 5ms, 옮겨 그리기 평균 15ms(최대 41ms). 한 프레임에 쓸 수 있는 67ms 안에 든다 (CPU 2코어에서 잰 값)

| 화면 지연 | 처음부터 영어 자리에 그려지는 획 (옮긴 217획 중) |
| --- | --- |
| 2초 | 59% |
| 3초 | 86% |
| 4초 | 96% |
| 5초 | 99% |

### 짝 목록을 수업 중에 받는 경우

영문 화면은 미리 만들어 두고, 짝 목록은 페이지가 처음 뜬 순간 Claude API에 요청한다. 응답이 올 때까지 그 페이지의 필기는 제자리에 두고, 오면 옮긴다.

| 짝 목록 | 옮긴 획 | 처음부터 영어 자리에 그려지는 획 (화면 지연 4초) |
| --- | --- | --- |
| 수업 전에 준비 | 217 | 209 (96%) |
| 수업 중에 API로 받음 | 216 | 204 (94%) |

- 실제 호출: 2~9페이지에 요청 10번 (Claude Opus 5.5, 입력 47,599 토큰, 출력 14,377 토큰). 응답 시간은 페이지당 6~28초이고, 받은 짝은 고치지 않고 그대로 썼다
- 짝이 필기보다 늦게 온 페이지는 7페이지뿐이다 (29초). 첫 필기 4획이 최대 19초 동안 제자리에 있다가 옮겨진다. 나머지 페이지는 첫 필기 전에 짝이 준비됐다
- 요청은 영상 처리 도중이 아니라 페이지별로 먼저 보냈고, 그때 걸린 시간을 "페이지가 뜬 시각 + 응답 시간"으로 넣어 합성했다
- `compare_ink_live_p7.mp4`: 아래 왼쪽이 수업 전에 준비한 경우, 아래 오른쪽이 수업 중에 받은 경우. 짝을 찾는 중인지 준비됐는지가 화면 이름표에 표시된다

### 한 번에 도는 프로그램

`scripts/realtime_ink.py`. 위의 네 단계를 한 프로그램으로 합쳤다. 영상을 앞에서부터 한 번만 읽으면서 프레임마다 페이지 확인, 필기 추적, 옮겨 그리기를 하고, 새 페이지가 뜨면 그 자리에서 짝 목록을 요청한다. 미리 만든 필기 표는 쓰지 않는다.

| 결과 영상 | 구간 | 짝 목록 | 결과 |
| --- | --- | --- | --- |
| realtime_api_first5min.mp4 | 00:12~05:00 | 도는 중에 실제 API 호출 (2~5페이지, 요청 4번) | 옮길 대상 50획 중 49획을 옮김. 모두 처음부터 영어 자리 |
| realtime_api_p7.mp4 | 16:20~17:10 | 도는 중에 실제 API 호출 (요청 2번, 27초) | 짝이 올 때까지 쌓인 6획 중 5획을 한꺼번에 옮김 |
| realtime_full.mp4 | 47분 전체 | 앞에서 받은 실제 응답과 걸린 시간을 넣음 | 216획을 옮김. 204획(94%)이 처음부터 영어 자리 |

- 단계별로 나눠 만든 결과(`out_en_ink_live.mp4`)와 같다. 전체 실행에서 같은 216획이 같은 영어 구로 옮겨졌고, 65개 시각의 화면을 비교하면 옮긴 선의 굵기가 조금 다른 곳 말고는 같다
- 처리 시간: 프레임당 평균 17ms. 한 프레임에 쓸 수 있는 67ms를 넘긴 프레임은 42,872장 중 6장이다 (최대 170ms). 47분 영상을 13분에 처리했다
- 짝 목록은 페이지마다 따로 기다린다. 응답을 기다리는 동안에도 필기 추적과 화면 내보내기는 계속한다
- 전체를 실제 API와 함께 한 번에 돌린 것은 아니다. 실제 호출은 위의 두 구간에서만 했다

### 정한 것

- 필기는 그은 그대로 옮긴다. 그때의 발화는 표에 기록만 하고, 필기 범위를 넓히는 데는 쓰지 않는다
- 화면 지연은 일단 4초로 둔다. 옮긴 필기의 96%가 처음부터 영어 자리에 그려진다

### 한계

- 입력은 녹화 영상이다. 실제 수업 화면을 바로 받아 처리하는 것은 해 보지 않았다
- 영문 화면은 수업 전에 번역해 만들어 둔 것이다. 번역까지 수업 중에 하는 경우는 해 보지 않았다
- API가 만든 짝은 글자가 화면에 있는지만 스크립트로 확인한 것이라, 뜻이 맞는지는 검토가 필요하다
- 짝을 찾지 못한 15획은 한국어 자리에 남아 영문 화면에서 어긋나 보인다
- 동그라미와 밑줄을 한 획으로 그린 경우 동그라미가 끊긴다
- 표지는 파란 배경이라 필기를 가려내지 못한다

### 파일

| 파일 | 내용 |
| --- | --- |
| out_en_ink.mp4 | 영문 화면 + 옮긴 필기 (전체, 화면 지연 4초) |
| compare_ink_p2.mp4, compare_ink_p7.mp4, compare_ink_p8.mp4 | 네 화면 비교 영상 (00:15~02:00, 16:25~18:06, 31:40~33:19) |
| ink_still_0119.jpg, ink_still_0159.jpg, ink_still_1803.jpg, ink_still_3317.jpg | 01:19, 01:59, 18:03, 33:17 장면의 비교 그림 |
| out_en_ink_p2.mp4, out_en_ink_p2_delay4.mp4 | 2페이지 구간만 먼저 만든 것 (화면 지연 없음, 4초) |
| input/align_spec.json | 한국어 구와 영어 구의 짝 목록 (2~9페이지) |
| result/events.csv, result/summary.txt | 필기 이벤트 표와 분류별 집계 |
| result/align/page_XX.csv, page_XX_strokes.csv | 페이지별 대응표, 필기 획마다 옮겨 갈 영어 구 |
| result/align/check/page_XX.jpg | 대응표 확인용 그림. 위는 한국어 화면, 아래는 영문 화면이고 같은 번호·같은 색이 한 짝 |
| result/move_ink_report.csv | 옮긴 획마다 제자리에 보인 시간 |
| result/check_ink_p02.jpg | 필기 분류 확인용 그림 (2페이지) |
| out_en_ink_live.mp4 | 영문 화면 + 옮긴 필기, 짝 목록을 수업 중에 받는 경우 (전체, 화면 지연 4초) |
| compare_ink_live_p2.mp4, compare_ink_live_p7.mp4 | 수업 전에 준비한 경우와 수업 중에 받은 경우의 비교 영상 (00:12~00:52, 16:15~17:02) |
| ink_still_live_1643.jpg, ink_still_live_1648.jpg | 7페이지에서 짝이 오기 전과 온 뒤의 장면 |
| result/pairs_live/ | 수업 중에 받은 짝 목록(align_spec.json), 페이지별 응답과 걸린 시간(page_XX.json), 그 짝으로 만든 대응표(align/) |
| result/move_ink_report_live.csv | 위 경우에 획마다 짝이 준비된 시각과 제자리에 보인 시간 |
| realtime_api_first5min.mp4, realtime_api_p7.mp4, realtime_full.mp4 | 한 번에 도는 프로그램의 결과 영상 (처음 5분, 7페이지 시작, 전체) |
| result/realtime/ | 위 세 실행의 기록. 획별 결과(strokes.csv), 페이지별 짝 준비 시각(pages.csv), 집계와 처리 시간(summary.txt), 받은 응답과 대응표 |

### 실행 순서 (lessons\w01-1 에서)

```
python ..\..\scripts\ink_events.py
python ..\..\scripts\screen\make_pairs.py
python ..\..\scripts\screen\align_phrases.py
python ..\..\scripts\move_ink.py --delay 4
python ..\..\scripts\move_ink.py --start 985 --end 1086 --compare 4 --stills 1083 --out out\compare_ink_p7.mp4
```

API 키는 `make_pairs.py`와 `realtime_ink.py --pairs api`에 필요하다.

짝 목록을 수업 중에 받는 경우는 짝을 따로 받아서 쓴다.

```
python ..\..\scripts\screen\make_pairs.py --redo --align work\pairs_live\align_spec.json --work work\pairs_live
python ..\..\scripts\screen\align_phrases.py --align work\pairs_live\align_spec.json --out work\pairs_live\align
python ..\..\scripts\move_ink.py --delay 4 --pairs-live --pairs-log work\pairs_live --align-live work\pairs_live\align
```

한 번에 도는 프로그램은 스크립트 하나로 실행한다. 결과는 `runs\rt_ink_api`에 생긴다.

```
python ..\..\scripts\realtime_ink.py --pairs api
python ..\..\scripts\realtime_ink.py --pairs api --start 12 --end 300
```
