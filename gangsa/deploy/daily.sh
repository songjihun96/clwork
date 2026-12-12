#!/usr/bin/env bash
# 매일(운영): ① DB 백업(30일 보관) ② 서버 밖 사본(회사 메인 서버) ③ 매일 도는 일(app.jobs.run_daily)
set -uo pipefail
APP=/srv/gangsa
mkdir -p "$APP/backups"
F="$APP/backups/gangsa-$(date +%Y%m%d).dump"
sudo -u postgres pg_dump -Fc gangsa > "$F.tmp" && mv "$F.tmp" "$F" && chmod 600 "$F" || echo "DB 백업 실패"
find "$APP/backups" -name 'gangsa-*.dump' -mtime +30 -delete
chown gangsa:gangsa "$APP/backups"/* 2>/dev/null

# 서버 밖 사본: 메인 서버의 offsite 계정(쓰기 전용 rrsync)으로 DB 백업과 올린 파일(사진·서류·계획서)을 보낸다
KEY=/root/.ssh/gangsa_offsite_ed25519
OFF=offsite@49.50.133.46
if [ -f "$KEY" ]; then
  SSH="ssh -i $KEY -o BatchMode=yes -o ConnectTimeout=20"
  if rsync -a --delete -e "$SSH" "$APP/backups/" "$OFF:backups/" && rsync -a --delete -e "$SSH" "$APP/storage/" "$OFF:storage/"; then
    touch "$APP/backups/.offsite-ok"
  else
    echo "서버 밖 사본 실패"
  fi
fi

cd "$APP/backend" && sudo -u gangsa "$APP/backend/.venv/bin/python" -m app.manage daily
