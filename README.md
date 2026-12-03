# lecture-L10n

한국어 강의 영상의 슬라이드 화면을 영문으로 바꾸는 실험 코드.

- **1번**: 미리 번역해 둔 영문 강의자료를 영상의 슬라이드 자리에 입힌다.
- **2번**: 강의자료 없이, 영상 화면만 보고 실시간처럼 번역해 영어 화면으로 바꾼다.
- **3번**: 미리 준비한 번역을 원본 줄 자리에 써넣은 화면을 만들어 두고, 강의 중에는 바로 교체한다.
- **자막**: 영상의 말소리를 한국어 글로 옮기고(전사), 영어로 번역해 자막으로 영상에 입힌다.
- **더빙**: 번역한 문장을 영어 음성으로 합성해, 원래 말한 시각에 맞춰 영상에 입힌다.
- **필기**: 영상에서 필기를 획 단위로 떼어, 획마다 언제·어디에·어떤 글자 위에 그려졌는지 표로 만든다. 한국어 화면의 구와 영문 화면의 구를 짝지은 대응표를 만들고, 한글 단어에 친 필기를 영문 화면의 맞는 영어 구 자리로 옮겨 그린다.
- **합본**: 필기를 옮긴 영문 화면 영상에 영어 자막과 영어 음성을 입혀 한 영상으로 만든다.

## 폴더 구조

```
lecture-L10n/
├─ scripts/                   실행 코드
│  ├─ build_timeline.py       [1번] 몇 초에 몇 페이지가 떠 있는지 표 만들기
│  ├─ compose_en.py           [1번] 영문 슬라이드로 교체 + 필기 얹기 + 음성 결합
│  ├─ extract_pages.py        페이지마다 필기가 가장 적은 화면 뽑기
│  ├─ realtime_sim.py         [2번] 실시간 시뮬레이션 (페이지 감지 → 번역 → 써넣기)
│  ├─ apikey.py               API 키 읽기 (.env 파일)
│  ├─ transcribe.py           [자막] 말소리를 한국어 글로 옮기기 (단어별 시각 포함)
│  ├─ translate_subs.py       [자막] 전사 결과를 영어로 번역해 영어 자막 만들기
│  ├─ burn_subs.py            [자막] 자막을 영상에 입히기
│  ├─ speech_text.py          [더빙] 자막용 영어를 읽을 문장으로 바꾸기 (수식 표기 → 읽는 말)
│  ├─ dub.py                  [더빙] 영어 음성 합성, 시간 맞춰 영상에 입히기
│  ├─ ink_events.py           [필기] 필기를 획 단위로 떼어 표 만들기 (언제·어디에·어떤 글자 위에)
│  ├─ move_ink.py             [필기] 한글 단어에 친 필기를 영문 화면의 맞는 영어 구 자리로 옮겨 그리기
│  ├─ realtime_ink.py         [필기] 실시간 시뮬레이션 (영상을 한 번만 읽으며 추적 → 짝 요청 → 옮겨 그리기)
│  ├─ merge_all.py            [합본] 필기를 옮긴 영상에 영어 자막과 영어 음성 입히기
│  └─ screen/
│     ├─ detect_lines.py      화면에서 글자 줄 위치 찾기 (Tesseract)
│     ├─ render_en.py         한국어 줄을 지우고 같은 자리에 영어 써넣기
│     ├─ make_pairs.py        [필기] 어느 한국어 구가 어느 영어 구인지 Claude에 물어 짝 목록 만들기
│     └─ align_phrases.py     [필기] 짝마다 양쪽 화면에서의 위치 기록 (대응표)
├─ lessons/                   차시별 자료 (한 차시 = 한 폴더)
│  └─ w01-1/                  디지털통신 1주 1차시
│     ├─ lecture01.mp4        강의 영상
│     ├─ ko/  en/             한국어·영문 슬라이드 이미지 (1번 입력)
│     ├─ timeline.csv         build_timeline.py 결과
│     ├─ pages/  pages_ko/    영상에서 뽑은 화면 (pages_ko는 남은 필기를 지운 것)
│     ├─ screen_spec.json     사람이 다듬은 번역 (3번의 재료)
│     ├─ align_spec.json      한국어 구와 영어 구의 짝 목록 (대응표의 재료. make_pairs.py 결과 또는 직접 작성)
│     ├─ terms_ko.txt         전사할 때 주는 용어 힌트 (한 줄에 용어 하나)
│     ├─ prepared_en/         원본 줄 자리에 영어를 써넣은 화면 (3번)
│     ├─ out/                 1번 결과 영상
│     ├─ subs/                전사·번역 결과 (ko.json, ko.srt, en.json, en.srt)
│     ├─ dub/                 더빙 결과 (say.json, en.wav, report.csv)
│     ├─ ink/                 필기 이벤트 결과 (events.csv, events.json, clears.csv, summary.txt, check/)
│     ├─ align/               대응표 결과 (page_XX.json, page_XX.csv, page_XX_strokes.csv, check/)
│     ├─ runs/                2번 실행 결과 (실행마다 rt_<모델> 폴더), 필기 실시간 실행 결과 (rt_ink_<pairs> 폴더)
│     ├─ work/                중간 산출물 (확인용 이미지, 줄 위치, 시험용 장면)
│     └─ meeting/             미팅에서 보여줄 자료 (00_README.md에 순서)
├─ meeting_4-4/               4차 미팅 작업 묶음 (과제별 스크립트·결과 복사본, 00_README.md에 설명)
├─ .env                       API 키 (깃에 올리지 않음. 형식은 .env.example)
├─ requirements.txt
└─ .gitignore                 영상, 강의자료, 결과물은 깃에서 제외
```

