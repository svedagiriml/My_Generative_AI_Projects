#!/usr/bin/env bash
# scripts/start_all.sh
# Launch all BankRAG v2 microservices in separate terminal processes.
# Usage: bash scripts/start_all.sh
# Stop:  bash scripts/stop_all.sh

set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "═══════════════════════════════════════════════════"
echo "  BankRAG v2 — Starting all services"
echo "═══════════════════════════════════════════════════"

# Ensure data directories exist
mkdir -p data/pdfs data/chroma_db data/logs

# Check .env
if [ ! -f ".env" ]; then
    echo "⚠  .env not found — copying from .env.example"
    cp .env.example .env
fi

# Check Ollama
if ! curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
    echo "⚠  Ollama not running. Start with: ollama serve"
    echo "   Then pull a model: ollama pull mistral"
fi

# Start each service
declare -A SERVICES=(
    ["ingestion"]="python -m services.ingestion.main"
    ["retriever"]="python -m services.retriever.main"
    ["generator"]="python -m services.generator.main"
    ["guardrail"]="python -m services.guardrail.main"
    ["gateway"]="python -m services.gateway.main"
)

declare -A PORTS=(
    ["ingestion"]="8004"
    ["retriever"]="8001"
    ["generator"]="8002"
    ["guardrail"]="8003"
    ["gateway"]="8000"
)

PIDS=()

for SERVICE in ingestion retriever generator guardrail gateway; do
    CMD="${SERVICES[$SERVICE]}"
    PORT="${PORTS[$SERVICE]}"
    echo "Starting $SERVICE on port $PORT ..."
    PYTHONPATH="$ROOT" $CMD &
    PIDS+=($!)
    sleep 0.5
done

echo ""
echo "═══════════════════════════════════════════════════"
echo "  All services started!"
echo "  Gateway:   http://localhost:8000/docs"
echo "  Retriever: http://localhost:8001/docs"
echo "  Generator: http://localhost:8002/docs"
echo "  Guardrail: http://localhost:8003/docs"
echo "  Ingestion: http://localhost:8004/docs"
echo "  Frontend:  open frontend/index.html"
echo ""
echo "  Ingest PDFs: curl -X POST http://localhost:8004/ingest/directory"
echo "  Health:      curl http://localhost:8000/health"
echo "═══════════════════════════════════════════════════"

# Save PIDs for stop script
echo "${PIDS[@]}" > /tmp/bankrag_pids.txt
wait
