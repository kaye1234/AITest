#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
#  Connectivity test — run from BACKEND HOST (10.160.100.167)
#  Verifies all three hosts can talk to each other correctly.
#
#  Usage: bash test-connectivity.sh
# ─────────────────────────────────────────────────────────────────────────────

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
ok()   { echo -e "  ${GREEN}✓${NC} $1"; }
fail() { echo -e "  ${RED}✗${NC} $1"; }
warn() { echo -e "  ${YELLOW}!${NC} $1"; }

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  AIRS Demo — Connectivity Test"
echo "  Running from: $(hostname -I | awk '{print $1}')"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# ── 1. Backend → Ollama ───────────────────────────────────────────────────────
echo ""
echo "[1] Backend → Ollama (10.160.24.247:11434)"
if curl -sf --max-time 5 http://10.160.24.247:11434/api/tags > /dev/null; then
    ok "Ollama is reachable"
    MODELS=$(curl -sf http://10.160.24.247:11434/api/tags | python3 -c \
        "import sys,json; [print('     -',m['name']) for m in json.load(sys.stdin).get('models',[])]" 2>/dev/null)
    echo "     Models available:"
    echo "$MODELS"
else
    fail "Cannot reach Ollama at 10.160.24.247:11434"
    warn "→ On Ollama host: sudo bash firewall-ollama.sh"
    warn "→ On Ollama host: OLLAMA_HOST=0.0.0.0 ollama serve"
fi

# ── 2. Backend proxy self-check ───────────────────────────────────────────────
echo ""
echo "[2] Proxy self-check (localhost:8080)"
if curl -sf --max-time 5 http://localhost:8080/health > /dev/null; then
    ok "Proxy is running"
    curl -sf http://localhost:8080/health | python3 -m json.tool 2>/dev/null | sed 's/^/     /'
else
    fail "Proxy is not running on port 8080"
    warn "→ Run: docker compose -f docker-compose.backend.yml up -d"
fi

# ── 3. Backend → Prisma AIRS ─────────────────────────────────────────────────
echo ""
echo "[3] Backend → Prisma AIRS (internet)"
if curl -sf --max-time 10 https://service.api.aisecurity.paloaltonetworks.com > /dev/null 2>&1; then
    ok "Prisma AIRS endpoint is reachable"
else
    # AIRS returns non-200 on GET root, but we can check TCP
    if nc -zw5 service.api.aisecurity.paloaltonetworks.com 443 2>/dev/null; then
        ok "Prisma AIRS TCP 443 is reachable"
    else
        fail "Cannot reach Prisma AIRS — check outbound internet / proxy settings"
    fi
fi

# ── 4. Frontend reachability ──────────────────────────────────────────────────
echo ""
echo "[4] Frontend services (10.160.50.32)"
if curl -sf --max-time 5 http://10.160.50.32/ > /dev/null; then
    ok "Dashboard (port 80) is up"
else
    fail "Dashboard not reachable at http://10.160.50.32/"
    warn "→ On frontend host: docker compose -f docker-compose.frontend.yml up -d"
fi

if curl -sf --max-time 5 http://10.160.50.32:3000/ > /dev/null; then
    ok "Open WebUI (port 3000) is up"
else
    fail "Open WebUI not reachable at http://10.160.50.32:3000/"
fi

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Expected traffic flow:"
echo ""
echo "  Browser → 10.160.50.32:80   (Dashboard/nginx)"
echo "         → 10.160.50.32:3000  (Open WebUI)"
echo "         → 10.160.50.32/proxy → 10.160.100.167:8080 (AIRS Proxy)"
echo "                                       ↓"
echo "                              Prisma AIRS (cloud scan)"
echo "                                       ↓"
echo "                              10.160.24.247:11434 (Ollama)"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
