#!/usr/bin/env bash
# 강사잇다 설치·업데이트 (LMS 서버를 같이 쓴다: nginx·PostgreSQL 은 공유, DB·계정·포트·폴더는 따로).
#
#   운영:   unzip -q gangsa-deploy.zip -d /tmp/gangsa-new && DOMAIN=gangsaitda.ggm.kr bash /tmp/gangsa-new/deploy/setup-server.sh
#   개발:   INSTANCE=dev DOMAIN=gangsaitda-dev.ggm.kr bash /tmp/gangsa-new/deploy/setup-server.sh
#
#  운영(prod)  /srv/gangsa      127.0.0.1:8400  DB gangsa      서비스 gangsa-api      매일 작업 타이머(07:00)
#  개발(dev)   /srv/gangsa-dev  127.0.0.1:8401  DB gangsa_dev  서비스 gangsa-dev-api  예시 데이터·메일 안 보냄·사이트 앞에 비밀번호(basic auth)
#
# - DB 와 backend/.env 는 처음 한 번만 만든다(비밀값은 무작위, .env 에만)
# - nginx 사이트도 처음 한 번만 만든다(FORCE_NGINX=1 이면 다시 덮어씀). LMS 설정은 건드리지 않는다.
set -euo pipefail
INSTANCE="${INSTANCE:-prod}"
DOMAIN="${DOMAIN:-}"
if [ "$INSTANCE" = dev ]; then
  NAME=gangsa-dev; APP=/srv/gangsa-dev; PORT=8401; DB=gangsa_dev; APP_ENV=staging
else
  NAME=gangsa; APP=/srv/gangsa; PORT=8400; DB=gangsa; APP_ENV=production
fi
SRC="$(cd "$(dirname "$0")/.." && pwd)"
if [ "$(id -u)" != 0 ]; then echo "root 로 실행하세요"; exit 1; fi
if [ ! -f "$SRC/frontend/dist/index.html" ]; then echo "frontend/dist 가 든 배포 zip 에서 실행하세요"; exit 1; fi
umask 022

echo "== 1/6 계정·폴더 ($INSTANCE: $APP, 포트 $PORT)"
id gangsa >/dev/null 2>&1 || useradd --system --create-home --home-dir /home/gangsa --shell /usr/sbin/nologin gangsa
mkdir -p "$APP" "$APP/storage" "$APP/backups"

echo "== 2/6 코드 복사 → $APP"
if [ "$SRC" != "$APP" ]; then
  rsync -a --checksum --delete --exclude '/backend/.env' --exclude '/backend/.venv/' --exclude '/backend/.dev-secret' \
    --exclude '/storage/' --exclude '/backups/' --exclude '__pycache__/' "$SRC"/ "$APP"/
fi
find "$APP/deploy" -type f \( -name '*.sh' -o -name '*.service' -o -name '*.timer' -o -name '*.conf' \) -exec sed -i 's/\r$//' {} +

echo "== 3/6 데이터베이스·.env"
cd /
ENV="$APP/backend/.env"
if [ ! -f "$ENV" ]; then
  if [ -z "$DOMAIN" ]; then echo "처음 설치에는 DOMAIN=도메인 을 주세요"; exit 1; fi
  PGPASS="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')"
  if sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='$DB'" | grep -q 1; then
    sudo -u postgres psql -qc "ALTER ROLE $DB WITH LOGIN PASSWORD '$PGPASS'"
  else
    sudo -u postgres psql -qc "CREATE ROLE $DB WITH LOGIN PASSWORD '$PGPASS'"
  fi
  sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='$DB'" | grep -q 1 || sudo -u postgres createdb -O "$DB" "$DB"
  SK="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
  {
    echo "APP_ENV=$APP_ENV"
    echo "SECRET_KEY=$SK"
    echo "DATABASE_URL=postgresql://$DB:$PGPASS@127.0.0.1:5432/$DB"
    echo "PUBLIC_BASE_URL=https://$DOMAIN"
    echo "STORAGE_DIR=$APP/storage"
    echo "BACKUP_DIR=$APP/backups"
    echo "COOKIE_SECURE=1"
    echo "NEIS_API_KEY="
    echo "SMTP_HOST="
    echo "SMTP_PORT=587"
    echo "SMTP_USER="
    echo "SMTP_PASSWORD="
    echo "SMTP_STARTTLS=1"
    echo "MAIL_FROM="
    if [ "$INSTANCE" = dev ]; then echo "MAIL_DEV_ECHO=1"; fi
  } > "$ENV"
  if [ "$INSTANCE" = dev ]; then echo "   개발 서버는 메일을 보내지 않고, 확인 링크·인증코드를 화면에 보여 줘요."
  else echo "   .env 를 만들었어요. 메일(SMTP_*)과 NEIS_API_KEY 를 채워야 해요."; fi
