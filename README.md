# lecture-L10n

한국어 강의 영상의 슬라이드 화면을 영문으로 바꾸는 실험 코드.

- **전체 실행**: 한국어 강의자료와 강의 영상을 넣으면, 아래 단계를 모두 돌려 영문 강의자료와 합본 영상까지 만든다. 서로 기다릴 필요가 없는 단계는 동시에 돌린다.
- **영상만 있을 때**: 강의자료가 없으면 영상 화면에서 페이지를 나누고 필기를 지운 뒤, 화면의 글을 읽어 번역한다. 그것으로 강의자료(영문, 한국어 PPTX)를 만들고 영상의 화면도 바꾼다.
- **영상마다 다른 화면과 펜**: 슬라이드가 화면의 어디에 있는지, 교수 화면에 가린 곳이 어디인지, 무슨 색 펜을 쓰는지를 영상에서 찾는다. 웹에서 확인하고 고칠 수 있다.
- **수업 중에 미리 만들기**: 녹화되고 있는 파일을 따라가며 같은 일을 그때그때 해 둔다. 47분 강의에서는 녹화를 멈추고 16초 뒤에 합본 영상이 나왔다.
- **웹**: 강의 영상(과 있으면 강의자료)을 브라우저에서 올리면 전체 실행을 돌리고, 진행 상태와 결과를 보여 준다.
- **강의자료 번역**: 강의자료(PPTX)를 영어로 번역하고 레이아웃을 보정한다. 번역한 문장을 영상 화면에도 그대로 쓴다.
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
│  ├─ run_all.py              [전체 실행] 강의자료와 영상에서 합본 영상까지 모든 단계를 실행 (서로 상관없는 단계는 동시에)
│  ├─ live_lesson.py          [수업 중] 녹화되고 있는 파일을 따라가며 합본 영상까지 미리 만들기
│  ├─ translate_slides.py     [강의자료] PPTX를 영어로 번역하고 레이아웃 보정
│  ├─ export_slides.py        [강의자료] PPTX를 슬라이드마다 그림으로 내보내기 (ko 폴더)
│  ├─ pptx/
│  │  ├─ translate_pptx.py    번역 코드 (Colab 노트북에서 옮김)
│  │  └─ fix_layout.py        레이아웃 보정 코드 (Colab 노트북에서 옮김)
│  ├─ find_view.py            영상에서 슬라이드 영역, 가린 곳, 펜 색 찾기 (view.json)
│  ├─ view.py                 view.json 읽기, 펜 색 가려내기, 같은 페이지인지 보기 (여러 스크립트가 함께 쓴다)
│  ├─ find_pages.py           [영상만] 강의자료 없이 화면만 보고 페이지를 나눠 표 만들기
│  ├─ builds.py               [영상만] 글이 한 줄씩 나타나는 페이지들을 하나로 묶기
│  ├─ build_deck.py           [영상만] 화면에서 읽은 글과 번역으로 강의자료(PPTX) 만들기
│  ├─ build_timeline.py       [1번] 몇 초에 몇 페이지가 떠 있는지 표 만들기
│  ├─ compose_en.py           [1번] 영문 슬라이드로 교체 + 필기 얹기 + 음성 결합
│  ├─ extract_pages.py        페이지마다 필기를 지운 화면 뽑기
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
│  ├─ frames.py               영상을 구간으로 나눠 읽기 (여러 구간을 동시에 처리하는 스크립트들이 함께 쓴다)
│  └─ screen/
│     ├─ detect_lines.py      화면에서 글자 줄 위치 찾기 (Tesseract, 한글이 있는 줄은 API)
│     ├─ render_en.py         한국어 줄을 지우고 같은 자리에 영어 써넣기
│     ├─ make_spec.py         [강의자료] 영문 강의자료의 문장을 화면 줄 자리에 맞춰 screen_spec.json 만들기
│     ├─ make_pairs.py        [필기] 어느 한국어 구가 어느 영어 구인지 Claude에 물어 짝 목록 만들기
│     └─ align_phrases.py     [필기] 짝마다 양쪽 화면에서의 위치 기록 (대응표)
├─ web/                       웹 틀 (올리기 → 전체 실행 → 진행 상태 → 결과)
│  ├─ app.py                  [웹] 서버. 차시 만들기, 올리기, 실행·멈추기, 상태, 결과 내려받기
│  ├─ jobs.py                 차시 폴더에서 상태 읽기, 한 번에 하나씩 돌리는 대기 줄
│  ├─ runner.py               run_all.py를 따로 도는 프로세스로 띄우고 지켜보기
│  ├─ auth.py                 다른 컴퓨터에서 열 때의 로그인 (보기 비밀번호, 관리 비밀번호)
│  ├─ pack.py                 끝난 차시를 보기용 서버에 옮길 zip으로 묶기
│  ├─ static/                 화면 (index.html, login.html, app.js, style.css)
│  └─ demo/                   시험 모드: 실제 단계 대신 가짜 단계로 화면만 돌려 보기
├─ deploy/                    다른 사람의 컴퓨터에서도 보게 하기 (README.md에 순서, start.sh로 서버에서 켜기)
├─ lessons/                   차시별 자료 (한 차시 = 한 폴더)
│  └─ w01-1/                  디지털통신 1주 1차시
│     ├─ lecture01.mp4        강의 영상
│     ├─ slides_ko.pptx       한국어 강의자료 (전체 실행의 입력)
│     ├─ slides_en.pptx       영문 강의자료 (translate_slides.py 결과. 사람이 고쳐도 된다). 영상만 있으면 build_deck.py 결과
│     ├─ slides_ko_video.pptx 영상 화면에서 되살린 한국어 강의자료 (영상만 있을 때. build_deck.py 결과)
│     ├─ view.json            슬라이드 영역, 가린 곳, 펜 색 (find_view.py 결과. 사람이 고쳐도 된다)
│     ├─ captions.json        자막 위치 (웹에서 고르거나 직접 적는다. 없으면 화면 아래)
│     ├─ fixes.json           사람이 고친 필기와 자막 (웹의 "확인할 곳"에서 고치거나 직접 적는다. 없으면 고친 것이 없는 것)
│     ├─ ko/  en/             한국어·영문 슬라이드 이미지 (1번 입력)
│     ├─ timeline.csv         build_timeline.py 결과
│     ├─ pages/  pages_ko/    영상에서 뽑은 화면 (pages_ko는 남은 필기를 지운 것)
│     ├─ screen_spec.json     화면에 써넣을 번역 (3번의 재료). 사람이 다듬은 것 또는 make_spec.py 결과
│     ├─ align_spec.json      한국어 구와 영어 구의 짝 목록 (대응표의 재료. make_pairs.py 결과 또는 직접 작성)
│     ├─ terms_ko.txt         전사할 때 주는 용어 힌트 (한 줄에 용어 하나)
│     ├─ prepared_en/         원본 줄 자리에 영어를 써넣은 화면 (3번)
│     ├─ out/                 1번 결과 영상
│     ├─ subs/                전사·번역 결과 (ko.json, ko.srt, en.json, en.srt)
│     ├─ dub/                 더빙 결과 (say.json, en.wav, en.m4a, en_bg.m4a, report.csv)
│     ├─ ink/                 필기 이벤트 결과 (events.csv, events.json, clears.csv, summary.txt, check/)
│     ├─ align/               대응표 결과 (page_XX.json, page_XX.csv, page_XX_strokes.csv, check/)
│     ├─ runs/                2번 실행 결과 (실행마다 rt_<모델> 폴더), 필기 실시간 실행 결과 (rt_ink_<pairs> 폴더)
│     ├─ work/                중간 산출물 (확인용 이미지, 줄 위치, 시험용 장면, 수업 중에 만들 때의 기록 live/)
│     └─ meeting/             미팅에서 보여줄 자료 (00_README.md에 순서)
├─ meeting_4-4/               4차 미팅 작업 묶음 (과제별 스크립트·결과 복사본, 00_README.md에 설명)
├─ .env                       API 키와 웹 비밀번호 (깃에 올리지 않음. 형식은 .env.example)
├─ requirements.txt           (requirements-view.txt는 결과를 보여 주기만 하는 서버용)
└─ .gitignore                 영상, 강의자료, 결과물은 깃에서 제외
```

## 준비

```
pip install -r requirements.txt
```

추가로 필요한 것:

- ffmpeg
- Tesseract OCR: `tesseract --list-langs`에 `kor`가 보여야 한다. (2번, 3번 화면 만들기에서 사용)
- 강의자료를 그림으로 내보낼 때: PowerPoint(윈도우) 또는 LibreOffice
- (선택) NVIDIA 그래픽카드가 있을 때: `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` (내려받는 크기 약 1.3GB). 전사를 그래픽카드로 한다. 47분 강의에서 8분 23초 → 1분 12초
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

## 전체 실행

차시 폴더에 강의 영상(`lecture01.mp4`)과 한국어 강의자료(`slides_ko.pptx`)를 넣고 실행하면, 아래에 설명한 단계를 모두 돌린다.
강의자료가 없으면 영상만 넣는다. 그때 달라지는 단계는 아래 "영상만 있을 때"에 있다.

```
python ..\..\scripts\run_all.py --list
python ..\..\scripts\run_all.py --dry-run
python ..\..\scripts\run_all.py
python ..\..\scripts\run_all.py --from render
python ..\..\scripts\run_all.py --only ink move
```

| 옵션 | 뜻 |
| --- | --- |
| --list | 단계와 지금 상태만 본다. 아무것도 실행하지 않는다 |
| --dry-run | 실행할 명령과, 시작 전에 고쳐야 할 것(빠진 입력, 프로그램, 모듈, API 키)만 출력 |
| --from 단계 | 그 단계부터 끝까지 다시 실행 (앞 단계의 입력을 고쳤을 때) |
| --to 단계 | 그 단계까지만 실행 |
| --only 단계 ... | 고른 단계만 다시 실행. 뒤 단계는 건드리지 않는다 |
| --extra | 필기를 옮기지 않은 예전 형태의 영상까지 만든다 (screen, subs, dub_video 단계). 합본 영상을 만드는 데는 쓰지 않아서 기본으로는 하지 않는다 |
| --jobs N | 동시에 돌릴 단계 수의 한도. 1이면 한 단계씩 차례로 (기본: 한도 없음) |
| --force | 모든 단계를 다시 실행 |
| --redo-api | API를 쓰는 단계에서 이미 받은 결과도 다시 받는다. 사람이 고친 `screen_spec.json`, `align_spec.json`도 다시 만들어진다 |
| --lesson, --video | 차시 폴더 (기본: 지금 폴더), 강의 영상 파일 이름 (기본 lecture01.mp4) |

단계 순서 (괄호 안은 스크립트, [API]는 Claude API를 쓰는 단계):

| 단계 | 하는 일 | 결과 |
| --- | --- | --- |
| pptx | 강의자료 번역 + 레이아웃 보정 (translate_slides.py) [API] | slides_en.pptx |
| slides | 강의자료를 슬라이드마다 그림으로 (export_slides.py) | ko/ |
| view | 슬라이드 영역, 가린 곳, 펜 색 찾기 (find_view.py) | view.json |
| timeline | 몇 초에 몇 페이지인지 (build_timeline.py) | timeline.csv |
| pages | 페이지마다 필기를 지운 화면 (extract_pages.py) | pages/ |
| lines | 글자 줄 위치 (screen/detect_lines.py --ask) [API] | work/lines/ |
| spec | 영문 강의자료의 문장을 화면 줄 자리에 맞춤 (screen/make_spec.py) [API] | screen_spec.json |
| render | 영문 화면 (screen/render_en.py) | prepared_en/, pages_ko/ |
| transcribe | 전사 (transcribe.py) | subs/ko.json, ko.srt |
| translate | 자막 번역 (translate_subs.py) [API] | subs/en.json, en.srt |
| say | 읽을 문장 (speech_text.py) [API] | dub/say.json |
| dub | 영어 음성, 거기에 원래 소리를 작게 깐 것 (dub.py --sound-only --bg 0.15) | dub/en.m4a, en_bg.m4a, en.wav, report.csv |
| ink | 필기를 획 단위로 떼기 (ink_events.py --no-speech) | ink/events.json |
| ink_table | 획마다 그때의 말을 붙인 표 (ink_events.py --table-only) | ink/events.csv |
| pairs | 짝 목록 (screen/make_pairs.py) [API] | align_spec.json |
| align | 대응표 (screen/align_phrases.py) | align/ |
| move | 필기 옮겨 그리기 (move_ink.py --delay 4) | out/out_en_ink.mp4 |
| ink_subs | 필기를 옮긴 영상에 자막 입히기 (burn_subs.py) | out/out_en_ink_subs.mp4 |
| merge | 합본: 자막까지 넣은 영상에 영어 음성 입히기 (merge_all.py --with-subs) | out/out_en_ink_dub.mp4, out_en_ink_dub_bg.mp4 |

`--extra`를 주면 더 하는 단계 (필기가 원래 자리에 있는 영상):

| 단계 | 하는 일 | 결과 |
| --- | --- | --- |
| screen | 영상의 화면을 영문 화면으로 교체 (realtime_sim.py --translator prepared) | runs/rt_prepared/out.mp4 |
| subs | 자막 입히기 (burn_subs.py) | out/out_en_subs.mp4 |
| dub_video | 영어 음성 입히기 (merge_all.py) | out/out_en_dub.mp4, out_en_dub_bg.mp4 |

실행 규칙:

- 필요한 것이 다 만들어진 단계부터 바로 시작한다. 그래서 전사를 하는 동안 화면 번역과 필기 추적이 함께 돈다. 음성 합성은 다른 단계가 쓰고 남는 코어로 돈다.
- 결과가 이미 있는 단계는 건너뛴다. 어떤 단계의 결과가 바뀌면 그 결과를 쓰는 뒤 단계도 다시 실행한다. 다시 실행했는데 결과가 전과 같으면 뒤 단계는 건드리지 않는다.
- API를 쓰는 단계는 이미 받은 결과를 그대로 쓰고 빠진 것만 새로 요청한다. 처음부터 다시 받으려면 `--redo-api`.
- `slides_ko.pptx`가 없으면 영상만으로 만든다 (아래 "영상만 있을 때"). 다만 손으로 준비한 `ko\` 폴더가 있으면 pptx, slides, spec 단계는 하지 않고 `ko\`와 `screen_spec.json`을 쓴다.
- `view.json`을 고치고 다시 실행하면 그 값을 쓰는 단계(timeline, pages, ink, align, move)를 다시 한다. 그 결과가 바뀐 만큼만 뒤 단계로 이어지고, 화면 번역은 글자 줄의 위치가 달라진 페이지만 새로 받는다.
- 영문 강의자료(`slides_en.pptx`)와 `ko\`의 그림은 이미 있으면 `--from`, `--force`로도 다시 만들지 않는다. 다시 만들려면 `--only pptx` (그림은 폴더를 비운 뒤 `--only slides`).
- 한 단계가 실패하면 새 단계를 시작하지 않고, 이미 돌던 단계가 끝나면 멈춘다. 중간에 꺼졌을 때도 같은 명령을 다시 실행하면 끝나지 않은 단계부터 이어서 한다. 쓰다 만 결과 파일은 완료로 보지 않는다.
- 진행 상태는 `work\run_all\status.json`에 단계마다 남는다 (상태, 걸린 시간, 명령). 단계별 출력은 `work\run_all\NN_이름.log`.

47분 강의 한 편을 처음부터 끝까지 만드는 데 8분 32초가 걸렸다 (라이젠 7 7800X3D 8코어, 전사는 RTX 4060 Ti로). 같은 컴퓨터에서 한 단계씩 차례로 돌리던 때는 63분이었다.
가장 오래 걸린 것은 영어 음성 6분 13초와 필기 옮겨 그리기 3분 12초다 (다른 단계와 함께 돌면서 걸린 시간). 그래픽카드가 없으면 전사에 8분 23초가 걸리고, 그때의 전체 시간은 재지 않았다.

### 영상만 있을 때

`slides_ko.pptx`가 없으면 pptx, slides 단계가 빠지고 앞부분이 이렇게 바뀐다. 전사부터 뒤는 같다.

| 단계 | 하는 일 | 결과 |
| --- | --- | --- |
| view | 슬라이드 영역, 가린 곳, 펜 색 찾기 (find_view.py) | view.json |
| timeline | 화면이 바뀌는 곳에서 페이지를 나누고, 다시 나온 페이지는 같은 번호로 묶기 (find_pages.py) | timeline.csv |
| pages | 페이지마다 필기를 지운 화면. 글이 한 줄씩 나타나는 페이지들도 여기서 묶는다 (extract_pages.py --builds) | pages/ |
| lines | 글자 줄 위치 (screen/detect_lines.py --ask) [API] | work/lines/ |
| spec | 화면의 글을 읽어 번역 (screen/make_spec.py --screen-only) [API] | screen_spec.json |
| deck | 읽은 글과 번역으로 강의자료 만들기 (build_deck.py) | slides_en.pptx, slides_ko_video.pptx |
| render | 영문 화면 (screen/render_en.py) | prepared_en/, pages_ko/ |

- 만든 강의자료는 글을 지운 화면을 바탕 그림으로 깔고, 문단마다 글상자를 올린 PPTX다. 글은 PowerPoint에서 고칠 수 있고, 그림과 표의 선은 바탕 그림의 일부라 따로 고칠 수 없다. 화질은 영상의 화질을 넘지 못한다.
- 영상에 한 번도 나오지 않은 슬라이드는 만들 수 없다. 교수 화면에 내내 가려져 있던 곳은 둘레의 색으로 채운다.
- 영문 강의자료를 고쳐도 영상의 화면은 바뀌지 않는다. 화면은 `screen_spec.json`을 고친 뒤 `run_all.py --from render`로 바꾼다. 강의자료까지 다시 만들려면 `--from deck` (PowerPoint에서 고친 `slides_en.pptx`를 덮어쓴다).
- 영상만으로 만들기 시작한 차시에 나중에 `slides_ko.pptx`를 넣지 않는다. 페이지 번호가 슬라이드 번호와 다를 수 있다. 새 차시를 만든다.

### 슬라이드 영역과 펜 색 (view.json)

영상마다 슬라이드가 놓인 자리와 펜 색이 달라서, 첫 단계에서 찾아 `view.json`에 적는다. 좌표는 영상의 픽셀이다.

```
python ..\..\scripts\find_view.py
python ..\..\scripts\find_view.py --redo
```

```
{"frame": [1280, 720], "slide": [0, 0, 1280, 720], "cover": [[1000, 560, 280, 160]],
 "pens": [{"name": "빨강", "color": [230, 32, 32]}], "checked": false}
