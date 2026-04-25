#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
#  Firewall rules — FRONTEND HOST (10.160.50.32)
#  Run as root: sudo bash firewall-frontend.sh
# ─────────────────────────────────────────────────────────────────────────────

set -e

echo "==> Configuring firewall on Frontend (10.160.50.32)"

systemctl enable --now firewalld

# Port 80  — Security Dashboard (nginx, open to demo audience / LAN)
firewall-cmd --permanent --zone=public --add-port=80/tcp

# Port 3000 — Open WebUI (open to demo audience / LAN)
firewall-cmd --permanent --zone=public --add-port=3000/tcp

# SSH
firewall-cmd --permanent --zone=public --add-service=ssh

# The frontend does NOT need to expose port 8080 — that's backend only
# The frontend does NOT open port 11434 — Ollama is never accessed directly

firewall-cmd --reload
firewall-cmd --list-all

echo ""
echo "==> Frontend firewall configured."
echo "    Port 80:   OPEN — Security Dashboard (via nginx)"
echo "    Port 3000: OPEN — Open WebUI"
echo "    Port 8080: NOT EXPOSED (proxy is on backend host)"
echo "    Port 11434:NOT EXPOSED (Ollama is on its own host)"
echo ""
echo "==> Demo access URLs:"
echo "    Dashboard : http://10.160.50.32/"
echo "    Open WebUI: http://10.160.50.32:3000/"