## 준비

```
pip install -r requirements.txt
```

추가로 필요한 것:

- ffmpeg
- Tesseract OCR: `tesseract --list-langs`에 `kor`가 보여야 한다. (2번에서 사용)
- Claude API 키: 프로젝트 폴더의 `.env` 파일에 적는다 (바로 아래 설명)

### API 키

화면 번역(2번), 자막 번역, 읽을 문장 만들기, 짝 목록 만들기는 Claude API를 쓴다.
프로젝트 폴더(`lecture-L10n`)의 `.env` 파일을 열어 `=` 뒤에 키를 붙여 넣는다. 파일이 없으면 `.env.example`을 `.env`로 복사해서 쓴다.

```
LECTURE_L10N_API_KEY=sk-ant-...
```

- `.env`는 `.gitignore`에 있어 깃에 올라가지 않는다.
- 변수 이름을 `ANTHROPIC_API_KEY`로 하지 않는다. 이 이름이 `.env`나 윈도우 환경변수에 있으면 Claude 앱과 Claude Code가 구독 대신 이 키를 써서 크레딧 부족 오류가 날 수 있다.
- 키를 읽는 코드는 `scripts/apikey.py`에 있다.

스크립트는 모두 차시 폴더 안에서 실행한다.

```
cd lessons\w01-1
```

## 1번: 영문 강의자료 입히기

```
python ..\..\scripts\build_timeline.py
python ..\..\scripts\compose_en.py
```

| 스크립트 | 필요한 것 | 결과 |
| --- | --- | --- |
| build_timeline.py | lecture01.mp4, ko/ | timeline.csv, work/check/ |
| compose_en.py | lecture01.mp4, timeline.csv, ko/, en/ | out/out_en.mp4 |

`compose_en.py`는 `--start`, `--end`(초)로 구간을 정할 수 있고, `--out`으로 결과 파일 이름을 바꿀 수 있다.

## 2번: 실시간 시뮬레이션

녹화 영상을 실제 강의처럼 앞에서부터 한 프레임씩 넣는다. 화면만 보고 새 페이지를 감지하고,
그 화면을 번역해 영어로 바꿔 내보낸다. 번역이 준비되기 전에는 원본이 그대로 나간다.
이미 본 페이지로 돌아오면 만들어 둔 번역을 바로 쓴다.

```
python ..\..\scripts\realtime_sim.py --translator claude --model claude-opus-5-5
```

| 옵션 | 뜻 |
| --- | --- |
| --model | claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5 |
| --effort | low, medium, high. 모델이 생각하는 양. 낮추면 빨라지지만 수식 구간을 틀리기 쉽다 |
| --start, --end | 처리할 구간(초). 빼면 영상 전체 |
| --stream-delay | 학생 화면을 전체적으로 늦춰 내보내는 시간(초) |
| --no-video | 영상은 만들지 않고 측정만 |
| --stills pages_ko | 영상 대신 화면 그림들을 한 장씩 번역만 해 본다 (모델 비교용) |
| --translator spec --fake-llm-sec 5 | API 없이 동작 확인 (screen_spec.json의 번역 사용, 호출 시간은 가정) |
| --translator prepared | 번역하지 않고, 미리 만들어 둔 영문 화면(prepared_en)을 바로 꺼내 쓴다 (3번) |

