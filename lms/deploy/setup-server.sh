#!/usr/bin/env bash
# LMS 서버 설치·업데이트 (Ubuntu 22.04, root 로 실행). 처음 설치와 새 버전 올리기에 같은 명령을 쓴다.
#
#   unzip -q lms-deploy.zip -d /tmp/lms-new && sudo bash /tmp/lms-new/deploy/setup-server.sh
#
# 하는 일
#   1) 필요한 프로그램 설치(python, nginx, PostgreSQL, FFmpeg, 나눔 글꼴, certbot)
#   2) 코드를 /srv/lms 로 복사 — .env·영상·백업·가상환경은 건드리지 않는다
#   3) 처음이면 DB 와 backend/.env 를 만든다(비밀값은 무작위로 만들어 .env 에만 적는다)
#   4) 파이썬 패키지 설치 → DB 마이그레이션(데이터 보존)
#   5) 파일 권한 맞추기 → API·워커 서비스 등록/재시작 → nginx(처음 한 번만) → 상태 확인
#
# 환경변수로 바꿀 수 있는 것: DOMAIN(기본 udlms.ggm.kr), FORCE_NGINX=1(nginx 설정을 다시 덮어쓰기)
set -euo pipefail

DOMAIN="${DOMAIN:-udlms.ggm.kr}"
APP=/srv/lms
SRC="$(cd "$(dirname "$0")/.." && pwd)"

if [ "$(id -u)" != 0 ]; then echo "root 로 실행하세요: sudo bash $0"; exit 1; fi
if [ ! -f "$SRC/backend/requirements.txt" ] || [ ! -f "$SRC/frontend/dist/index.html" ]; then
  echo "압축을 푼 lms 폴더에서 실행하세요(frontend/dist 가 들어 있는 배포 zip 이어야 합니다)."; exit 1
fi
export DEBIAN_FRONTEND=noninteractive
umask 022

echo "== 1/7 프로그램 설치"
LOG=/var/log/lms-setup-apt.log
PKGS="python3 python3-venv nginx postgresql postgresql-client ffmpeg fonts-nanum rsync unzip curl certbot python3-certbot-nginx"
apt-get update -qq
if ! apt-get install -y -qq $PKGS >"$LOG" 2>&1; then
  # 네이버 클라우드 서버는 IPv6 가 꺼져 있어 nginx 기본 설정의 'listen [::]:80' 때문에 설치가 멈춘다.
  if [ ! -e /proc/net/if_inet6 ] && [ -f /etc/nginx/sites-available/default ]; then
    echo "   IPv6 가 꺼진 서버라 nginx 기본 설정의 IPv6 줄을 끄고 다시 설치합니다."
    sed -i 's/^\(\s*listen \[::\]\)/# \1/' /etc/nginx/sites-available/default
    dpkg --configure -a >>"$LOG" 2>&1 || true
  fi
  apt-get install -y -qq $PKGS >>"$LOG" 2>&1 || { echo "프로그램 설치 실패 — $LOG 끝부분:"; tail -30 "$LOG"; exit 1; }
fi
id lms >/dev/null 2>&1 || useradd --system --create-home --home-dir /home/lms --shell /usr/sbin/nologin lms

echo "== 2/7 코드 복사 → $APP"
mkdir -p "$APP" "$APP/storage" "$APP/backups"
if [ "$SRC" != "$APP" ]; then
  # --checksum: 시각·크기가 같아도 내용이 다르면 바꾼다(index.html 이 안 바뀌어 흰 화면이 되는 사고 방지)
  rsync -a --checksum --delete \
    --exclude '/backend/.env' --exclude '/backend/.venv/' --exclude '/backend/.dev-secret' \
    --exclude '/storage/' --exclude '/backups/' --exclude '__pycache__/' \
    "$SRC"/ "$APP"/
fi
# 윈도에서 만든 파일의 CRLF 가 섞이면 셸 스크립트·설정이 깨진다
find "$APP/deploy" -type f \( -name '*.sh' -o -name '*.service' -o -name '*.conf' \) -exec sed -i 's/\r$//' {} +

echo "== 3/7 데이터베이스·.env"
cd /  # postgres 계정은 /root 에 들어갈 수 없어 경고가 난다
ENV="$APP/backend/.env"
if [ ! -f "$ENV" ]; then
  PGPASS="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')"
  if sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='lms'" | grep -q 1; then
    sudo -u postgres psql -qc "ALTER ROLE lms WITH LOGIN PASSWORD '$PGPASS'"
  else
    sudo -u postgres psql -qc "CREATE ROLE lms WITH LOGIN PASSWORD '$PGPASS'"
  fi
  sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='lms'" | grep -q 1 || sudo -u postgres createdb -O lms lms
  PGPASS="$PGPASS" DOMAIN="$DOMAIN" APP="$APP" python3 - "$APP/backend/.env.example" "$ENV" <<'PY'
