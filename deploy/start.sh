#!/usr/bin/env bash
# 우분투 서버에서 웹을 켠다. 새로 빌린 서버면 필요한 것부터 설치한다. 터미널을 닫아도 꺼지지 않는다.
# 프로젝트 폴더를 저장소에 두면, 서버를 반납하고 새로 빌려도 이 명령 하나로 다시 켜진다. 자세한 순서는 deploy/README.md
#
#   bash deploy/start.sh view     보여 주기만 하는 서버. 그래픽카드와 API 키가 필요 없고, 아무도 올리거나 실행할 수 없다
#   bash deploy/start.sh full     강의를 올려 처리까지 하는 서버
#   bash deploy/start.sh          지난번에 고른 것으로 켠다. 이미 켜져 있으면 껐다 켠다 (돌고 있는 강의 처리는 계속된다)
#   bash deploy/start.sh stop     끈다
# 포트는 8000번이다. 바꾸려면 앞에 PORT=8080 을 붙인다.
set -euo pipefail
cd "$(dirname "$0")/.."

listening() { (exec 3<> "/dev/tcp/127.0.0.1/$1") 2> /dev/null; }
is_web() { [ -n "$1" ] && { tr '\0' ' ' < "/proc/$1/cmdline"; } 2> /dev/null | grep -q "web/app.py"; }

old="$(cat web.pid 2> /dev/null || true)"
if is_web "$old"; then
  kill "$old"
  while is_web "$old"; do sleep 0.2; done
fi
rm -f web.pid
if [ "${1:-}" = stop ]; then echo "껐습니다."; exit 0; fi

mode="${1:-$(cat .server_mode 2> /dev/null || true)}"
if [ "$mode" != view ] && [ "$mode" != full ]; then
  echo "처음 켤 때는 하나를 고릅니다."
  echo "  bash deploy/start.sh view   (보여 주기만)"
  echo "  bash deploy/start.sh full   (강의 처리까지)"
  exit 2
fi
venv="$HOME/.l10n_venv"      # 파이썬 모듈은 저장소가 아니라 이 서버의 디스크에 둔다. 새로 빌린 서버에는 없어서 다시 설치한다
ready="$venv/ready_$mode"
if [ ! -f "$ready" ]; then
  bash deploy/setup.sh "$mode"
  touch "$ready"
fi
echo "$mode" > .server_mode

port="${PORT:-8000}"
if listening "$port"; then echo "$port번 포트를 다른 프로그램이 쓰고 있습니다. 앞에 PORT=다른번호 를 붙여 다시 켭니다."; exit 1; fi
export TZ="${TZ:-Asia/Seoul}"   # 화면에 나오는 시각

# 내려받은 모델(전사 1.6GB, 음성 합성 350MB)도 프로젝트 폴더에 두어, 서버를 새로 빌릴 때마다 다시 받지 않게 한다
if [ "$mode" = full ]; then
  export HF_HOME="$PWD/.models/huggingface"
  mkdir -p .models/kokoro-onnx "$HOME/.cache"
  [ -e "$HOME/.cache/kokoro-onnx" ] || ln -sfn "$PWD/.models/kokoro-onnx" "$HOME/.cache/kokoro-onnx"
fi

# 그래픽카드와 그 라이브러리가 모두 되면 전사(Whisper)를 그래픽카드로 돌린다. 하나라도 안 되면 CPU로 돌린다
if [ "$mode" = full ] && nvidia-smi > /dev/null 2>&1; then
  libs="$("$venv/bin/python" -c 'import nvidia.cublas.lib as a, nvidia.cudnn.lib as b; print(list(a.__path__)[0] + ":" + list(b.__path__)[0])' 2> /dev/null || true)"
  if [ -n "$libs" ] && LD_LIBRARY_PATH="$libs" "$venv/bin/python" -c '
import ctypes, ctranslate2
ctypes.CDLL("libcublas.so.12"); ctypes.CDLL("libcudnn.so.9")
assert ctranslate2.get_cuda_device_count() > 0' 2> /dev/null; then
    export LD_LIBRARY_PATH="$libs${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" L10N_WHISPER_DEVICE=cuda
    echo "전사: 그래픽카드"
  else
    echo "전사: CPU (그래픽카드가 있지만 라이브러리를 쓰지 못함)"
  fi
fi

view_only=()
[ "$mode" = full ] || view_only=(--view-only)
setsid nohup "$venv/bin/python" web/app.py --host 0.0.0.0 --port "$port" "${view_only[@]}" > web.log 2>&1 < /dev/null &
pid=$!
echo "$pid" > web.pid
for _ in $(seq 60); do
  if ! kill -0 "$pid" 2> /dev/null; then echo "켜지 못했습니다:"; cat web.log; exit 1; fi
  if listening "$port"; then
    cat web.log
    echo "켰습니다. 기록은 web.log에 남습니다."
    exit 0
  fi
  sleep 0.5
done
echo "30초가 지나도 응답이 없습니다. web.log를 확인합니다."
exit 1