결과는 `runs\rt_<모델>` 폴더에 생긴다.

- `out.mp4`: 결과 영상
- `events.csv`: 페이지 전환 시각, 새 페이지/다시 본 페이지, 번역에 걸린 시간, 토큰 수
- `page_XX_ko.png`, `page_XX_en.png`, `page_XX.json`: 페이지별 기준 화면, 번역 화면, 모델 응답

`--stills`로 돌리면 `runs\rt_<모델>_stills` 폴더에 번역 화면과 `stills.csv`가 생긴다.

## 3번: 준비된 영문 화면을 실시간으로 교체

번역은 미리 해 두고(사람이 검토한 문장을 `screen_spec.json`에 적음), 원본 줄 자리에 써넣은 영문 화면을 만들어 둔다.
강의 중에는 화면이 몇 페이지인지만 알아보고 준비된 화면으로 바로 바꾼다. Tesseract와 API 키는 화면을 만들 때만 필요하다.

```
python ..\..\scripts\extract_pages.py
python ..\..\scripts\screen\detect_lines.py pages work\lines
python ..\..\scripts\screen\render_en.py pages work\lines screen_spec.json prepared_en
python ..\..\scripts\realtime_sim.py --translator prepared
```

| 단계 | 결과 |
| --- | --- |
| extract_pages.py | pages/ (페이지마다 필기가 가장 적은 화면) |
| detect_lines.py | work/lines/ (글자 줄 위치) |
| render_en.py | prepared_en/ (영문 화면), pages_ko/ (페이지를 알아보는 기준 화면) |
| realtime_sim.py --translator prepared | runs/rt_prepared/ |

## 자막: 음성 전사

영상의 말소리를 한국어 글로 옮기고, 단어마다 시작·끝 시각을 남긴다. 번역 자막과 더빙의 바탕이 된다.
처음 실행할 때 음성 인식 모델(large-v3-turbo, 약 1.6GB)을 내려받는다.

```
python ..\..\scripts\transcribe.py --terms terms_ko.txt
```

| 옵션 | 뜻 |
| --- | --- |
| --terms terms_ko.txt | 용어 힌트 파일. 한 줄에 용어 하나(교수 이름, 과목 용어, 표기법). 그 표기대로 받아쓸 가능성이 높아진다 |
| --start, --end | 처리할 구간(초). 빼면 영상 전체 |
| --out subs\ko_test | 결과 파일 이름. 구간만 시험할 때 전체 결과를 덮어쓰지 않게 바꾼다 |
| --model | large-v3-turbo(기본) 또는 large-v3(더 느림) |
| --device cuda | NVIDIA 그래픽카드로 실행 (CUDA 설치 필요). 기본은 cpu |

결과는 `subs` 폴더에 생긴다.

- `ko.json`: 구간별 문장과 단어별 시각, 인식 확신도. 시각은 모두 원본 영상 기준(초)
- `ko.srt`: 한국어 자막. 영상 재생기에 끌어다 놓으면 말과 자막이 맞는지 볼 수 있다

47분 영상을 CPU 2코어에서 전사하는 데 22분이 걸렸다. 잘못 받아쓴 단어가 남으므로 번역 전에 확인이 필요하다.

## 자막: 영어 번역

전사 결과를 문장 단위로 묶어 Claude로 번역하고 영어 자막을 만든다.
슬라이드 영어 문장(`screen_spec.json`), 페이지 시각(`timeline.csv`), 용어 목록(`terms_ko.txt`)이 있으면 참고 자료로 함께 보낸다.
전사에는 잘못 받아쓴 단어가 있으므로, 번역할 때 문맥과 슬라이드를 보고 바로잡도록 요청한다.

```
python ..\..\scripts\translate_subs.py --limit 30
python ..\..\scripts\translate_subs.py
```

| 옵션 | 뜻 |
| --- | --- |
| --limit 30 | 앞의 30문장만 번역 (동작 확인) |
| --model | claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5(기본) |
| --effort | low, medium, high. 모델이 생각하는 양 |
| --show-prompt | API를 부르지 않고 보낼 내용만 출력 |
| --redo | 이미 번역된 문장도 다시 번역. 빼면 번역이 끝난 문장은 건너뛴다 |

결과는 `subs` 폴더에 생긴다.

