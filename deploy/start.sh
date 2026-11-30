#!/usr/bin/env bash
# Start the 6 Option-2 per-enterprise FastAPI services (ports 8000-8005) and the stakeholder portal.
set -euo pipefail

declare -a SERVICES=(
  "src.api.orchestrator_app:app:8000"
  "src.api.agrofarm_app:app:8001"
  "src.api.koperasi_app:app:8002"
  "src.api.freshfood_app:app:8003"
  "src.api.coldchain_app:app:8004"
  "src.api.supermart_app:app:8005"
)

declare -a PIDS=()

for spec in "${SERVICES[@]}"; do
  module="${spec%:*}"
  port="${spec##*:}"
  python -m uvicorn "$module" --host 127.0.0.1 --port "$port" &
  PIDS+=("$!")
done

# Wait until all 6 services answer /api/v1/health before opening the portal.
for i in "${!SERVICES[@]}"; do
  spec="${SERVICES[$i]}"
  port="${spec##*:}"
  pid="${PIDS[$i]}"
  for _ in $(seq 1 120); do
    if curl -fs "http://127.0.0.1:${port}/api/v1/health" > /dev/null; then
      echo "Service on port ${port} ready"
      break
    fi
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "Service on port ${port} exited during startup" >&2
      exit 1
    fi
    sleep 1
  done
done

exec python -m streamlit run src/portal/app.py \
  --server.port "${PORT:-7860}" \
  --server.address 0.0.0.0 \
  --server.headless true \
  --browser.gatherUsageStats false
