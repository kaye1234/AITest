#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
#  Firewall rules — OLLAMA HOST (10.160.24.247)
#  Run as root: sudo bash firewall-ollama.sh
# ─────────────────────────────────────────────────────────────────────────────

set -e

echo "==> Configuring firewall on Ollama host (10.160.24.247)"

systemctl enable --now firewalld

# Allow Ollama port ONLY from the backend proxy host
firewall-cmd --permanent --zone=public \
  --add-rich-rule='rule family="ipv4" source address="10.160.100.167" port port="11434" protocol="tcp" accept'

# Keep SSH open
firewall-cmd --permanent --zone=public --add-service=ssh

firewall-cmd --reload
firewall-cmd --list-all

echo ""
echo "==> Ollama firewall configured."
echo "    Port 11434: OPEN to 10.160.100.167 (backend proxy)"
echo "    Port 11434: BLOCKED from all other sources"
echo "    (Frontend 10.160.50.32 cannot reach Ollama directly — by design)"
echo ""

# ── Verify Ollama is running and listening ────────────────────────────────────
echo "==> Checking Ollama service..."
if systemctl is-active --quiet ollama; then
    echo "    OK — ollama service is running"
else
    echo "    WARN — ollama service is not running. Start with: ollama serve"
fi

echo ""
echo "==> Available models:"
curl -sf http://localhost:11434/api/tags | python3 -c "
import sys, json
data = json.load(sys.stdin)
for m in data.get('models', []):
    print('   ', m['name'])
" 2>/dev/null || echo "    (could not list models — is Ollama running?)"