- `en.json`: 문장별 시각, 한국어 원문, 영어 번역, 모델이 확신하지 못한 곳의 메모
- `en.srt`: 영어 자막 (한 줄 42자 안팎, 최대 두 줄)

## 자막: 영상에 입히기

```
python ..\..\scripts\burn_subs.py --subs subs\en.srt --video runs\rt_prepared\out.mp4 --out out\out_en_subs.mp4
```

| 옵션 | 뜻 |
| --- | --- |
| --subs | 자막 파일 (기본 subs\en.srt) |
| --video | 자막을 입힐 영상 (기본 lecture01.mp4). 영문 화면 영상은 runs\rt_prepared\out.mp4 |
| --start, --end | 처리할 구간(초). 빼면 영상 전체 |
| --font | 글꼴 이름 (기본 Arial). 한국어 자막은 "Malgun Gothic" |
| --size, --margin | 글자 크기, 화면 아래에서 띄우는 거리 (세로 720 화면 기준) |

자막은 화면 아래 가운데, 슬라이드 아래 검은 띠에 놓인다.

## 더빙: 영어 음성 입히기

번역한 문장을 음성으로 합성해, 원래 그 말을 한 시각에 놓는다.
음성 합성은 컴퓨터에서 직접 돌리는 모델(Kokoro)을 쓴다. API 키는 읽을 문장을 만드는 첫 단계에만 필요하다.

```
python ..\..\scripts\speech_text.py
python ..\..\scripts\dub.py --end 200 --out out\check_en_dub.mp4
python ..\..\scripts\dub.py --video out\out_en_subs.mp4 --out out\out_en_dub.mp4
```

| 스크립트 | 하는 일 | 결과 |
| --- | --- | --- |
| speech_text.py | 숫자·기호가 있는 문장을 읽는 말로 바꾼다 (f_X(x) → f sub X of x). Claude API 사용 | dub/say.json |
| dub.py | 문장마다 음성을 합성해 시간에 맞춰 놓고, 영상의 소리를 영어 음성으로 바꾼다 | out/out_en_dub.mp4, dub/en.wav, dub/report.csv |

시간 맞추기: 다음 문장이 시작하기 전에 다 읽지 못하면 최대 1.35배까지 빠르게 읽는다. 그래도 넘치면 뒤 문장이 그만큼 밀리고, 말이 쉬는 곳에서 따라잡는다.
자리가 없을 때 "Right?" 같은 아주 짧은 문장은 건너뛴다. 문장별 기록은 `dub/report.csv`에 남는다.

| dub.py 옵션 | 뜻 |
| --- | --- |
| --video | 소리를 바꿀 영상 (기본 lecture01.mp4). 자막까지 넣은 영상은 out\out_en_subs.mp4 |
| --start, --end | 처리할 구간(초). 빼면 영상 전체 |
| --voice | 목소리 이름 (기본 am_michael) |
| --bg 0.15 | 원래 소리를 작게 깔아 둔다 (기본 0: 영어 음성만) |

처음 실행할 때 음성 합성 모델(약 350MB)을 사용자 폴더의 `.cache\kokoro-onnx`에 내려받는다.
합성한 문장은 `work\dub`에 남아, 다시 실행하면 이미 만든 문장은 다시 합성하지 않는다.
47분 영상(영어 음성 30분)을 CPU 2코어에서 합성하는 데 29분이 걸렸다.

## 필기: 이벤트 표 만들기

영상을 앞에서부터 한 프레임씩 보면서 파란 펜 필기를 획 단위로 떼어, 획마다 한 줄씩 기록한다.
필기를 영문 화면의 맞는 자리로 옮기기 전에, 어떤 필기가 옮길 대상인지부터 세는 단계다.
3번에서 만든 것(`pages_ko`, `prepared_en`, `work\lines`)과 전사·번역 결과(`subs`)를 쓴다. API 키는 필요 없다.

```
python ..\..\scripts\ink_events.py
python ..\..\scripts\ink_events.py --start 15 --end 120 --out ink_p2
```

| 옵션 | 뜻 |
| --- | --- |
| --start, --end | 처리할 구간(초). 빼면 영상 전체 |
| --out | 결과 폴더 (기본 ink). 구간만 시험할 때 전체 결과를 덮어쓰지 않게 바꾼다 |
| --pages-ko, --pages-en, --lines | 기준 화면, 영문 화면, 글자 줄 위치 폴더 (기본 pages_ko, prepared_en, work\lines) |

결과는 `ink` 폴더에 생긴다.