fi
grep -q '^BACKUP_DIR=' "$ENV" || echo "BACKUP_DIR=$APP/backups" >> "$ENV"

echo "== 4/6 파이썬 패키지·표"
[ -d "$APP/backend/.venv" ] || python3 -m venv "$APP/backend/.venv"
"$APP/backend/.venv/bin/pip" install -q --upgrade pip
"$APP/backend/.venv/bin/pip" install -q -r "$APP/backend/requirements.txt"
chown -R gangsa:gangsa "$APP"
chmod 755 "$APP" "$APP/frontend" "$APP/frontend/dist"
chmod 700 "$APP/storage" "$APP/backups"
chmod 600 "$ENV"
cd "$APP/backend" && sudo -u gangsa "$APP/backend/.venv/bin/python" -m app.manage init && cd /
if [ "$INSTANCE" = dev ]; then
  cd "$APP/backend" && sudo -u gangsa "$APP/backend/.venv/bin/python" -m app.manage seed && cd /
fi

echo "== 5/6 서비스"
sed -e "s#/srv/gangsa#$APP#g" -e "s#127.0.0.1:8400#127.0.0.1:$PORT#" -e "s#^Description=강사잇다#Description=강사잇다($INSTANCE)#" \
  "$APP/deploy/gangsa-api.service" > "/etc/systemd/system/$NAME-api.service"
if [ "$INSTANCE" = prod ]; then
  cp "$APP/deploy/gangsa-daily.service" "$APP/deploy/gangsa-daily.timer" /etc/systemd/system/
fi
systemctl daemon-reload
systemctl enable -q "$NAME-api"
systemctl restart "$NAME-api"
if [ "$INSTANCE" = prod ]; then systemctl enable -q gangsa-daily.timer; systemctl start gangsa-daily.timer; fi

echo "== 6/6 nginx"
if [ ! -f "/etc/nginx/sites-available/$NAME" ] || [ "${FORCE_NGINX:-0}" = 1 ]; then
  if [ -z "$DOMAIN" ]; then echo "nginx 설정에는 DOMAIN 이 필요해요"; exit 1; fi
  sed -e "s/__DOMAIN__/$DOMAIN/g" -e "s/gangsa_api/${NAME//-/_}_api/g" -e "s#/srv/gangsa/#$APP/#g" -e "s#127.0.0.1:8400#127.0.0.1:$PORT#" \
    "$APP/deploy/nginx-gangsa.conf" > "/etc/nginx/sites-available/$NAME"
  if [ "$INSTANCE" = dev ]; then
    # 개발 서버는 아무나 못 보게 사이트 앞에 비밀번호를 건다
    if [ ! -f /etc/nginx/gangsa-dev.htpasswd ]; then
      DEVPW="$(python3 -c 'import secrets;print(secrets.token_urlsafe(9))')"
      printf 'gangsa:%s\n' "$(openssl passwd -apr1 "$DEVPW")" > /etc/nginx/gangsa-dev.htpasswd
      chmod 640 /etc/nginx/gangsa-dev.htpasswd; chgrp www-data /etc/nginx/gangsa-dev.htpasswd
      printf '개발 서버 접속\n아이디: gangsa\n비밀번호: %s\n' "$DEVPW" > /root/gangsa-dev-login.txt; chmod 600 /root/gangsa-dev-login.txt
      echo "   개발 서버 접속 비밀번호: /root/gangsa-dev-login.txt"
    fi
    sed -i 's#^    root #    auth_basic "gangsaitda dev";\n    auth_basic_user_file /etc/nginx/gangsa-dev.htpasswd;\n    root #' "/etc/nginx/sites-available/$NAME"
  fi
  ln -sf "/etc/nginx/sites-available/$NAME" "/etc/nginx/sites-enabled/$NAME"
  nginx -t && systemctl reload nginx
  echo "   https: DNS 가 이 서버를 가리키면 → certbot --nginx -d $DOMAIN --redirect"
fi
sleep 2
curl -fsS "http://127.0.0.1:$PORT/api/health" && echo "  <- API 정상"
if [ "$INSTANCE" = prod ]; then echo "관리자 초대 링크: cd $APP/backend && sudo -u gangsa .venv/bin/python -m app.manage invite-admin 메일 이름 [--ceo]"; fi
exit 0