import os, re, secrets, sys
src, dst = sys.argv[1], sys.argv[2]
d, app = os.environ["DOMAIN"], os.environ["APP"]
values = {
    "APP_ENV": "production", "SECRET_KEY": secrets.token_urlsafe(48),
    "DATABASE_URL": f"postgresql://lms:{os.environ['PGPASS']}@127.0.0.1:5432/lms",
    "BASE_DOMAIN": d, "DEFAULT_TENANT": "", "PUBLIC_BASE_URL": f"https://{d}", "CORS_ORIGINS": f"https://{d}",
    "STORAGE_DIR": f"{app}/storage", "BACKUP_DIR": f"{app}/backups", "PAYMENT_MOCK_ENABLED": "0",
    "PDF_FONT_PATH": "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
}
out = []
for line in open(src, encoding="utf-8"):
    m = re.match(r"^([A-Z0-9_]+)=", line)
    if m and m.group(1) in values:
        line = f"{m.group(1)}={values[m.group(1)]}\n"
    out.append(line)
open(dst, "w", encoding="utf-8").write("".join(out))
PY
  echo "   backend/.env 를 만들었습니다(DB 비밀번호·SECRET_KEY 는 이 파일에만 있습니다)."
else
  echo "   기존 backend/.env 를 그대로 씁니다."
fi
chown lms:lms "$ENV"; chmod 600 "$ENV"

echo "== 4/7 파이썬 패키지"
chown -R lms:lms "$APP"
[ -x "$APP/backend/.venv/bin/python" ] || sudo -u lms python3 -m venv "$APP/backend/.venv"
sudo -u lms "$APP/backend/.venv/bin/pip" install -q --upgrade pip
sudo -u lms "$APP/backend/.venv/bin/pip" install -q -r "$APP/backend/requirements.txt"

echo "== 5/7 DB 마이그레이션(기존 데이터 보존)"
( cd "$APP/backend" && sudo -u lms .venv/bin/python -m app.manage migrate )

# 검색 엔진 등록 정보(제목·설명·주소·소유 확인 태그·robots·sitemap) — .env 값으로 채운다
python3 "$APP/deploy/site_meta.py" "$APP" || echo "   (검색 정보 채우기를 건너뜀)"

echo "== 6/7 권한·서비스"
# 코드: 디렉터리 755·파일 644(nginx 가 화면 파일을 읽어야 한다). 비밀·데이터: lms 만.
find "$APP" -path "$APP/backend/.venv" -prune -o -path "$APP/storage" -prune -o -path "$APP/backups" -prune \
  -o -type d -exec chmod 755 {} + -o -type f -exec chmod 644 {} +
chmod 755 "$APP"; chmod 750 "$APP/storage" "$APP/backups"; chmod 600 "$ENV"
chown -R lms:lms "$APP"
W=$(( $(nproc) + 1 )); [ "$W" -gt 8 ] && W=8
sed "s/ -w [0-9]* / -w $W /" "$APP/deploy/lms-api.service" > /etc/systemd/system/lms-api.service
cp "$APP/deploy/lms-worker.service" /etc/systemd/system/lms-worker.service
systemctl daemon-reload
systemctl enable -q lms-api lms-worker
systemctl restart lms-api lms-worker

echo "== 7/7 nginx"
if [ ! -f /etc/nginx/sites-available/lms ] || [ "${FORCE_NGINX:-0}" = 1 ]; then
  sed "s/udlms\.ggm\.kr/$DOMAIN/g" "$APP/deploy/nginx-lms.conf" > /etc/nginx/sites-available/lms
  ln -sf /etc/nginx/sites-available/lms /etc/nginx/sites-enabled/lms
  # 새 서버의 기본 환영 페이지만 끈다(다른 사이트 설정은 건드리지 않는다)
  [ -L /etc/nginx/sites-enabled/default ] && rm -f /etc/nginx/sites-enabled/default
  echo "   nginx 설정을 설치했습니다. HTTPS 는 안내서 7단계(certbot)로 켭니다."
else
  echo "   nginx 설정이 이미 있어 그대로 둡니다(다시 쓰려면 FORCE_NGINX=1)."
fi
# index.html 은 배포 때마다 바뀌므로 브라우저가 저장해 두지 않게(certbot 이 고친 설정에도 한 줄만 끼워 넣는다)
if ! grep -q 'location = /index.html' /etc/nginx/sites-available/lms; then
  sed -i 's|^\(\s*\)location = /sw.js.*$|&\n\1location = /index.html { add_header Cache-Control "no-cache"; }|' /etc/nginx/sites-available/lms
fi
nginx -t -q && systemctl reload nginx

for i in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:8300/api/health >/dev/null 2>&1; then break; fi; sleep 1
done
echo
echo "API 상태: $(curl -sS http://127.0.0.1:8300/api/health || echo '응답 없음 — journalctl -u lms-api -n 50 으로 확인')"
echo "권한 확인: $(stat -c '%A %U' "$APP") (drwxr-xr-x lms 이어야 nginx 가 화면 파일을 읽습니다)"
echo "완료. 처음 설치라면 안내서 6단계(플랫폼 관리자 만들기)로 넘어가세요."
