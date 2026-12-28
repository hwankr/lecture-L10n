#!/usr/bin/env bash
# 우분투 서버에 필요한 것을 설치한다. start.sh가 새로 빌린 서버에서 부른다. 이미 된 것은 그대로 둔다.
#
#   bash deploy/setup.sh view    결과를 보여 주기만 하는 서버
#   bash deploy/setup.sh full    강의를 올려 처리까지 하는 서버
set -euo pipefail
cd "$(dirname "$0")/.."

mode="${1:-}"
if [ "$mode" != view ] && [ "$mode" != full ]; then
  echo "사용법: bash deploy/setup.sh view 또는 full"
  exit 2
fi

echo "== 프로그램 설치"
packages=(python3 python3-venv tzdata)
if [ "$mode" = full ]; then
  # 글꼴: 화면의 영어와 한글(Noto Sans CJK), 자막의 Arial 대신 쓰는 것(Liberation). libgl1, libglib2.0-0은 opencv가 쓴다
  packages+=(ffmpeg tesseract-ocr tesseract-ocr-kor libreoffice-impress poppler-utils
             fonts-noto-cjk fonts-liberation libgl1 libglib2.0-0)
fi
as_root=""
[ "$(id -u)" = 0 ] || as_root=sudo
$as_root apt-get update -qq
$as_root env DEBIAN_FRONTEND=noninteractive apt-get install -yqq --no-install-recommends "${packages[@]}" > /dev/null

python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' \
  || { echo "파이썬 3.10 이상이 필요합니다 (지금 $(python3 --version)). 우분투 22.04 이상을 고릅니다."; exit 1; }

echo "== 파이썬 모듈 설치"
venv="$HOME/.l10n_venv"   # 저장소가 아니라 이 서버의 디스크에 둔다 (start.sh와 같은 곳)
"$venv/bin/python" -c 'import pip' 2> /dev/null || python3 -m venv --clear "$venv"
if [ "$mode" = full ]; then
  "$venv/bin/python" -m pip install -q -r requirements.txt
  if nvidia-smi > /dev/null 2>&1; then   # 전사(Whisper)를 그래픽카드로 돌리는 데 쓰는 라이브러리
    "$venv/bin/python" -m pip install -q nvidia-cublas-cu12 'nvidia-cudnn-cu12==9.*'
  fi
else
  "$venv/bin/python" -m pip install -q -r requirements-view.txt
fi

if [ "$mode" = full ] && ! "$venv/bin/python" -c 'import sys; sys.path.insert(0, "scripts"); from apikey import api_key; sys.exit(not api_key())'; then
  if [ -t 0 ]; then
    read -rsp "Claude API 키를 붙여 넣고 Enter (화면에는 보이지 않습니다. 나중에 하려면 그냥 Enter): " key
    echo
    if [ -n "$key" ]; then
      touch .env && chmod 600 .env
      printf 'LECTURE_L10N_API_KEY=%s\n' "$key" >> .env
    fi
  else
    echo "API 키가 없습니다. .env 파일에 LECTURE_L10N_API_KEY=키 를 적어야 실행할 수 있습니다."
  fi
fi

echo "== 비밀번호"
if [ "$mode" = full ]; then "$venv/bin/python" web/auth.py; else "$venv/bin/python" web/auth.py --view-only; fi

