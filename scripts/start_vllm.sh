#!/usr/bin/env bash
# unused: we switched to llama-server, see start_qwen.sh
# starts Nemotron-3-Nano in vLLM on :8000 (based on NVIDIA's Spark Nemotron playbook)
# usage: bash scripts/start_vllm.sh /path/to/weights   (the folder that has config.json)
set -e
WEIGHTS="$1"
IMG="${IMG:-vllm/vllm-openai:v0.20.0}"

if [ -z "$WEIGHTS" ] || [ ! -f "$WEIGHTS/config.json" ]; then
  echo "Give the weights folder (the one with config.json). Example:"
  echo "  bash scripts/start_vllm.sh ~/models/Nemotron-3-Nano"
  exit 1
fi

if curl -s -m 2 localhost:8000/v1/models >/dev/null; then
  echo "Something is already serving on :8000:"; curl -s localhost:8000/v1/models; echo
  exit 0
fi

docker image inspect "$IMG" >/dev/null 2>&1 || docker pull "$IMG"

# only add the mamba flag if this vLLM version has it
EXTRA=""
if docker run --rm --entrypoint /bin/bash "$IMG" -c "vllm serve --help=all" 2>/dev/null | grep -q -- "--mamba-cache-mode"; then
  EXTRA="--mamba-cache-mode align"
fi
echo "Extra flags: ${EXTRA:-none}"

# Omni weights need the audio extras, like the playbook does
PRE=""
if grep -qi omni "$WEIGHTS/config.json"; then PRE="pip install vllm[audio] && "; fi

docker rm -f caliper-vllm >/dev/null 2>&1 || true
docker run -d --name caliper-vllm --gpus all --ipc=host -p 8000:8000 --shm-size=16g \
  -v "$WEIGHTS:/model:ro" --entrypoint /bin/bash "$IMG" -c \
  "${PRE}vllm serve /model --served-model-name nemotron-3-nano --trust-remote-code \
   --enable-prefix-caching --max-num-seqs 32 --max-model-len 16384 \
   --max-num-batched-tokens 32768 --gpu-memory-utilization 0.65 \
   --reasoning-parser nemotron_v3 --port 8000 $EXTRA"

echo "Loading the model (a few minutes). Waiting for :8000..."
for i in $(seq 1 120); do
  if curl -s -m 2 localhost:8000/v1/models >/dev/null; then
    echo "vLLM is up:"; curl -s localhost:8000/v1/models; echo; exit 0
  fi
  sleep 5
done
echo "Still not up after 10 min. Check: docker logs --tail 50 caliper-vllm"
exit 1