```

| 값 | 뜻 |
| --- | --- |
| frame | 영상의 크기 |
| slide | 슬라이드 영역 [왼쪽, 위, 너비, 높이] |
| cover | 슬라이드를 가리고 있는 교수 화면 같은 곳. 페이지를 비교하고 필기를 찾을 때 보지 않고, 완성 영상에는 원래 화면 그대로 둔다 |
| pens | 필기에 쓴 펜 색 [빨강, 초록, 파랑]. 여러 개면 모두 필기로 본다. 비어 있으면 필기가 없는 강의로 본다 |
| checked | 사람이 웹에서 확인했는지 |

- 찾은 것은 `work\view\check.jpg`에서 본다. 틀렸으면 웹의 "화면 영역과 펜 색"에서 고치거나 `view.json`을 직접 고친 뒤 다시 실행한다.
- 이미 있는 `view.json`은 다시 만들지 않는다. 다시 찾으려면 `find_view.py --redo`.
- 이 파일이 생기기 전에 만든 차시(`view.json` 없음)는 1주 1차시의 값(1280x720 영상의 376, 108, 893x502, 파란 펜)을 그대로 쓴다.
- 슬라이드에 펜과 비슷한 색(주황 칸과 빨간 펜 등)이 있으면 그 페이지에서만 펜 색의 범위를 좁혀서 본다. 바탕이 펜과 거의 같은 색인 페이지는 필기를 가려내지 않는다.
- 검은 펜, 흰 펜, 형광펜은 찾지 못한다. 글자나 바탕과 색으로 구별되지 않는다.

### 자막 위치 (captions.json)

영어 자막을 놓을 곳을 차시마다 정한다. 웹의 "자막 위치"에서 고르거나 `captions.json`을 직접 적는다. 파일이 없으면 화면 아래다.

```
{"place": "bottom", "margin": 22}
```

| 값 | 뜻 |
| --- | --- |
| place | `bottom` 화면 아래, `top` 화면 위, `outside` 영상 밖 |
| margin | 화면 끝에서 띄우는 거리 (세로 720 화면 기준, 0~330). `outside`에서는 쓰지 않는다 |

- `outside`는 영상 아래에 검은 띠를 붙이고 거기에 자막을 놓는다. 슬라이드를 가리지 않는 대신 영상의 세로가 길어진다 (1280x720 → 1280x816).
- 바꾼 뒤 다시 실행하면 자막 입히기(ink_subs)와 음성 입히기(merge)만 다시 한다. API는 쓰지 않는다.
- 수업 중에 미리 만들기에서도 같은 파일을 읽는다. 수업 전에 차시 폴더에 넣어 둔다.

### 확인할 곳과 고친 것 (fixes.json)

필기 옮기기(move)가 끝나면 잘못 옮겼을 수 있는 필기를 `out\ink_check.json`에 적는다. 웹의 "확인할 곳"은 그 필기와, 번역 단계가 불확실하다고 적어 둔 자막만 모아 보여 준다.
고친 것은 `fixes.json`에 따로 적히므로, 필기를 다시 떼어 내거나 영상을 다시 만들어도 남는다. 직접 적어도 된다.

```
{"ink":  [{"page": 7, "t0": 2158.9, "box": [232, 71, 330, 104], "do": "move", "to": [[262, 78, 320, 97]], "words": ["Y", "=", "aX+b"]}],
 "subs": [{"id": 841, "ko": "...", "do": "text", "en": "..."}]}
