#!/usr/bin/env bash
# starts Qwen3.6-35B-A3B (with vision) in llama-server on 127.0.0.1:8001, in tmux session "qwen"
# thinking is off and JSON schemas are enforced; Ollama drops the schema when think=false
# usage: bash scripts/start_qwen.sh
set -e
MODEL_DIR="${MODEL_DIR:-$HOME/unsloth/Qwen3.6-35B-A3B-GGUF}"
MODEL="${MODEL:-$MODEL_DIR/Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf}"
MMPROJ="${MMPROJ:-$MODEL_DIR/mmproj-F16.gguf}"
SERVER="${SERVER:-$HOME/llama.cpp/build/bin/llama-server}"
PORT=8001
LOG="$HOME/llama-server.log"

if curl -s -m 2 "localhost:$PORT/v1/models" >/dev/null; then
  echo "Something is already serving on :$PORT:"; curl -s "localhost:$PORT/v1/models"; echo
  exit 0
fi

if tmux has-session -t =qwen 2>/dev/null; then
  echo "tmux session 'qwen' exists but :$PORT is not answering. Check: tail -n 30 $LOG"
  exit 1
fi

for f in "$SERVER" "$MODEL" "$MMPROJ"; do
  [ -e "$f" ] || { echo "Missing: $f"; exit 1; }
done

# clear the old log so we don't see last run's "server is listening"
: > "$LOG"
# 16 slots split the 262144 context, so each request gets up to 16384 tokens
tmux new -d -s qwen "$SERVER -m $MODEL --mmproj $MMPROJ --host 127.0.0.1 --port $PORT \
  -ngl 999 --parallel 16 -c 262144 --jinja --reasoning-budget 0 -fa on 2>&1 | tee $LOG"

echo "Loading the model. Waiting for :$PORT..."
for i in $(seq 1 90); do
  if grep -q "server is listening" "$LOG"; then
    echo "llama-server is up on :$PORT (watch it: tmux attach -t qwen)"
    echo "Ollama keeps its own copy loaded; free it with: ollama stop qwen3.6:35b"
    exit 0
  fi
  if ! tmux has-session -t =qwen 2>/dev/null; then
    echo "llama-server exited. Check: tail -n 30 $LOG"; exit 1
  fi
  sleep 2
done
echo "Still not up after 3 min. Check: tail -n 30 $LOG"
exit 1
