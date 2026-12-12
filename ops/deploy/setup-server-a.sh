#!/bin/bash
# 운영실 메인 서버(A, 49.50.133.46) 설치·갱신. /tmp/ops-release.tgz 를 풀어 둔 뒤 root 로 실행.
#   처음: 사용자·폴더·venv·.env(토큰·SENS)·systemd·nginx·https 까지
#   다시 돌리면: 코드·화면만 바꾸고 재시작(.env·DB·토큰은 그대로)
set -euo pipefail
SRC=/tmp/ops-release

id ops >/dev/null 2>&1 || useradd --system --home-dir /srv/ops --shell /usr/sbin/nologin ops
install -d -m 755 /srv/ops /srv/ops/backend /srv/ops/frontend /srv/ops/agent
install -d -m 700 -o ops -g ops /var/lib/ops-hub
install -d -m 700 /etc/ops-agent /var/lib/ops-agent

# 코드(.env·.venv 는 건드리지 않음)
rm -rf /srv/ops/backend/app.new && cp -r "$SRC/backend/app" /srv/ops/backend/app.new
find /srv/ops/backend/app.new -name __pycache__ -prune -exec rm -rf {} +
rm -rf /srv/ops/backend/app.old; [ -d /srv/ops/backend/app ] && mv /srv/ops/backend/app /srv/ops/backend/app.old
mv /srv/ops/backend/app.new /srv/ops/backend/app
cp "$SRC/backend/requirements.txt" /srv/ops/backend/
rm -rf /srv/ops/frontend/dist.new && cp -r "$SRC/frontend/dist" /srv/ops/frontend/dist.new
rm -rf /srv/ops/frontend/dist.old; [ -d /srv/ops/frontend/dist ] && mv /srv/ops/frontend/dist /srv/ops/frontend/dist.old
mv /srv/ops/frontend/dist.new /srv/ops/frontend/dist
install -m 755 "$SRC/agent/ops_agent.py" /srv/ops/agent/ops_agent.py
cp "$SRC/agent/config.server-a.json" "$SRC/agent/config.server-b.json" /srv/ops/agent/
chmod -R a+rX /srv/ops/backend/app /srv/ops/frontend/dist

if [ ! -x /srv/ops/backend/.venv/bin/uvicorn ]; then
  python3 -m venv /srv/ops/backend/.venv
fi
/srv/ops/backend/.venv/bin/pip install -q --upgrade pip >/dev/null 2>&1 || true
/srv/ops/backend/.venv/bin/pip install -q -r /srv/ops/backend/requirements.txt

# .env — 처음 한 번만 만든다. SENS 키는 UDJ 서버 설정에서 그 네 줄만 옮긴다(화면에 찍지 않음).
if [ ! -f /srv/ops/backend/.env ]; then
  TA=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')
  TB=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')
  umask 077
  {
    echo "OPS_PUBLIC_URL=https://ops.ggm.kr"
    echo "OPS_DATA_DIR=/var/lib/ops-hub"
    echo "OPS_AGENT_TOKENS=A:$TA,B:$TB"
    echo "OPS_VAPID_SUB=mailto:contact@udjschool.ggm.kr"
    echo "# 문자(SENS) — /root/hs-portal/backend/.env 에서 옮김. 거기 키를 바꾸면 여기도 바꾸고 ops-hub 재시작"
    grep -E '^SENS_(SERVICE_ID|ACCESS_KEY|SECRET_KEY|SEND_NUMBER)=' /root/hs-portal/backend/.env || true
  } > /srv/ops/backend/.env
  chown ops:ops /srv/ops/backend/.env; chmod 600 /srv/ops/backend/.env
  printf '%s' "$TB" > /etc/ops-agent/token-b; chmod 600 /etc/ops-agent/token-b
  python3 - "$TA" <<'PY'
import json, sys
c = json.load(open("/srv/ops/agent/config.server-a.json", encoding="utf-8"))
c["token"] = sys.argv[1]
json.dump(c, open("/etc/ops-agent/config.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY
  chmod 600 /etc/ops-agent/config.json
else
  # 설정 틀이 바뀌었으면 토큰만 살려서 다시 만든다
  python3 - <<'PY'
import json
old = json.load(open("/etc/ops-agent/config.json", encoding="utf-8"))
c = json.load(open("/srv/ops/agent/config.server-a.json", encoding="utf-8"))
c["token"] = old["token"]
json.dump(c, open("/etc/ops-agent/config.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY
fi

cp "$SRC/deploy/ops-hub.service" "$SRC/deploy/ops-agent.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable ops-hub >/dev/null 2>&1
systemctl restart ops-hub
for i in $(seq 1 20); do curl -fs http://127.0.0.1:8600/api/health >/dev/null && break; sleep 1; done
curl -fs http://127.0.0.1:8600/api/health && echo " ← 운영실 응답"

if [ ! -f /etc/nginx/sites-available/ops ]; then
  cp "$SRC/deploy/nginx-ops.conf" /etc/nginx/sites-available/ops
  ln -sf /etc/nginx/sites-available/ops /etc/nginx/sites-enabled/ops
  nginx -t && systemctl reload nginx
  certbot --nginx -d ops.ggm.kr --non-interactive --redirect || echo "!! certbot 실패 — 확인 필요"
fi

systemctl enable ops-agent >/dev/null 2>&1
systemctl restart ops-agent
ls -ld /root/hs-portal
echo "완료"
