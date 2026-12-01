# 4차 미팅 작업 묶음

대상: 디지털통신 1주 1차시 (47분 38초, 슬라이드 9장)

4차 미팅 과제에 쓴 스크립트와 결과를 과제별로 복사해 모은 폴더다. 실행은 원래 자리(`lessons\w01-1`)에서 한다.
여기 있는 파일은 2026-12-01에 복사한 것이라, 그 뒤에 원본이 바뀌면 다시 복사해야 한다.

## 과제

| 과제 | 폴더 | 상태 |
| --- | --- | --- |
| 1. 번역 음성·자막 입히기 | 1_subtitles | 전사, 영어 번역, 자막 입히기, 더빙 완료 |
| 2. 강의 내용에 맞춘 필기 입히기 | 아직 없음 | 시작 전 |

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
$env:ANTHROPIC_API_KEY = "키"
python ..\..\scripts\translate_subs.py
python ..\..\scripts\burn_subs.py --subs subs\en.srt --video runs\rt_prepared\out.mp4 --out out\out_en_subs.mp4
python ..\..\scripts\speech_text.py
python ..\..\scripts\dub.py --video out\out_en_subs.mp4 --out out\out_en_dub.mp4
```
