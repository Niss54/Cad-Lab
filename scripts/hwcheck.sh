#!/usr/bin/env bash
# prints what's on the GX10 and saves it to ~/caliper_hwcheck.txt
{
echo "== time"; date
echo "== cpu"; uname -m; lscpu | grep -E 'Model name|^CPU\(s\)|Vendor'; nproc
echo "== gpu"; nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv 2>&1; nvidia-smi | head -15
echo "== cuda"; nvcc --version 2>/dev/null | tail -2; ls -d /usr/local/cuda* 2>/dev/null
echo "== memory"; free -h
echo "== disk"; df -h / "$HOME" | uniq
echo "== os"; grep PRETTY /etc/os-release
echo "== python"; python3 --version; ls /usr/bin/python3.1* 2>/dev/null; which uv conda micromamba pip3 tmux gh claude 2>/dev/null
echo "== docker"; docker --version; nvidia-ctk --version 2>&1 | head -1; docker info 2>/dev/null | grep -iE 'runtimes|default runtime'
echo "== images"; docker images --format '{{.Repository}}:{{.Tag}}  {{.Size}}'
echo "== containers"; docker ps -a --format '{{.Names}}  {{.Image}}  {{.Status}}  {{.Ports}}'
echo "== docker gpu test"
IMG=$(docker images --format '{{.Repository}}:{{.Tag}}' | grep -m1 -iE 'vllm|cuda|pytorch|nemo')
docker run --rm --gpus all --entrypoint nvidia-smi "${IMG:-ubuntu:24.04}" -L 2>&1 | tail -3
echo "== hf cache"; ls ~/.cache/huggingface/hub 2>/dev/null; du -sh ~/.cache/huggingface 2>/dev/null
echo "== nemotron on disk"; find / -xdev -maxdepth 6 -type d -iname '*nemotron*' 2>/dev/null | head -20
echo "== ports"; ss -ltnp 2>/dev/null | grep -E ':8000|:8080|:11434'
echo "== vllm server"; curl -s -m 3 localhost:8000/version; echo; curl -s -m 3 localhost:8000/v1/models; echo
echo "== vllm python"; python3 -c "import vllm; print(vllm.__version__)" 2>&1 | tail -1
echo "== ollama"; curl -s -m 2 localhost:11434/api/tags | head -c 400; echo
} 2>&1 | tee ~/caliper_hwcheck.txt
echo
echo "Saved to ~/caliper_hwcheck.txt — paste it into the Caliper project chat."
