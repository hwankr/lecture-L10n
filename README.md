# lecture-L10n

한국어 강의 영상의 슬라이드 화면을 영문으로 바꾸는 실험 코드.

- **1번**: 미리 번역해 둔 영문 강의자료를 영상의 슬라이드 자리에 입힌다.
- **2번**: 강의자료 없이, 영상 화면만 보고 실시간처럼 번역해 영어 화면으로 바꾼다.
- **3번**: 미리 준비한 번역을 원본 줄 자리에 써넣은 화면을 만들어 두고, 강의 중에는 바로 교체한다.
- **자막**: 영상의 말소리를 한국어 글로 옮기고(전사), 영어로 번역해 자막으로 영상에 입힌다.
- **더빙**: 번역한 문장을 영어 음성으로 합성해, 원래 말한 시각에 맞춰 영상에 입힌다.

## 폴더 구조

```
lecture-L10n/
├─ scripts/                   실행 코드
│  ├─ build_timeline.py       [1번] 몇 초에 몇 페이지가 떠 있는지 표 만들기
│  ├─ compose_en.py           [1번] 영문 슬라이드로 교체 + 필기 얹기 + 음성 결합
│  ├─ extract_pages.py        페이지마다 필기가 가장 적은 화면 뽑기
│  ├─ realtime_sim.py         [2번] 실시간 시뮬레이션 (페이지 감지 → 번역 → 써넣기)
│  ├─ transcribe.py           [자막] 말소리를 한국어 글로 옮기기 (단어별 시각 포함)
│  ├─ translate_subs.py       [자막] 전사 결과를 영어로 번역해 영어 자막 만들기
│  ├─ burn_subs.py            [자막] 자막을 영상에 입히기
│  ├─ speech_text.py          [더빙] 자막용 영어를 읽을 문장으로 바꾸기 (수식 표기 → 읽는 말)
│  ├─ dub.py                  [더빙] 영어 음성 합성, 시간 맞춰 영상에 입히기
│  └─ screen/
│     ├─ detect_lines.py      화면에서 글자 줄 위치 찾기 (Tesseract)
│     └─ render_en.py         한국어 줄을 지우고 같은 자리에 영어 써넣기
├─ lessons/                   차시별 자료 (한 차시 = 한 폴더)
│  └─ w01-1/                  디지털통신 1주 1차시
│     ├─ lecture01.mp4        강의 영상
│     ├─ ko/  en/             한국어·영문 슬라이드 이미지 (1번 입력)
│     ├─ timeline.csv         build_timeline.py 결과
│     ├─ pages/  pages_ko/    영상에서 뽑은 화면 (pages_ko는 남은 필기를 지운 것)
│     ├─ screen_spec.json     사람이 다듬은 번역 (3번의 재료)
│     ├─ terms_ko.txt         전사할 때 주는 용어 힌트 (한 줄에 용어 하나)
│     ├─ prepared_en/         원본 줄 자리에 영어를 써넣은 화면 (3번)
│     ├─ out/                 1번 결과 영상
│     ├─ subs/                전사·번역 결과 (ko.json, ko.srt, en.json, en.srt)
│     ├─ dub/                 더빙 결과 (say.json, en.wav, report.csv)
│     ├─ runs/                2번 실행 결과 (실행마다 rt_<모델> 폴더)
│     ├─ work/                중간 산출물 (확인용 이미지, 줄 위치, 시험용 장면)
│     └─ meeting/             미팅에서 보여줄 자료 (00_README.md에 순서)
├─ meeting_4-4/               4차 미팅 작업 묶음 (과제별 스크립트·결과 복사본, 00_README.md에 설명)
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
- Claude API 키: 환경변수 `ANTHROPIC_API_KEY` (2번에서 사용)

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
$env:ANTHROPIC_API_KEY = "키"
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
$env:ANTHROPIC_API_KEY = "키"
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

## 새 차시 추가

`lessons/` 아래에 폴더를 만들고 `lecture01.mp4`를 넣는다. 1번을 하려면 `ko/`, `en/`도 넣는다.
폴더와 파일 경로에는 한글을 쓰지 않는다. (ffmpeg와 OpenCV가 한글 경로에서 오류를 낸다. 슬라이드 이미지 파일 이름은 한글이어도 된다.)

화면 구성이 다른 영상이면 각 스크립트 위쪽의 `RECT`(슬라이드 영역 좌표)를 다시 재야 한다.