```

| 값 | 뜻 |
| --- | --- |
| ink의 page, t0, box | 고칠 획. 획의 번호는 다시 떼어 내면 바뀌므로 페이지, 그리기 시작한 시각(초), 슬라이드 안에서의 자리로 찾는다 |
| ink의 do | `move` 고른 영어(to) 위로, `keep` 제자리, `hide` 지우기, `ok` 지금 그대로 맞음 |
| subs의 id, ko | 고칠 자막 문장의 번호와 한국어 (`subs\en.json`). 한국어가 달라졌으면 쓰지 않는다 |
| subs의 do | `text` 영어를 en으로 바꿈, `ok` 지금 그대로 맞음 |

| 신호 | 뜻 |
| --- | --- |
| 제자리에 남음 | 글자가 영어로 바뀐 자리에 필기가 그대로 있다 |
| 일부만 가리킴 | 필기는 한국어 구의 일부만 가리키는데, 영어에서는 구 전체로 옮겼다 |
| 두 줄로 나뉨 | 동그라미가 감쌀 영어 구가 두 줄로 나뉘었다 |
| 여러 구 | 필기 하나가 구를 셋 넘게 가리킨다 |
| 일부가 사라짐 | 옮기면서 필기의 많은 부분이 없어졌다 |

- 고친 뒤 다시 실행하면 필기는 move부터(고친 곳이 있는 1분짜리 구간만 다시 그린다), 자막은 translate부터 다시 한다. 고친 자막 때문에 음성도 바뀌므로 say와 dub이 이어진다.
- 신호는 의심스러운 곳을 고르는 것이라, 맞게 옮긴 것도 들어 있고 틀린 것이 빠질 수도 있다. 목록에 없는 곳은 웹에서 시각을 적어 찾는다.
- 한 순간의 그림만 보려면 `python ..\..\scripts\ink_check.py --page 7 --at 2160.5 --out a.jpg` (위가 원본, 아래가 결과).

## 수업 중에 미리 만들기

전체 실행은 녹화가 끝난 영상을 한꺼번에 처리한다. 이 방법은 같은 일을 수업을 하는 동안 앞에서부터 조금씩 해 두어서, 녹화를 멈추면 마지막 1분 남짓만 남게 한다.
47분 강의를 실제 속도로 흘려보내며 재 보니, 녹화를 멈춘 뒤 16초 만에 합본 영상이 나왔다.

```
python ..\..\scripts\live_lesson.py D:\녹화
python ..\..\scripts\live_lesson.py D:\녹화\오늘.mkv
```

1. 새 차시 폴더에 `slides_ko.pptx`만 넣고(있으면 `terms_ko.txt`도) 수업 전에 켠다. 뒤에는 녹화 파일이 생길 폴더나 녹화 파일의 이름을 적는다. 강의자료 번역과 모델 불러오기가 끝나면 "준비됐습니다"라고 나온다 (25초쯤 걸린다).
2. 같은 컴퓨터에서 녹화를 시작하고 수업을 한다. 어디까지 만들었는지 1분마다 한 줄씩 나온다.
3. 녹화를 멈춘다. 멈춘 것을 스스로 알아채고, 남은 것을 마저 해서 합본 영상을 만든다.

지켜야 할 것:

- **녹화는 mkv로 한다** (OBS: 설정 > 출력 > 녹화 형식). mkv는 쓰이는 도중에도 읽을 수 있다. mp4는 녹화가 끝나야 읽을 수 있어서, 끝난 뒤에 한꺼번에 처리하게 된다.
- 강의자료(`slides_ko.pptx`)가 있어야 한다. 영상만으로 만드는 것은 녹화가 끝난 뒤의 전체 실행에서만 된다.
- 녹화 화면의 구성이 1주 1차시와 다르면, 같은 구성으로 녹화한 예전 영상에서 만든 `view.json`을 차시 폴더에 미리 넣어 둔다. 없으면 1주 1차시의 값(1280x720, 파란 펜)으로 본다.
- 수업 중에는 인터넷이 되어야 한다. 번역 요청이 실패하면 쉬었다가 다시 한다 (10초, 30초, 그 뒤로 1분마다 세 번).
- 수업하는 동안 CPU를 많이 쓰는 다른 프로그램은 꺼 둔다. 다른 프로그램들이 CPU를 30~45% 쓰고 있을 때 2분짜리를 시험하니, 녹화가 끝난 뒤 61초가 걸렸다.

| 옵션 | 뜻 |
| --- | --- |
| --video | 녹화가 끝난 뒤 차시 폴더에 둘 이름 (기본 lecture01.mp4) |
| --device | 전사를 할 곳. auto(기본), cpu, cuda (전사 스크립트와 같다) |
| --model, --translator, --voice | 음성 인식 모델, 번역 모델, 영어 음성의 목소리 |
| --keep | 수업 중에 쓴 화면 조각과 소리를 지우지 않는다 |

수업 중에 하는 일 (방법은 전체 실행의 단계들과 같고, 앞에서부터 조금씩 한다):

| 무엇 | 언제 |
| --- | --- |
| 화면이 몇 페이지인지 보기 | 녹화 파일에 10초가 쌓일 때마다 |
| 영문 화면, 짝 목록, 대응표 만들기 | 페이지가 처음 나왔을 때 한 번 (페이지마다 26~50초) |
| 필기를 추적해 옮겨 그리기, 자막 입히기 | 그 페이지가 준비되면 이어서. 1분짜리 영상 조각으로 쌓아 둔다 |
| 전사 | 18~30초마다, 말이 가장 오래 쉬는 곳에서 끊어서 |
| 자막 번역, 읽을 문장, 영어 음성 | 말이 1분 모일 때마다 |
| 조각을 이어 붙여 소리와 합치기 | 녹화가 끝난 뒤 |

결과는 전체 실행과 같은 이름으로 남고, 녹화한 것도 `lecture01.mp4`로 옮겨 담는다. 그래서 번역이나 짝 목록을 고친 뒤에는 `run_all.py --from 단계`로 이어서 하면 된다.

| 기록 | 내용 |
| --- | --- |
| work\live\progress.csv | 1분마다 어디까지 녹화됐고, 필기, 전사, 번역, 음성이 어디까지 됐는지 (초) |
| work\live\summary.txt | 녹화가 끝난 뒤 무엇이 몇 초에 끝났는지 |
| work\live\log.txt, pages\ | 화면에 나온 내용, 페이지마다 돌린 스크립트의 출력 |

47분 강의(1주 1차시)를 실제 속도로 mkv에 옮겨 쓰면서 잰 것 (라이젠 7 7800X3D 8코어, 전사는 RTX 4060 Ti로):

- 수업 중에는 녹화보다 전사가 18초, 필기가 19초, 번역이 51초, 음성이 82초 뒤에서 따라갔다 (평균. 가장 벌어졌을 때는 음성이 138초). CPU는 평균 20%, 가장 바쁠 때 71%를 썼다.
- 녹화를 멈춘 뒤 3초에 전사, 5초에 필기, 7초에 번역, 8초에 자막, 15초에 음성, 16초에 소리와 합치기가 끝났다. 중간 결과를 정리하는 데 4초가 더 걸렸다.
- 그래픽카드가 없어도 된다. 3분짜리를 두 배 속도로 흘려보내며 CPU로 전사해도 밀리지 않았고, 끝난 뒤 24초가 걸렸다 (이 시험은 번역 응답을 저장해 둔 것으로 대신했다).

알아 둘 것:

- 수업이 끝나기 직전에 처음 보는 페이지가 나오면, 그 페이지를 준비하는 시간만큼 더 걸린다. 끝나기 10초 전에 새 페이지가 나온 짧은 시험에서는 39초가 걸렸다.
- 전사를 짧게 끊어서 하므로 한꺼번에 한 전사와 조금 다르다 (글자의 94%가 같다. 그래픽카드와 CPU의 차이와 비슷하다).
- 중간에 꺼지면 이어서 하지 못한다. 녹화가 끝난 뒤 새 차시 폴더에서 전체 실행으로 만든다.

## 웹으로 실행

브라우저에서 강의 영상(과 있으면 한국어 강의자료)을 올리면 위의 전체 실행을 돌리고, 진행 상태와 결과를 보여 주는 틀이다. 동시에 도는 단계는 함께 "실행 중"으로 보인다.
차시 폴더가 아니라 프로젝트 폴더(`lecture-L10n`)에서 켠다.

```
python web\app.py
python web\app.py --port 8080
python web\app.py --login
python web\app.py --demo
```

켠 뒤 브라우저에서 `http://127.0.0.1:8000`을 연다. 끄려면 Ctrl+C.

