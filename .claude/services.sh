#!/usr/bin/env bash
# Local dev services for Article Q&A: native Ollama on the Mac + the Docker Compose stack.
# Usage: .claude/services.sh up|down|status|logs [service]
# The reranker is off by default; to run it set COMPOSE_PROFILES=rerank and RERANK_ENABLED=true in .env.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
LOGS="$REPO/.logs"
OLLAMA_PID="$LOGS/ollama.pid"
OLLAMA_URL="http://localhost:11434"

ollama_up() { curl -fs --max-time 2 "$OLLAMA_URL/api/version" >/dev/null; }

start_ollama() {
  if ollama_up; then echo "ollama: already running"; return; fi
  mkdir -p "$LOGS"
  nohup ollama serve >"$LOGS/ollama.log" 2>&1 &
  echo $! >"$OLLAMA_PID"
  for _ in $(seq 30); do ollama_up && { echo "ollama: started (log: .logs/ollama.log)"; return; }; sleep 1; done
  echo "ollama: did not start, see .logs/ollama.log" >&2; exit 1
}

stop_ollama() {
  # Only stop an Ollama this script started; leave the user's own one alone.
  if [[ -f "$OLLAMA_PID" ]]; then
    kill "$(cat "$OLLAMA_PID")" 2>/dev/null || true
    rm -f "$OLLAMA_PID"
    echo "ollama: stopped"
  fi
}

[[ -f .env ]] || { echo "Missing .env: cp .env.example .env and fill in the secrets." >&2; exit 1; }

case "${1:-status}" in
  up)
    start_ollama
    docker compose up -d --build
    docker compose ps
    ;;
  down)
    docker compose --profile '*' down  # every profile, so an optional reranker stops too; keeps the named volumes
    stop_ollama
    ;;
  status)
    if ollama_up; then echo "ollama: up"; else echo "ollama: down"; fi
    docker compose ps -a
    ;;
  logs)
    if [[ "${2:-}" == "ollama" ]]; then tail -n 200 "$LOGS/ollama.log"
    else docker compose logs --tail 200 ${2:+"$2"}; fi
    ;;
  *)
    echo "usage: $0 up|down|status|logs [service]" >&2; exit 2
    ;;
esac
