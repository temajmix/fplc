#!/bin/bash
set -e

mkdir -p /opt/fplc/logs /opt/fplc/data
tar -xzf /tmp/fplc-vps.tar.gz -C /opt/fplc

if [ ! -x /opt/fplc/venv/bin/python ]; then
  python3 -m venv /opt/fplc/venv
fi
/opt/fplc/venv/bin/pip install --no-cache-dir --quiet requests beautifulsoup4

if [ -f /tmp/fplc-market.db ]; then
  cp /tmp/fplc-market.db /opt/fplc/data/market.db
fi
if [ -f /tmp/fplc.env ]; then
  cp /tmp/fplc.env /opt/fplc/.env
fi
chmod 600 /opt/fplc/.env

cat > /opt/fplc/hourly.sh <<'SH'
#!/bin/bash
cd /opt/fplc || exit 1
mkdir -p logs
./venv/bin/python -m src.crawl --all >> logs/crawl.log 2>&1
./venv/bin/python -m src.alerts --check >> logs/alerts.log 2>&1
./venv/bin/python - <<'PY' >> logs/maintenance.log 2>&1
import sqlite3
from datetime import datetime, timedelta, timezone
conn = sqlite3.connect('/opt/fplc/data/market.db')
cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
for table in ('lot_events', 'snapshots', 'segment_stats', 'item_stats'):
    conn.execute(f'DELETE FROM {table} WHERE ts < ?', (cutoff,))
conn.commit()
conn.close()
PY
SH
chmod +x /opt/fplc/hourly.sh

cat > /etc/systemd/system/fplc-bot.service <<'UNIT'
[Unit]
Description=FPLC Telegram bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/fplc
EnvironmentFile=/opt/fplc/.env
ExecStart=/opt/fplc/venv/bin/python -u -m src.telegram --run
Restart=always
RestartSec=5
User=root

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/fplc-hourly.service <<'UNIT'
[Unit]
Description=FPLC hourly crawl and alerts
After=network-online.target

[Service]
Type=oneshot
WorkingDirectory=/opt/fplc
EnvironmentFile=/opt/fplc/.env
ExecStart=/opt/fplc/hourly.sh
User=root
UNIT

cat > /etc/systemd/system/fplc-hourly.timer <<'UNIT'
[Unit]
Description=Run FPLC hourly

[Timer]
OnCalendar=hourly
Persistent=true

[Install]
WantedBy=timers.target
UNIT

systemctl daemon-reload
systemctl enable --now fplc-bot.service
systemctl enable --now fplc-hourly.timer
systemctl start fplc-hourly.service || true

df -h / | tail -1
systemctl status fplc-bot --no-pager -n 8 || true