| 옵션 | 뜻 |
| --- | --- |
| --port | 포트 (기본 8000) |
| --host | 듣는 주소 (기본 127.0.0.1: 이 컴퓨터에서만 열린다). `0.0.0.0`이면 다른 컴퓨터에서도 열리고 로그인을 쓴다 |
| --login | 이 컴퓨터에서만 들을 때도 로그인을 쓴다 (터널로 밖에 보여 줄 때) |
| --view-only | 보기 비밀번호만 받는다. 아무도 올리거나 실행할 수 없다 |
| --lessons 폴더 | 차시 폴더들을 두는 곳 (기본 `lessons`) |
| --demo | 시험 모드. 실제 단계 대신 몇 초짜리 가짜 단계를 돌린다 (아래 설명) |

화면은 세 가지다.

| 화면 | 하는 일 |
| --- | --- |
| 차시 목록 | `lessons` 아래의 차시 폴더와 상태. 명령줄에서 돌린 차시(`w01-1`)도 같이 보인다 |
| 새 차시 | 차시 이름, 강의 영상(MP4 파일이나 유튜브 링크), 한국어 강의자료(PPTX, 없어도 된다), 용어 힌트를 넣고 올린다. 강의자료의 슬라이드 순서는 영상의 페이지 순서와 같아야 한다. `lessons\<이름>` 폴더에 `lecture01.mp4`, `slides_ko.pptx`, `terms_ko.txt`로 저장하고 바로 실행한다 |
| 차시 하나 | 단계별 상태와 걸린 시간, 지금 단계의 출력, 실행과 멈추기, 결과 (영문 강의자료 내려받기, 합본 영상 세 가지를 보고 내려받기). 끝난 단계는 "결과 보기"로 그 단계가 만든 그림, 영상, 음성, 표, 자막을 펼쳐 본다. "화면 영역과 펜 색"에서 자동으로 찾은 값을 확인하고 고친다. "자막 위치"에서 자막을 놓을 곳을 고른다. "확인할 곳"에서 잘못 옮긴 필기와 불확실한 자막을 고친다 |

