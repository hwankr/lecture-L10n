# 다른 컴퓨터에서 보기

교수님 컴퓨터에서 웹 화면을 열게 하는 순서다. 방법은 두 가지다.

| | 내 컴퓨터를 잠깐 열기 | 서버 빌리기 (런유어AI) |
| --- | --- | --- |
| 비용 | 없음 | 켜 둔 시간만큼, 저장소는 만들어 둔 동안 계속 |
| 볼 수 있는 때 | 내 컴퓨터가 켜져 있고 터널을 연 동안 | 서버를 빌려 둔 동안 |
| 준비 | 프로그램 하나 설치 | 저장소 만들기, 결과 옮기기 |
| 주소 | 열 때마다 바뀜 | 빌릴 때마다 바뀔 수 있음 |

두 방법 모두 교수님께는 **주소와 보기 비밀번호**만 드리면 된다. 보기 비밀번호로는 올리기와 실행을 할 수 없어 API 요금이 나갈 일이 없다.
주소가 `http://`로 시작하면 비밀번호가 암호화되지 않고 오간다. 다른 곳에서 쓰는 비밀번호를 넣지 말고, 만들어 준 것을 그대로 쓴다.

## 내 컴퓨터를 잠깐 열기

Cloudflare의 임시 터널([Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/))을 쓴다. 가입이 필요 없지만 시험용이라 끊기지 않는다는 보장은 없다.

처음 한 번 (프로젝트 폴더에서):

```
winget install Cloudflare.cloudflared
pip install cheroot
python web\auth.py
```

보여 줄 때마다 창 두 개를 연다. 두 번째 창에 나오는 `trycloudflare.com` 주소를 드린다. 다 보시면 두 창에서 Ctrl+C.

```
python web\app.py --login --view-only
```

```
cloudflared tunnel --url http://localhost:8000
```

## 서버 빌리기 (런유어AI On-Demand)

프로젝트 폴더를 **저장소**에 두고 서버는 쓸 때만 빌린다. 서버를 반납해도 코드, 비밀번호, 차시가 저장소에 남아서, 다음에는 명령 하나로 다시 켜진다.

| 켜는 방식 | 하는 일 | 필요한 서버 |
| --- | --- | --- |
| `view` | 내 컴퓨터에서 처리한 결과를 보여 주기만 한다 | 그래픽카드 필요 없음 |
| `full` | 서버에서 강의 처리까지 한다. API 키를 넣어야 한다 | 그래픽카드가 있으면 전사에 쓴다 |

### 처음 한 번

1. 저장소를 만든다. 만드는 순간부터 요금이 나가고, 지울 때까지 계속 나간다.
2. 서버를 빌린다. 우분투 22.04 이상인 템플릿을 고르고, 템플릿의 **포트에 8000을 추가**하고([방법](https://runyourai.gitbook.io/userguide/tutorial/undefined)), 저장소를 연동한다([방법](https://runyourai.gitbook.io/userguide/storage/mounting/on-demand)).
3. [SSH로 접속](https://runyourai.gitbook.io/userguide/tutorial/ssh)해서 저장소 폴더에 코드를 받고 켠다. 저장소 폴더는 따로 바꾸지 않았으면 `/home/ubuntu/runyourai/저장소이름`이다.

   ```
   cd /home/ubuntu/runyourai/저장소이름
   git clone -b claude/web-deploy https://github.com/hwankr/lecture-L10n.git
   cd lecture-L10n
   bash deploy/start.sh view
   ```

   강의 처리까지 할 서버면 `view` 대신 `full`. API 키를 묻는다. 끝나면 비밀번호가 화면에 나온다.
4. 대시보드의 SSH/WEB 버튼 → HTTP 탭에 있는 주소를 연다.

### 내 컴퓨터의 결과 옮기기

내 컴퓨터의 프로젝트 폴더에서 묶어 보낸다. 키 파일, 포트, 주소는 대시보드의 SSH 접속 정보에 나온 것을 넣는다.

```
python web\pack.py w01-1-web
scp -i 키파일.pem -P 포트 w01-1-web.zip ubuntu@주소:/home/ubuntu/runyourai/저장소이름/lecture-L10n/
```

서버의 `lecture-L10n` 폴더에서 푼다. 새로 고치면 완료된 차시로 보인다.

```
python3 -m zipfile -e w01-1-web.zip lessons && rm w01-1-web.zip
```

### 다음부터

켤 때: 같은 저장소를 연동하고 포트 8000을 추가해 서버를 빌린 뒤

```
cd /home/ubuntu/runyourai/저장소이름/lecture-L10n
bash deploy/start.sh
```

끝낼 때: 강의 처리가 돌고 있지 않은지 화면에서 확인하고 서버를 **반납**한다. 처리 중에 반납하면 돌던 단계는 다음에 처음부터 다시 한다.

### 안 될 때

- 켜지지 않거나 화면이 이상하면 `web.log`를 본다.
- 주소가 열리지 않으면 템플릿의 포트에 8000이 있는지 본다. 다른 포트를 등록했으면 `PORT=번호 bash deploy/start.sh`.
- 비밀번호를 다시 보려면 `cat .env`. 바꾸려면 `.env`를 고치고 `bash deploy/start.sh`.
