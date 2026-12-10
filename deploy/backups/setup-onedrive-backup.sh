#!/usr/bin/env bash
# Guided one-time setup for 1 TB Microsoft OneDrive encrypted backups (rclone + rclone crypt)
# and systemd backup timers on the RiskLocker VPS.
set -euo pipefail

DEPLOY_DIR="${RL_DEPLOY_PATH:-/var/www/html/quote_risklocker}"
BACKUP_SCRIPT="${DEPLOY_DIR}/deploy/backups/backup-to-onedrive.sh"
VERIFY_SCRIPT="${DEPLOY_DIR}/deploy/backups/verify-backup-restore.sh"

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root: sudo bash deploy/backups/setup-onedrive-backup.sh" >&2
  exit 1
fi

if ! command -v rclone >/dev/null 2>&1; then
  echo "== Installing rclone..."
  apt-get update -y && apt-get install -y rclone
fi

chmod +x "${BACKUP_SCRIPT}" "${VERIFY_SCRIPT}"

cat >/etc/systemd/system/risklocker-backup.service <<EOF
[Unit]
Description=RiskLocker Encrypted PostgreSQL Backup
After=docker.service

[Service]
Type=oneshot
ExecStart=/bin/bash ${BACKUP_SCRIPT}
EOF

cat >/etc/systemd/system/risklocker-backup.timer <<EOF
[Unit]
Description=Run RiskLocker Hourly Business-Hours & Nightly DB Backups (MYT)

[Timer]
OnCalendar=*-*-* 00..12:05:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat >/etc/systemd/system/risklocker-backup-nightly.service <<EOF
[Unit]
Description=RiskLocker Nightly Encrypted DB + Storage Sync
After=docker.service

[Service]
Type=oneshot
ExecStart=/bin/bash ${BACKUP_SCRIPT} --daily --with-storage
EOF

cat >/etc/systemd/system/risklocker-backup-nightly.timer <<EOF
[Unit]
Description=Run RiskLocker Nightly Backup + Storage Sync (02:15 MYT / 18:15 UTC)

[Timer]
OnCalendar=*-*-* 18:15:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat >/etc/systemd/system/risklocker-backup-verify.service <<EOF
[Unit]
Description=RiskLocker Weekly Backup Restore Verification Drill
After=docker.service

[Service]
Type=oneshot
ExecStart=/bin/bash ${VERIFY_SCRIPT}
EOF

cat >/etc/systemd/system/risklocker-backup-verify.timer <<EOF
[Unit]
Description=Run RiskLocker Weekly Backup Restore Drill (Sunday 03:00 MYT / Sat 19:00 UTC)

[Timer]
OnCalendar=Sat *-*-* 19:00:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now risklocker-backup.timer risklocker-backup-nightly.timer risklocker-backup-verify.timer

if ! rclone listremotes 2>/dev/null | grep -qx "rl_onedrive_crypt:"; then
  echo ""
  echo "========================================================================"
  echo " Systemd local backup timers are NOW ACTIVE."
  echo " To link your 1 TB Microsoft OneDrive with AES-256 encryption:"
  echo "   1. On your Windows PC (with browser), run:"
  echo "        rclone authorize \"onedrive\""
  echo "      Sign into your Microsoft OneDrive and copy the JSON token printed."
  echo "   2. On the VPS, run:"
  echo "        rclone config create rl_onedrive onedrive config_is_local=false"
  echo "        rclone config create rl_onedrive_crypt crypt remote=rl_onedrive:RiskLocker-Backups filename_encryption=standard directory_name_encryption=true"
  echo "   3. Run: bash ${BACKUP_SCRIPT} --daily --with-storage"
  echo "========================================================================"
else
  echo "== OneDrive encrypted remote rl_onedrive_crypt: is already configured."
fi
