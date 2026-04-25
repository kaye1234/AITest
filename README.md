# AI Security Demo — Split Deployment Guide

## Network Layout

```
┌─────────────────────────────────────────────────────────────────┐
│  Demo Audience / Browser                                        │
└────────────────────────┬────────────────────────────────────────┘
                         │ HTTP
          ┌──────────────▼──────────────────┐
          │   FRONTEND  10.160.50.32        │
          │                                 │
          │   :80   nginx → dashboard HTML  │
          │   :3000 Open WebUI              │
          │                                 │
          │   nginx /proxy/* ──────────────►│─────────┐
          └─────────────────────────────────┘         │
                                                       │ HTTP :8080
          ┌────────────────────────────────────────────▼────────┐
          │   BACKEND  10.160.100.167                           │
          │                                                      │
          │   :8080  FastAPI AIRS Proxy (main.py)               │
          │           ├─ scans prompt  → Prisma AIRS (cloud)    │
          │           ├─ scans response → Prisma AIRS (cloud)   │
          │           └─ forwards to Ollama ──────────────────► │──┐
          └──────────────────────────────────────────────────────┘  │
                                                                     │ HTTP :11434
          ┌──────────────────────────────────────────────────────────▼──┐
          │   OLLAMA  10.160.24.247                                      │
          │   :11434  ollama serve                                       │
          └──────────────────────────────────────────────────────────────┘
```

## Port Summary

| Host | Port | Service | Open To |
|------|------|---------|---------|
| 10.160.50.32 | 80 | nginx / Dashboard | Demo audience (LAN) |
| 10.160.50.32 | 3000 | Open WebUI | Demo audience (LAN) |
| 10.160.100.167 | 8080 | AIRS Proxy | 10.160.50.32 only |
| 10.160.24.247 | 11434 | Ollama | 10.160.100.167 only |

---

## Deployment Steps

### Step 1 — Ollama Host (10.160.24.247)

```bash
# Make Ollama listen on all interfaces (not just localhost)
# Add to /etc/systemd/system/ollama.service or run manually:
OLLAMA_HOST=0.0.0.0 ollama serve

# Or permanently via systemd override:
sudo systemctl edit ollama
# Add:
# [Service]
# Environment="OLLAMA_HOST=0.0.0.0"

sudo systemctl daemon-reload && sudo systemctl restart ollama

# Open firewall — allow backend proxy only
sudo bash firewall-ollama.sh

# Verify a model is pulled
ollama pull llama3       # or mistral, gemma2, etc.
ollama list
```

---

### Step 2 — Backend Host (10.160.100.167)

```bash
# Copy the backend/ folder to this host
scp -r deploy/backend/ user@10.160.100.167:~/airs-proxy/
ssh user@10.160.100.167
cd ~/airs-proxy

# Configure environment
cp .env.backend .env
nano .env
# Fill in:
#   AIRS_API_KEY=<your x-pan-token from Strata Cloud Manager>
#   AIRS_PROFILE=<your security profile name>

# Open firewall
sudo bash firewall-backend.sh

# Start the proxy
docker compose -f docker-compose.backend.yml up -d

# Verify
curl http://localhost:8080/health
```

---

### Step 3 — Frontend Host (10.160.50.32)

```bash
# Copy the frontend/ folder to this host
scp -r deploy/frontend/ user@10.160.50.32:~/airs-frontend/
ssh user@10.160.50.32
cd ~/airs-frontend

# Open firewall
sudo bash firewall-frontend.sh

# Start Open WebUI + nginx dashboard
docker compose -f docker-compose.frontend.yml up -d

# Verify
curl http://localhost/          # dashboard
curl http://localhost:3000/     # Open WebUI
```

---

### Step 4 — Run connectivity test (from backend host)

```bash
ssh user@10.160.100.167
cd ~/airs-proxy
bash test-connectivity.sh
```

Expected output — all green:
```
[1] Backend → Ollama (10.160.24.247:11434)      ✓ Ollama is reachable
[2] Proxy self-check (localhost:8080)            ✓ Proxy is running
[3] Backend → Prisma AIRS (internet)             ✓ Prisma AIRS TCP 443 is reachable
[4] Frontend services (10.160.50.32)             ✓ Dashboard (port 80) is up
                                                 ✓ Open WebUI (port 3000) is up
```

---

## Demo Access URLs

| URL | What |
|-----|------|
| http://10.160.50.32/ | Security Dashboard (main demo UI) |
| http://10.160.50.32:3000/ | Open WebUI (full chat interface) |
| http://10.160.100.167:8080/health | Proxy health check |

---

## How the dashboard reaches the backend

The dashboard HTML (`index.html`) sends requests to `/proxy/v1/chat/completions`.

Nginx on the frontend (`nginx.conf`) proxies `/proxy/*` → `http://10.160.100.167:8080/`.

This means:
- The backend IP is **never exposed to the browser**
- No CORS issues (same-origin from the browser's perspective)
- The dashboard default proxy URL is `/proxy` (no need to change it)

---

## Troubleshooting

**Open WebUI can't connect to Ollama**
→ On backend: `curl http://10.160.24.247:11434/api/tags`
→ On Ollama host: check `OLLAMA_HOST=0.0.0.0`, run `firewall-ollama.sh`

**Dashboard shows "connection error"**
→ Check nginx is running: `docker logs airs-dashboard`
→ Check proxy URL in dashboard is `/proxy` (not localhost)
→ Check backend: `curl http://10.160.100.167:8080/health` from frontend host

**AIRS not scanning (scanned: false in panel)**
→ Check `AIRS_API_KEY` and `AIRS_PROFILE` in backend `.env`
→ Check backend can reach internet: `curl https://service.api.aisecurity.paloaltonetworks.com`

**Ollama models not showing in Open WebUI**
→ In Open WebUI → Settings → Connections → set Ollama URL to `http://10.160.100.167:8080`
→ This routes through the security proxy

---

## File Structure

```
deploy/
├── backend/
│   ├── main.py                    # FastAPI AIRS proxy
│   ├── Dockerfile
│   ├── docker-compose.backend.yml
│   ├── .env.backend               # → copy to .env and fill in
│   ├── firewall-backend.sh        # firewalld rules for backend host
│   ├── firewall-ollama.sh         # firewalld rules for Ollama host
│   └── test-connectivity.sh       # end-to-end connectivity test
└── frontend/
    ├── docker-compose.frontend.yml
    ├── nginx.conf                 # serves dashboard + proxies /proxy/ to backend
    ├── .env.frontend
    ├── firewall-frontend.sh       # firewalld rules for frontend host
    └── dashboard/
        └── index.html             # Security showcase dashboard
```
