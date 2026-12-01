# 4차 미팅 작업 묶음

대상: 디지털통신 1주 1차시 (47분 38초, 슬라이드 9장)

4차 미팅 과제에 쓴 스크립트와 결과를 과제별로 복사해 모은 폴더다. 실행은 원래 자리(`lessons\w01-1`)에서 한다.
여기 있는 파일은 2026-12-01에 복사한 것이라, 그 뒤에 원본이 바뀌면 다시 복사해야 한다.

## 과제

| 과제 | 폴더 | 상태 |
| --- | --- | --- |
| 1. 번역 음성·자막 입히기 | 1_subtitles | 전사 완료. 번역과 자막 입히기는 스크립트 준비, 실행 전. 더빙은 시작 전 |
| 2. 강의 내용에 맞춘 필기 입히기 | 아직 없음 | 시작 전 |

## 1. 번역 음성·자막 입히기 (1_subtitles)

흐름: 전사 → 영어 번역 → 영상에 자막 입히기 → 더빙

| 단계 | 스크립트 | 상태 | 결과 |
| --- | --- | --- | --- |
| 전사 | scripts/transcribe.py | 완료 (47분 전체, 22분 걸림) | result/ko.json, result/ko.srt |
| 영어 번역 | scripts/translate_subs.py | 스크립트 준비, API 키로 실행 필요 | 실행하면 en.json, en.srt |
| 자막 입히기 | scripts/burn_subs.py | 스크립트 준비 | 실행하면 자막이 들어간 영상 |
| 더빙 | 없음 | 시작 전 | |

### 파일

| 파일 | 내용 |
| --- | --- |
| input/terms_ko.txt | 전사와 번역에 주는 용어 29개 (슬라이드에서 뽑음) |
| result/ko.json | 전사 결과. 구간 339개, 단어 5,033개, 단어별 시작·끝 시각 |
| result/ko.srt | 한국어 자막 838개 |
| preview_en_subs.mp4 | 영문 화면 영상에 영어 자막을 입힌 미리보기 (처음 3분 20초) |

`preview_en_subs.mp4`는 자막의 위치와 모양을 보는 용도다. 여기 들어간 영어 문장은 스크립트를 시험하려고 직접 써 넣은 30문장이고, 번역 스크립트가 만든 결과가 아니다.

### 전사 결과

- 음성 인식 모델: Whisper large-v3-turbo. 슬라이드 용어를 힌트로 함께 줌
- 자막 시각의 겹침·역전 없음. 말소리 구간의 97.7%에 전사가 있음. 반복되거나 지어낸 문장 없음
- 문맥상 잘못 받아쓴 것으로 보이는 단어가 수십 곳 남아 있음 (예: 랜덤 베리어블 → 랜덤베리블, 1차 함수 → 일치함수)
- 교정하지 않은 전사를 그대로 번역으로 넘긴다. 번역할 때 문맥과 슬라이드를 보고 바로잡도록 요청한다

### 실행 순서 (lessons\w01-1 에서)

```
python ..\..\scripts\transcribe.py --terms terms_ko.txt
$env:ANTHROPIC_API_KEY = "키"
python ..\..\scripts\translate_subs.py
python ..\..\scripts\burn_subs.py --subs subs\en.srt --video runs\rt_prepared\out.mp4 --out out\out_en_subs.mp4
```