동작:

- 실행은 `python scripts\run_all.py --lesson <차시 폴더>`를 따로 도는 프로세스로 띄우는 것이다. 단계 순서, 건너뛰기, 이어서 실행은 위의 실행 규칙 그대로다.
- 한 번에 한 차시만 돈다. 그동안 실행을 누른 다른 차시는 줄을 서고, 앞의 것이 끝나면 시작한다.
- 시작 전 점검(빠진 프로그램, 파이썬 모듈, API 키)에 걸리면 실행하지 않고, 고칠 것을 화면에 보여 준다.
- 멈추기를 누르면 돌던 단계의 프로세스까지 함께 끈다. 다시 실행하면 그 단계부터 이어서 한다. 실패한 차시도 같다.
- 웹 서버를 꺼도 돌던 실행은 계속된다. 서버를 다시 켜면 이어서 보이고, 줄을 서 있던 차시도 다시 줄에 선다.
- 결과 파일은 그것을 만드는 단계가 끝난 뒤에만 내준다 (영문 강의자료는 첫 단계가 끝나면, 합본 영상은 마지막 단계가 끝나면). 단계별 결과도 그 단계가 끝나면 바로 볼 수 있다. 보여 줄 파일의 목록은 `web\jobs.py`의 `STEP_RESULTS`에 있다.
- 화면 영역과 펜 색은 실행이 끝나기를 기다리지 않고 자동으로 찾은 값으로 계속 간다. 틀렸으면 멈추고 고친 뒤 "이어서 실행"을 누른다. 그 값에 영향을 받는 단계만 다시 한다. 네모를 끌어 영역을 맞추고, 펜 색은 그림에서 필기를 눌러 더한다. 다른 장면을 보며 고를 수 있다.
- 자막 위치는 영상의 한 장면 위에서 미리 보며 고른다. 아래, 위, 영상 밖 가운데 고르고, 자막을 끌거나 화살표 키로 높이를 맞춘다. 다 만든 차시에서 "저장하고 다시 만들기"를 누르면 자막 입히기부터 바로 다시 한다. 실행 중에도 자막을 입히기 전까지는 바꿀 수 있다.
- 확인할 곳은 영상을 다 만든 뒤에 나온다. 필기는 원본과 결과를 나란히 보며, 왼쪽에서 획을 고르고 오른쪽에서 영어 낱말을 끌어 고르면 그리로 옮겨진다. "제자리에 두기", "지우기", "맞음"도 있다. 자막은 원래 소리를 듣고 문장을 고친다. 고친 것은 바로 적히고, "고친 N개 넣어 다시 만들기"를 누르면 영상에 들어간다. 이 목록이 생기기 전에 만든 차시는 "필기 다시 만들고 찾기"를 먼저 누른다.
- 유튜브 링크를 넣으면 서버가 영상을 받아 `lecture01.mp4`로 두고, 그 뒤는 파일을 올렸을 때와 같다 (아래 "유튜브 링크로 만들기").
- 올린 입력은 웹에서 바꾸거나 지울 수 없다. 바꾸려면 새 차시를 만든다. 차시를 지우려면 폴더를 지운다.

### 유튜브 링크로 만들기

새 차시 화면의 강의 영상에서 "유튜브 링크"를 고르고 링크를 넣는다. 본인이 올렸거나 영상 주인(교수님)에게 허락받은 영상에만 쓴다.
유튜브 약관은 서비스가 허용하거나 사전에 서면 허락을 받은 경우가 아니면 내려받지 못하게 하므로, 남의 영상에는 쓰지 않는다. 밖에 서비스로 내놓기 전에는 약관을 다시 확인한다.

