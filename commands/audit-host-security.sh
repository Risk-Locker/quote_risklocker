#!/usr/bin/env bash
# Read-only VPS host & Docker security inspection report for Risklocker.
# Usage: sudo bash commands/audit-host-security.sh

set -euo pipefail

echo "=================================================================="
echo " Risklocker VPS & Docker Host Security Report ($(date -u '+%Y-%m-%d %H:%M:%S UTC'))"
echo "=================================================================="

echo ""
echo "[1] Active SSH / Interactive Sessions (who)"
who || true

echo ""
echo "[2] Recent Logins (last -n 20 -a)"
last -n 20 -a || true

echo ""
echo "[3] Running Docker Containers (docker ps)"
if command -v docker >/dev/null 2>&1; then
  docker ps --format "table {{.ID}}\t{{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}" || true
  echo ""
  echo "[4] Container Process Lists (docker top)"
  for cname in $(docker ps --format '{{.Names}}'); do
    echo "--- Container: $cname ---"
    docker top "$cname" -eo pid,user,pcpu,pmem,comm,args || true
  done
  echo ""
  echo "[5] Recent Docker Daemon Events (last 24h)"
  docker events --since 24h --until 0s --format '{{.Time}} {{.Type}} {{.Action}} {{.Actor.Attributes.name}}' 2>/dev/null | tail -n 30 || true
else
  echo "Docker CLI not found on host."
fi

echo ""
echo "[6] Open Listening Ports (ss -tulpn)"
ss -tulpn 2>/dev/null || netstat -tulpn 2>/dev/null || true

echo ""
echo "[7] Local ARP / Neighbor MAC Table (ip neigh)"
ip neigh show 2>/dev/null || arp -a 2>/dev/null || true

echo ""
echo "[8] Top Client IPs Hitting /api/auth/login & Mutating APIs (Nginx access.log)"
NGINX_LOG="/var/log/nginx/access.log"
if [ -f "$NGINX_LOG" ]; then
  echo "--- /api/auth/login hits ---"
  grep '/api/auth/login' "$NGINX_LOG" | awk '{print $1}' | sort | uniq -c | sort -nr | head -n 20 || true
  echo "--- Top 20 IPs across all POST/PATCH/PUT/DELETE requests ---"
  grep -E '"(POST|PATCH|PUT|DELETE) /api/' "$NGINX_LOG" | awk '{print $1}' | sort | uniq -c | sort -nr | head -n 20 || true
else
  echo "Nginx access log not found at $NGINX_LOG"
fi

echo ""
echo "Report complete."
