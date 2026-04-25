#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
#  Firewall rules — BACKEND HOST (10.160.100.167)
#  Run as root: sudo bash firewall-backend.sh
# ─────────────────────────────────────────────────────────────────────────────

set -e

echo "==> Configuring firewall on Backend (10.160.100.167)"

# Use firewalld (default on CentOS 7/8/9)
# If using iptables directly, see commented section below

# ── firewalld ────────────────────────────────────────────────────────────────
systemctl enable --now firewalld

# Allow AIRS proxy port ONLY from the frontend host
firewall-cmd --permanent --zone=public \
  --add-rich-rule='rule family="ipv4" source address="10.160.50.32" port port="8080" protocol="tcp" accept'

# Block port 8080 from everything else (deny by default if not in any zone rule)
# The above rich-rule takes precedence for the specific source

# Allow SSH (keep this or you'll lock yourself out)
firewall-cmd --permanent --zone=public --add-service=ssh

# Reload
firewall-cmd --reload
firewall-cmd --list-all

echo ""
echo "==> Backend firewall configured."
echo "    Port 8080: OPEN to 10.160.50.32 (frontend)"
echo "    Port 8080: BLOCKED from all other sources"
echo ""

# ── Verify Docker can still reach Ollama ─────────────────────────────────────
echo "==> Testing connectivity to Ollama at 10.160.24.247:11434 ..."
if curl -sf --max-time 5 http://10.160.24.247:11434/api/tags > /dev/null; then
    echo "    OK — Ollama is reachable"
else
    echo "    WARN — Cannot reach Ollama. Check firewall on 10.160.24.247"
    echo "           Run firewall-ollama.sh on the Ollama host"
fi

# ──────────────────────────────────────────────────────────────────────────────
# ALTERNATIVE: iptables (if firewalld is not available)
# ──────────────────────────────────────────────────────────────────────────────
# iptables -A INPUT -p tcp --dport 8080 -s 10.160.50.32 -j ACCEPT
# iptables -A INPUT -p tcp --dport 8080 -j DROP
# service iptables save