- 내려받기는 yt-dlp가 한다 (`pip install -r requirements.txt`). Node.js 20 이상(또는 deno)과 ffmpeg가 있어야 한다.
- 720p까지의 MP4(H.264)로 받는다. 시험한 강의들과 같은 크기다 (`web\youtube.py`의 `MAX_HEIGHT`).
- 공개 영상과 일부 공개 영상만 받을 수 있다. 로그인 정보를 쓰지 않으므로 비공개, 회원 전용, 나이 제한 영상은 받지 못한다. 생방송은 끝난 뒤에 받는다.
- 유튜브가 자동으로 받는 것을 막으면 우회하지 않고 멈춘다. 그때는 영상 주인이 유튜브 스튜디오의 콘텐츠 메뉴에서 MP4로 내려받아 파일로 올린다.
- 한 번에 하나씩 받는다. 받는 중에 웹 서버를 끄면 멈추고, 다시 켜서 "링크에서 다시 받기"를 누르면 받은 데부터 이어서 받는다.
- 유튜브가 방식을 바꿔 갑자기 안 되면 `pip install -U yt-dlp yt-dlp-ejs`로 새 판을 설치하고 웹 서버를 다시 켠다.

### 다른 컴퓨터에서 보기

교수님 컴퓨터처럼 다른 곳에서 열게 할 때는 로그인을 쓴다. 비밀번호가 없으면 켜지지 않는다. 내 컴퓨터를 잠깐 열어 주는 방법과 서버를 빌리는 방법은 [deploy/README.md](deploy/README.md)에 있다.

| 비밀번호 (`.env`) | 할 수 있는 것 |
| --- | --- |
| `LECTURE_L10N_WEB_VIEW_PASSWORD` | 결과 보기와 내려받기. 올리기, 실행, 멈추기, 로그는 서버가 막는다. 입력이 빠진 차시는 목록에 나오지 않는다 |
| `LECTURE_L10N_WEB_ADMIN_PASSWORD` | 전부 (실행하면 API 요금이 나간다) |

- `python web\auth.py`가 두 비밀번호를 만들어 `.env`에 적고 보여 준다. 이미 있는 것은 그대로 둔다.
- 로그인은 브라우저에 30일 동안 남는다. 비밀번호를 바꾸고 웹을 다시 켜면 그 비밀번호로 한 로그인은 모두 풀린다.
- 10분 안에 20번 틀리면 잠시 로그인을 받지 않는다. 이미 로그인한 사람은 그대로 쓴다.
- 로그인을 쓸 때는 Flask에 딸린 개발용 서버 대신 cheroot로 돈다 (`pip install -r requirements.txt`).

진행 상태는 모두 차시 폴더의 파일에서 읽는다.

| 파일 | 내용 |
| --- | --- |
| work\run_all\status.json, NN_이름.log | run_all.py가 적는 단계별 상태와 출력 |
| work\web\job.json | 웹이 띄운 실행의 상태, 시작·끝 시각, 종료 코드 |
| work\web\link.json | 유튜브 링크로 받은 차시: 링크, 제목, 받은 결과 |
| work\web\run.log | 그 실행에서 run_all.py가 화면에 찍은 내용 전체 |

시험 모드(`--demo`)는 화면과 서버만 돌려 보는 용도다. 단계 순서와 상태 파일은 run_all.py가 하는 그대로이고, 단계마다 `scripts`의 스크립트 대신 `web\demo\fake_step.py`가 몇 초 동안 진행 줄을 찍고 결과 파일의 자리만 채운다 (영상과 영문 강의자료는 올린 파일의 사본).
API 키, 요금, 모델 내려받기가 필요 없고 1분쯤에 끝난다. 차시는 `web\demo\lessons`에 따로 생긴다.
켜기 전에 환경변수 `L10N_DEMO_SEC`(단계 하나의 시간, 기본 2초)와 `L10N_DEMO_FAIL`(실패시킬 단계 이름)을 줄 수 있다.

아직 없는 것:

- 번역, 화면 번역 사양(`screen_spec.json`), 짝 목록을 검토하고 고치는 화면. 지금은 파일을 직접 고친 뒤 명령줄에서 `run_all.py --from 단계`를 실행한다.
- `--from`, `--only`, `--redo-api` 같은 다시 실행 옵션과 `--extra`.
- 수업 중에 미리 만들기(`live_lesson.py`). 명령줄에서만 된다.
- 같은 차시를 웹과 명령줄에서 동시에 돌리는 것을 막는 장치. 한쪽에서만 돌린다.

## 강의자료: 영어 번역

강의자료(PPTX)를 영어로 번역하고, 영어가 길어져 생긴 넘침과 겹침을 보정한다. 1~2차 미팅에서 쓴 Colab 노트북(`pptx_translate_and_fix.ipynb`)의 코드를 그대로 옮긴 것이다.

```
python ..\..\scripts\translate_slides.py
python ..\..\scripts\translate_slides.py --show-input
python ..\..\scripts\translate_slides.py --pairs
```

| 옵션 | 뜻 |
| --- | --- |
| --src, --out | 한국어 강의자료 (기본 slides_ko.pptx), 영문 강의자료 (기본 slides_en.pptx) |
| --model, --effort | 모델 (기본 claude-opus-5-5), 생각하는 양 (기본 medium) |
| --glossary 파일 | 용어집 JSON. 주면 그 용어를 번역에 강제한다 |
| --no-fix | 레이아웃 보정을 하지 않는다 |
| --show-input | API를 부르지 않고, 번역기에 보낼 문단만 출력 (수식·변수는 `{{M1}}`로 표시된다) |
| --pairs | 번역하지 않고, 원본과 번역본의 문단을 짝지어 출력 (확인용) |