- `events.csv`: 획마다 한 줄. 시작·끝 시각, 페이지, 모양(밑줄, 둘러싸기, 선, 글씨·그림), 위치, 아래에 있는 글자, 분류, 지워진 시각, 그때의 발화
- `events.json`: 같은 내용 + 획의 윤곽 좌표, 글자 조각 위치
- `clears.csv`: 필기가 한꺼번에 지워진 시각
- `summary.txt`: 분류별·페이지별 집계
- `check\`: 필기가 지워지기 직전(또는 페이지를 떠나기 직전) 화면에 획 번호와 분류를 색으로 표시한 그림

분류는 그 필기를 영문 화면에서 옮겨야 하는지를 뜻한다. 영어로 다시 쓰인 줄인지는 `pages_ko`와 `prepared_en`의 차이로 판단한다.

| 분류 | 뜻 | 영문 화면에서 |
| --- | --- | --- |
| 한글 | 한글 단어 위의 표시 | 옮길 대상 |
| 바뀐 줄의 영문·수식 | 영어로 다시 쓰인 줄 안의 영문·숫자·수식 위의 표시 | 줄 안에서 자리가 밀릴 수 있어 옮길 대상 |
| 안 바뀌는 글자 | 그대로인 줄(수식, 원래 영어인 줄) 위의 표시 | 그대로 |
| 빈 곳 | 여백에 쓴 글씨·그림 | 그대로 |
| 글자와 겹친 글씨·그림 | 글자 줄보다 훨씬 큰 글씨·그림·화살표가 글자 위를 지나간 것 | 그대로 (확인 필요) |

획은 0.8초 동안 더 자라지 않으면 끝난 것으로 보고 그때 모양과 분류를 정한다. 그 시각까지의 화면만 쓰므로 실시간 처리와 조건이 같다.

- `events.csv`의 `target_text`(아래에 있는 글자)는 글자 인식(Tesseract) 결과라 한글이 깨진 곳이 있다.
- 표지처럼 파란 배경인 페이지는 색으로 필기를 가려낼 수 없어 건너뛴다.
- 필기가 검은 글자를 지나는 곳은 파랗게 보이지 않아 획이 끊겨 보인다. 0.3초 안에 24픽셀 안쪽에서 이어진 조각은 한 획으로 묶는다.

47분 영상을 CPU 2코어에서 처리하는 데 4분이 걸렸다.

## 필기: 짝 목록 만들기

어느 한국어 구가 어느 영어 구인지는 뜻을 알아야 정할 수 있다. 페이지마다 한국어 화면과 영문 문장을 Claude에 보내 짝 목록을 받아 `align_spec.json`에 적는다.
수업 전에 페이지마다 한 번만 하면 되고, 받은 목록은 사람이 고칠 수 있다.

```
python ..\..\scripts\screen\make_pairs.py
python ..\..\scripts\screen\make_pairs.py page_07 page_08
```

| 옵션 | 뜻 |
| --- | --- |
| (페이지 이름) | 그 페이지만 만든다. 빼면 `align_spec.json`에 아직 없는 페이지 전부 |
| --redo | 이미 있는 페이지도 다시 만든다 |
| --model | claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5(기본) |
| --effort | low, medium, high. 모델이 생각하는 양 |
| --show-prompt | API를 부르지 않고 보낼 그림과 요청문만 `work\pairs`에 저장 |

받은 응답은 화면과 맞춰 본다. 줄 수와 단어가 화면과 맞는지, 짝의 글자가 화면 글자에 실제로 있는지 확인하고, 안 맞는 것이 있으면 한 번 다시 요청한다.
그래도 안 맞는 짝은 빼고 적는다. 보낸 그림, 응답, 확인할 점은 `work\pairs`에 남는다. 표지처럼 파란 배경인 페이지는 건너뛴다.

## 필기: 대응표 만들기

한글 단어에 친 필기를 영문 화면의 맞는 단어 자리로 옮기려면, 한국어 구가 영문 화면의 어디로 갔는지 알아야 한다.
`align_spec.json`에 적어 둔 [한국어 구, 영어 구] 짝마다 양쪽 화면에서의 위치를 찾아 표로 만든다. API 키는 필요 없다.

```
python ..\..\scripts\screen\align_phrases.py
python ..\..\scripts\screen\align_phrases.py page_02
```

`align_spec.json`은 페이지마다 문단 목록이고, 문단 하나는 다음과 같다.

| 항목 | 뜻 |
| --- | --- |
| lines | `screen_spec.json`의 그 문단과 같은 값 (어느 문단인지 가리킨다) |
| ko | 화면에 보이는 한국어를 줄마다 그대로 적은 것. 단어 중간에서 줄이 바뀌면 거기서 끊어 적는다 |
| pairs | [한국어 구, 영어 구] 목록. 띄어쓰기는 무시하고 찾는다. 같은 글자가 여러 번 나오면 앞에서부터, 아직 안 쓴 곳을 쓴다 |

위치를 얻는 방법:

- 영어: `render_en.py`가 써넣으면서 글자마다 가로 범위를 기록한다. 그려진 위치 그대로다.
- 한국어: 줄의 글자 덩어리들을 단어 수만큼 묶는다. 묶음의 폭이 글꼴로 잰 단어 폭과 잘 맞고 넓은 빈틈에서 끊기는 나눔을 고른다. 단어 안에서는 글꼴의 글자 폭 비율로 나눈다.
- 수식 조각: 영문 화면으로 그대로 옮겨 간 수식(`screen_spec.json`의 `{@k:a-b}`)은 양쪽 위치를 이미 알고 있으므로 자동으로 짝짓는다. `align_spec.json`의 `ko`에는 `{F1}`, `{F2}`로 적는다.

결과는 `align` 폴더에 생긴다.

- `page_XX.json`, `page_XX.csv`: 짝마다 한국어 화면에서의 상자와 영문 화면에서의 상자. 줄이 바뀌는 구는 상자가 여러 개다
- `page_XX_strokes.csv`: 필기 획마다 그 아래의 한국어 구와 옮겨 갈 영어 구 (`ink\events.json`이 있을 때). 옮기지 않을 획은 `note`에 이유가 적힌다
- `check\page_XX.jpg`: 위는 한국어 화면, 아래는 영문 화면. 같은 번호·같은 색이 한 짝

영어 위치는 지금 다시 써넣은 화면 기준이다. 글꼴이 다른 컴퓨터에서 만든 `prepared_en`과는 위치가 다를 수 있어, 다르면 실행할 때 알려 준다. 그때는 `render_en.py`로 `prepared_en`을 다시 만든다.

## 필기: 옮겨 그리기

필기 이벤트 표(`ink\events.json`)와 대응표(`align\page_XX.json`)를 써서, 한글 단어에 친 필기를 영문 화면의 맞는 영어 구 자리로 옮겨 그린다.
대응표가 없는 페이지의 필기, 수식 위나 빈 곳의 필기는 제자리에 그린다. API 키는 필요 없다.

```
python ..\..\scripts\move_ink.py --delay 4
python ..\..\scripts\move_ink.py --start 15 --end 120 --out out\out_en_ink_p2.mp4
python ..\..\scripts\move_ink.py --start 15 --end 120 --delay 4 --out out\out_en_ink_p2_delay4.mp4
python ..\..\scripts\move_ink.py --start 15 --end 120 --compare 4 --stills 79,119 --out out\compare_ink_p2.mp4
python ..\..\scripts\move_ink.py --delay 4 --pairs-live
```

| 옵션 | 뜻 |
| --- | --- |
| --start, --end | 처리할 구간(초). 빼면 영상 전체 |
| --delay | 학생 화면을 늦춰 내보내는 시간(초). 이 안에 대상이 정해진 획은 처음부터 영어 자리에 그려진다 |
| --compare 초 | 비교 영상을 만든다. 왼쪽 위 원본, 오른쪽 위 제자리(3번 방식), 왼쪽 아래 옮김(지연 없음), 오른쪽 아래 옮김(그 초만큼 지연) |
| --stills | 비교 그림을 저장할 시각(초)을 쉼표로 구분. `out\ink_still_MMSS.jpg` |
| --pairs-live | 짝 목록을 수업 중에 만드는 경우로 합성한다 (아래 설명). 결과 파일 이름에 `_live`가 붙는다 |
| --pairs-log | --pairs-live에서 응답 시간을 읽을 `make_pairs.py` 기록 폴더 (기본 work\pairs) |
| --pairs-sec | --pairs-live에서 기록이 없는 페이지의 응답 시간(초). 기본은 기록 중 가장 긴 값 |
| --align-live | --pairs-live에서 수업 중에 받은 짝으로 만든 대응표 폴더. 빼면 `align`의 대응표를 그대로 쓴다 |
| --out | 결과 영상 (기본 out\out_en_ink.mp4, --compare이면 out\compare_ink.mp4) |

옮기는 방법:

- 획 아래의 한국어 구를 대응표에서 찾아, 획의 가운데 선(뼈대)을 한국어 구의 가로 범위에서 영어 구의 가로 범위로 옮기고 원래 펜 굵기로 다시 그린다. 영어 구가 더 길거나 짧아도 선 굵기는 같다.
- 밑줄과 글씨는 구마다 따로 옮긴다. 영어에서 떨어져 있는 구는 밑줄이 두 군데로 나뉜다.
- 동그라미는 끊지 않고, 감싼 구들에 해당하는 영어 구들을 한꺼번에 감싼다.
- 필기가 검은 글자를 지나며 끊긴 틈은 7픽셀까지 이어서 그린다.
- 동그라미나 글씨의 60% 넘게가 짝의 한국어 글자에서 20픽셀보다 멀면, 글자에 한 표시가 아니라 그 위를 지나간 그림·글씨로 보고 제자리에 둔다.

실시간 조건: 획이 어디로 갈지는 그 획이 끝나고 0.8초가 지나야 정해진다(`events.json`의 `decided`). 그 전에는 제자리에 그리고, 정해지면 옮긴다.
`--delay`만큼 화면을 늦춰 내보내면 그 사이에 정해진 획은 처음부터 영어 자리에 그려진다. `out\move_ink_report.csv`에 획마다 제자리에 보인 시간이 남는다.

짝 목록을 수업 중에 만드는 경우(`--pairs-live`): 영문 화면은 미리 만들어 두고, 짝 목록은 페이지가 처음 뜬 순간 요청한다고 본다.
응답이 오고 대응표가 만들어질 때까지 그 페이지의 필기는 제자리에 그리고, 준비되면 옮긴다. 다시 본 페이지는 만들어 둔 것을 바로 쓴다.
이 스크립트가 API를 부르지는 않는다. `make_pairs.py`를 실제로 실행해 받은 짝과 그때 걸린 시간(기록의 `seconds`, 여기에 대응표 만드는 시간 1초를 더한다)을 쓴다.
사람이 고친 `align_spec.json`과 섞이지 않게 따로 받아서 쓴다.

```
python ..\..\scripts\screen\make_pairs.py --redo --align work\pairs_live\align_spec.json --work work\pairs_live
python ..\..\scripts\screen\align_phrases.py --align work\pairs_live\align_spec.json --out work\pairs_live\align
python ..\..\scripts\move_ink.py --delay 4 --pairs-live --pairs-log work\pairs_live --align-live work\pairs_live\align
```

`--compare`와 함께 쓰면 아래 두 화면이 짝을 수업 전에 만들어 둔 경우(`align`)와 수업 중에 받은 경우(`--align-live`)가 된다.

- 한 획이 동그라미와 밑줄을 함께 그린 경우는 구마다 조각으로 나뉘어 동그라미가 끊길 수 있다.
- 구의 양 끝 밖으로 10픽셀보다 더 나간 필기는 옮기면서 잘린다.
- 긴 구 안의 글자 하나에만 친 동그라미처럼 짝을 찾지 못한 획은 제자리에 남는다.

## 필기: 한 번에 돌리기 (실시간 시뮬레이션)

위의 네 단계(이벤트 표 → 짝 목록 → 대응표 → 옮겨 그리기)를 한 프로그램에서 한다.
영상을 앞에서부터 한 번만 읽으면서 프레임마다 페이지 확인, 필기 추적, 옮겨 그리기를 하고, 화면을 `--delay`초 늦춰 내보낸다. 미리 만든 필기 표는 쓰지 않는다.

```
python ..\..\scripts\realtime_ink.py --pairs api
python ..\..\scripts\realtime_ink.py --pairs api --start 12 --end 300
python ..\..\scripts\realtime_ink.py --pairs prepared
python ..\..\scripts\realtime_ink.py --pairs replay --pairs-log work\pairs_live
```

| 옵션 | 뜻 |
| --- | --- |
| --pairs | 짝 목록을 어디서 얻는지. api: 새 페이지가 뜨면 그 자리에서 Claude API에 요청(기본), prepared: 수업 전에 만든 `align`의 대응표, replay: 저장된 응답과 그때 걸린 시간(시험용) |
| --pairs-log | replay에서 읽을 `make_pairs.py` 기록 폴더 (기본 work\pairs_live) |
| --model, --effort | api에서 쓸 모델과 생각하는 양 (기본 claude-opus-5-5) |
| --delay | 학생 화면을 늦춰 내보내는 시간(초). 기본 4 |
| --start, --end | 처리할 구간(초). 빼면 영상 전체 |
| --name | 결과 폴더 이름 (기본 rt_ink_<pairs>) |

결과는 `runs\rt_ink_<pairs>` 폴더에 생긴다.

- `out.mp4`: 영문 화면 + 옮긴 필기
- `strokes.csv`: 획마다 언제 대상이 정해졌고 어느 영어 구로 옮겼는지, 제자리에 보인 시간
- `pages.csv`: 페이지마다 처음 뜬 시각, 짝 목록이 준비된 시각, 요청 횟수
- `summary.txt`: 집계와 프레임 처리 시간
- `pairs\`, `align\`: 받은 응답과 그것으로 만든 대응표

동작:

- 짝 목록은 페이지가 처음 뜬 순간 요청한다. 응답을 기다리는 동안에도 필기 추적과 화면 내보내기는 계속한다.
- 응답이 와서 대응표가 만들어지면 그때까지 쌓인 획을 한꺼번에 옮긴다. 페이지마다 따로 기다리므로 앞 페이지의 응답이 늦어도 뒤 페이지는 밀리지 않는다.
- 요청이 걸려 있는 동안은 영상 시각이 실제 시각보다 앞서 가지 않게 기다린다. 응답은 "요청한 영상 시각 + 실제로 걸린 시간"부터 쓴다.
- 요청이 실패하면 그 페이지의 필기는 제자리에 두고 계속 간다.
- 영어 구의 위치는 `prepared_en`을 만든 컴퓨터와 글꼴이 같아야 맞는다. 다르면 실행 중에 알려 준다.

## 합본: 필기 + 자막 + 음성

필기를 옮긴 영문 화면 영상(`move_ink.py` 결과)에 영어 자막과 영어 음성을 입혀 한 영상으로 만든다.
전사, 번역, 음성 합성은 다시 하지 않는다. 자막은 `subs\en.srt`를 입히고, 소리는 `dub.py`가 만든 영상에서 그대로 가져온다.

```
python ..\..\scripts\merge_all.py
python ..\..\scripts\merge_all.py --start 980 --end 1086 --out-dir out\check
python ..\..\scripts\merge_all.py --video out\out_en_ink_live.mp4
```

| 옵션 | 뜻 |
| --- | --- |
| --video | 필기를 옮긴 영문 화면 영상 (기본 out\out_en_ink.mp4). 결과 이름은 이 이름 뒤에 붙는다 |
| --subs | 영어 자막 (기본 subs\en.srt) |
| --dub, --dub-bg | 소리를 가져올 영상 (기본 out\out_en_dub.mp4, out\out_en_dub_bg.mp4). --dub-bg 영상이 없으면 그 결과는 건너뛴다 |
| --out-dir | 결과를 둘 폴더 (기본 out) |
| --start, --end | 처리할 구간(초). 빼면 영상 전체 |

결과:

- `out\out_en_ink_subs.mp4`: 영문 화면 + 옮긴 필기 + 영어 자막. 소리는 원래 강의
- `out\out_en_ink_dub.mp4`: 위 화면 + 영어 음성
- `out\out_en_ink_dub_bg.mp4`: 위 화면 + 영어 음성 + 작게 깐 원래 강의 소리

자막과 음성은 시각을 옮기지 않고 그대로 얹는다. `move_ink.py --delay 4`의 결과는 화면을 4초 뒤로 민 영상이 아니라, 원래 강의 시각 그대로이고 옮길 자리만 4초 뒤까지 보고 정한 영상이기 때문이다.
실제 수업으로 치면 화면, 자막, 음성을 모두 같은 시간만큼 늦춰 내보내는 경우다.
화면을 다시 만드는 것은 자막을 입히는 단계뿐이라, 47분 영상을 CPU 4코어에서 1분쯤에 만든다.

## 새 차시 추가

`lessons/` 아래에 폴더를 만들고 `lecture01.mp4`를 넣는다. 1번을 하려면 `ko/`, `en/`도 넣는다.
폴더와 파일 경로에는 한글을 쓰지 않는다. (ffmpeg와 OpenCV가 한글 경로에서 오류를 낸다. 슬라이드 이미지 파일 이름은 한글이어도 된다.)

화면 구성이 다른 영상이면 각 스크립트 위쪽의 `RECT`(슬라이드 영역 좌표)를 다시 재야 한다.