결과: `slides_en.pptx`(번역 + 레이아웃 보정), `work\pptx\`에 보정 전 번역본, 문단별 원문과 번역(`translate.csv`), 보정 기록(`fix.csv`), 측정값(`result.json`).
이미 있던 `slides_en.pptx`는 `work\pptx\`에 `slides_en_before_날짜.pptx`로 남겨 둔다.

- 수식, 그림, 코드는 바꾸지 않는다. 레이아웃은 추정으로 고치므로 PowerPoint로 확인한다.
- 영문 강의자료를 PowerPoint에서 직접 고쳐도 된다. 문단을 합치거나 나누지만 않으면 화면 번역이 고친 문장을 가져다 쓴다.
- 노트북은 Claude, OpenAI, Gemini를 함께 돌릴 수 있었지만, 이 스크립트는 `.env`의 Claude 키만 쓴다.

## 강의자료: 슬라이드 그림 내보내기

`build_timeline.py`가 영상 화면이 몇 페이지인지 알아볼 때 쓰는 `ko\` 폴더를 만든다.

```
python ..\..\scripts\export_slides.py
python ..\..\scripts\export_slides.py --src slides_en.pptx --out en
python ..\..\scripts\export_slides.py --with libreoffice
```

윈도우에서는 PowerPoint를 먼저 쓰고, 안 되면 LibreOffice(`soffice`)로 PDF를 만든 뒤 그림으로 바꾼다 (`pip install pymupdf` 또는 pdftoppm 필요).
폴더에 그림이 이미 있으면 섞이지 않게 멈춘다.

- LibreOffice로 내보낸 그림은 글꼴과 수식이 조금 다르게 그려진다. 1주 1차시에서는 23구간 모두 같은 페이지로 판별됐지만, 비슷한 페이지끼리의 점수 차이는 줄었다 (3·4페이지: 0.09 → 0.02).
- PowerPoint로 내보내는 부분은 리눅스에서 만들어 실행해 보지 못했다. 안 되면 PowerPoint에서 직접 내보낸다 (파일 > 내보내기 > 파일 형식 변경 > PNG, 모든 슬라이드).

## 강의자료: 화면 번역 사양 만들기

영문 강의자료의 문장을 영상 화면의 줄 자리에 맞춰 `screen_spec.json`을 만든다.
2번의 화면 번역(Claude에 화면과 줄 위치를 보내는 방식)에 "영문 강의자료의 문장을 그대로 쓴다"는 조건을 더한 것이다. 페이지 번호와 슬라이드 번호가 같다고 본다.

```
python ..\..\scripts\screen\make_spec.py
python ..\..\scripts\screen\make_spec.py page_07 page_08
python ..\..\scripts\screen\make_spec.py --redo
python ..\..\scripts\screen\make_spec.py --show-prompt
```

| 옵션 | 뜻 |
| --- | --- |
| (페이지 이름) | 그 페이지만 다시 만든다. 빼면 `screen_spec.json`에 아직 없는 페이지 전부 |
| --redo | 이미 있는 페이지도 다시 만든다 (영문 강의자료를 고친 뒤) |
| --ko, --en | 한국어·영문 강의자료 (기본 slides_ko.pptx, slides_en.pptx) |
| --model, --effort | 모델 (기본 claude-opus-5-5), 생각하는 양 |
| --at-once | 동시에 요청할 페이지 수 (기본 8) |
| --show-prompt | API를 부르지 않고 보낼 그림과 요청문만 `work\spec`에 저장 |
| --from-response 폴더 | API를 부르지 않고, 저장된 응답(page_XX.json)으로 다시 만든다 |

결과: `screen_spec.json`. 이미 있던 파일은 `work\spec\screen_spec_before_날짜.json`으로 남겨 둔다.
`work\spec\`에는 페이지별 응답(`page_XX.json`), 써넣어 본 화면(`page_XX_en.png`), 확인할 것 목록(`report.txt`)이 생긴다.

| report.txt 표시 | 뜻 |
| --- | --- |
| [다름] | 화면의 글이 강의자료와 다른 문단. 화면에 보이는 대로 번역한다 (1주 1차시는 표지의 차시와 2페이지 교재 표기가 다르다) |
| [화면만] | 강의자료에 없는 화면 문단. 모델이 직접 번역한다 |
| [자료만] | 화면에서 찾지 못한 강의자료 문단 |
| [넘침] | 영어가 길어 원래 줄 수에 들어가지 않은 문단 |
| [빠짐] | 응답이 화면과 맞지 않아 넣지 못한 문단. 그 줄은 한국어로 남는다 |

- 들여쓰기가 같은 문단은 영어를 같은 크기로 쓴다. 강의자료 문장이 길면 그 수준의 글자가 함께 작아진다. 작아진 곳은 `screen_spec.json`의 문장을 줄여 고친다.
- `--screen-only`는 강의자료 없이 화면의 글만 읽어 번역한다. 문단마다 읽은 한국어(`"ko"`)도 함께 적어, 한국어 강의자료를 만드는 데 쓴다.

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
python ..\..\scripts\screen\detect_lines.py pages work\lines --ask
python ..\..\scripts\screen\render_en.py pages work\lines screen_spec.json prepared_en
python ..\..\scripts\realtime_sim.py --translator prepared
```

| 단계 | 결과 |
| --- | --- |
| extract_pages.py | pages/ (페이지마다 필기를 지운 화면) |
| detect_lines.py | work/lines/ (글자 줄 위치), work/lines_asked/ (`--ask`로 받은 답) |
| render_en.py | prepared_en/ (영문 화면), pages_ko/ (페이지를 알아보는 기준 화면) |
| realtime_sim.py --translator prepared | runs/rt_prepared/ |

- `detect_lines.py --ask`는 페이지마다 받은 답을 `work/lines_asked`에 남긴다. 같은 화면이면 다시 돌려도 묻지 않는다. 새로 물으려면 `--redo`.
  요청이 실패한 페이지는 저장하지 않고 오류로 끝난다. `--redo` 없이 다시 실행하면 그 페이지만 묻는다.
- 번역할 글이 없는 페이지는 `prepared_en`에 화면이 없고, 영상에서 원래 화면을 그대로 보인다 (`work/spec/skipped.json`에 적힌다).
  `prepared_en/none.json`은 영상 전체에 번역할 글이 하나도 없을 때, 이 단계가 끝났다는 표시로만 생긴다.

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
| --device | auto(기본): NVIDIA 그래픽카드를 쓸 수 있으면 쓰고, 없거나 메모리가 모자라면 CPU로 한다. cpu나 cuda로 정할 수도 있다 |

결과는 `subs` 폴더에 생긴다.

- `ko.json`: 구간별 문장과 단어별 시각, 인식 확신도. 시각은 모두 원본 영상 기준(초)
- `ko.srt`: 한국어 자막. 영상 재생기에 끌어다 놓으면 말과 자막이 맞는지 볼 수 있다

47분 영상을 전사하는 데 그래픽카드(RTX 4060 Ti)로 1분 12초, CPU 8코어로 8분 23초, CPU 2코어로 22분이 걸렸다. 그래픽카드를 쓰는 데 필요한 것은 위의 "준비"에 있다.
그래픽카드와 CPU의 전사는 조금 다르다 (글자의 95%가 같다). 잘못 받아쓴 단어가 남으므로 번역 전에 확인이 필요하다.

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
| --at-once | 20문장씩 묶은 요청을 동시에 몇 개 보낼지 (기본 12) |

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
| --size | 글자 크기 (세로 720 화면 기준) |
| --place, --margin | 자막 위치와 화면 끝에서 띄우는 거리. 빼면 차시의 `captions.json`을 따른다 (위의 "자막 위치"). 그 파일과 다른 위치를 주면 거리는 22부터다 |

## 더빙: 영어 음성 입히기

번역한 문장을 음성으로 합성해, 원래 그 말을 한 시각에 놓는다.
음성 합성은 컴퓨터에서 직접 돌리는 모델(Kokoro)을 쓴다. API 키는 읽을 문장을 만드는 첫 단계에만 필요하다.

```
python ..\..\scripts\speech_text.py
python ..\..\scripts\dub.py --end 200 --out out\check_en_dub.mp4
python ..\..\scripts\dub.py --video out\out_en_subs.mp4 --out out\out_en_dub.mp4
python ..\..\scripts\dub.py --sound-only --bg 0.15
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
| --sound-only | 영상에 입히지 않고 소리 파일만 만든다: `dub\en.m4a`, --bg를 주면 `dub\en_bg.m4a`도. 전체 실행은 이렇게 만들고 `merge_all.py`로 합친다 |
| --workers | 동시에 합성할 문장 수 (기본: 이 컴퓨터가 동시에 돌릴 수 있는 만큼) |

처음 실행할 때 음성 합성 모델(약 350MB)을 사용자 폴더의 `.cache\kokoro-onnx`에 내려받는다.
합성한 문장은 `work\dub`에 남아, 다시 실행하면 이미 만든 문장은 다시 합성하지 않는다.
47분 영상(영어 음성 32분)을 합성하는 데 8코어에서 다른 단계와 함께 돌면서 6분 13초, CPU 2코어로 29분이 걸렸다. 여러 문장을 동시에 합성해도 놓이는 시각과 속도는 하나씩 만들 때와 같다.

## 필기: 이벤트 표 만들기

영상을 앞에서부터 한 프레임씩 보면서 `view.json`의 펜 색으로 쓴 필기를 획 단위로 떼어, 획마다 한 줄씩 기록한다.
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
| --no-speech | 전사와 번역을 기다리지 않고 추적만 한다. `events.csv`는 만들지 않는다 |
| --table-only | 추적은 하지 않고, `events.json`에 그때의 발화를 붙여 `events.csv`만 다시 만든다 |
| --workers | 동시에 처리할 개수 (기본: 이 컴퓨터의 코어 수). 페이지마다 따로 추적하므로 결과는 차례로 한 것과 같다 |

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
- 표지처럼 배경이 펜과 같은 색인 페이지는 색으로 필기를 가려낼 수 없어 건너뛴다.
- 필기가 검은 글자를 지나는 곳은 펜 색으로 보이지 않아 획이 끊겨 보인다. 0.3초 안에 24픽셀 안쪽에서 이어진 조각은 한 획으로 묶는다.

47분 영상을 처리하는 데 8코어로 1분 43초, CPU 2코어로 4분이 걸렸다.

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
| --at-once | 동시에 요청할 페이지 수 (기본 8) |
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
- 괄호 속 원어: "응용 계층(application layer)"처럼 한국어 뒤에 적힌 영어가 영문 화면에서 한 번만 쓰이면, 괄호 속 영어도 같은 영어 구에 자동으로 짝짓는다. 같은 말이 여러 번 나오면 바로 앞 구에서 가까운 것으로 한다. 두 곳에 걸쳐 그은 밑줄은 한 번만 그린다.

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
| --workers | 영상을 1분씩 나눠 동시에 그릴 개수 (기본: 이 컴퓨터의 코어 수). 비교 영상과 --pairs-live는 나누지 않는다 |
| --out | 결과 영상 (기본 out\out_en_ink.mp4, --compare이면 out\compare_ink.mp4) |

옮기는 방법:

- 획 아래의 한국어 구를 대응표에서 찾아, 획의 가운데 선(뼈대)을 한국어 구의 가로 범위에서 영어 구의 가로 범위로 옮기고 원래 펜 굵기로 다시 그린다. 영어 구가 더 길거나 짧아도 선 굵기는 같다.
- 밑줄과 글씨는 구마다 따로 옮긴다. 영어에서 떨어져 있는 구는 밑줄이 두 군데로 나뉜다.
- 동그라미는 끊지 않고, 감싼 구들에 해당하는 영어 구들을 한꺼번에 감싼다. 여러 줄을 감싼 동그라미도 한 덩어리로 옮긴다.
- 필기가 검은 글자를 지나며 끊긴 틈은 7픽셀까지 이어서 그린다.
- 동그라미 하나가 가리키는 말을 알 수 없으면 제자리에 둔다. 두 줄 넘게 감싸면서 구에는 겨우 닿은 것, 어느 구도 반을 덮지 못하고 밖으로 크게 나간 것, 감쌀 영어 구들이 서로 멀리 떨어진 것이다.
- 글자 위를 지나간 그림의 한 획은 그림과 함께 제자리에 둔다. 옮긴 필기에 닿은 긴 화살표는 닿은 끝만 따라가고 다른 끝은 제자리에 남는다.
- `fixes.json`에 적힌 획은 위의 규칙보다 먼저 그대로 따른다.
- 동그라미나 글씨의 60% 넘게가 짝의 한국어 글자에서 20픽셀보다 멀면, 글자에 한 표시가 아니라 그 위를 지나간 그림·글씨로 보고 제자리에 둔다. 글자 줄 아래위에 따로 쓴 글씨(0.4 넘게가 줄 밖에 있는 것)와, 감싼 줄 높이의 5배보다 큰 동그라미도 제자리에 둔다. 이미 있던 필기와 여러 번 겹쳐 잘게 끊긴 획도, 떼어 옮기면 점선처럼 보이므로 제자리에 둔다.

실시간 조건: 획이 어디로 갈지는 그 획이 끝나고 0.8초가 지나야 정해진다(`events.json`의 `decided`). 그 전에는 제자리에 그리고, 정해지면 옮긴다.
`--delay`만큼 화면을 늦춰 내보내면 그 사이에 정해진 획은 처음부터 영어 자리에 그려진다. `out\move_ink_report.csv`에 획마다 제자리에 보인 시간이 남는다.
47분 영상을 8코어에서 그리는 데 1분 45초가 걸렸다. 나눠서 그려도 한 번에 그린 것과 같은 화면이 나온다.
1분짜리 조각은 `work\parts_out_en_ink`에 남겨 두고, 다시 실행하면 달라진 조각만 그린다.
전체 영상을 만들면 확인할 곳의 목록(`out\ink_check.json`)도 함께 적는다 (위의 "확인할 곳과 고친 것").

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
전사, 번역, 음성 합성은 다시 하지 않는다. 자막은 `subs\en.srt`를 입히고, 소리는 `dub.py --sound-only`가 만든 파일을 그대로 넣는다.

```
python ..\..\scripts\merge_all.py
python ..\..\scripts\merge_all.py --start 980 --end 1086 --out-dir out\check
python ..\..\scripts\merge_all.py --video out\out_en_ink_live.mp4
python ..\..\scripts\merge_all.py --with-subs out\out_en_ink_subs.mp4
```

| 옵션 | 뜻 |
| --- | --- |
| --video | 필기를 옮긴 영문 화면 영상 (기본 out\out_en_ink.mp4). 결과 이름은 이 이름 뒤에 붙는다 |
| --subs | 영어 자막 (기본 subs\en.srt) |
| --with-subs | 자막을 이미 입힌 영상. 주면 자막은 입히지 않고 소리만 바꾼다 (전체 실행이 쓰는 방법) |
| --dub, --dub-bg | 소리를 가져올 파일 (기본 dub\en.m4a, dub\en_bg.m4a. 예전 방식으로 만든 out\out_en_dub.mp4, out\out_en_dub_bg.mp4가 더 나중 것이면 그쪽). --dub-bg 파일이 없으면 그 결과는 건너뛴다 |
| --name | 결과 이름의 앞부분 (기본: --video의 이름) |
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

`lessons/` 아래에 폴더를 만들고 `lecture01.mp4`와 `slides_ko.pptx`를 넣은 뒤 `run_all.py`를 실행한다. 웹의 "새 차시"로 올려도 같은 폴더가 생긴다.
수업을 하면서 만들려면 `slides_ko.pptx`만 넣은 폴더에서 수업 전에 `live_lesson.py`를 켠다.
강의자료가 없으면 `lecture01.mp4`만 넣는다. 1번을 하려면 `ko/`와 `en/`(슬라이드 그림)을 직접 준비한다.
폴더와 파일 경로에는 한글을 쓰지 않는다. (ffmpeg와 OpenCV가 한글 경로에서 오류를 낸다. 슬라이드 이미지 파일 이름은 한글이어도 된다.)

화면 구성과 펜 색은 view 단계가 영상에서 찾는다. 처음 보는 구성의 영상이면 웹의 "화면 영역과 펜 색"이나 `work\view\check.jpg`에서 맞는지 본다.
