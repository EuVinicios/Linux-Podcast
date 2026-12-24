#!/bin/bash
# Optional offline English voice for the per-user Linux installation.
set -euo pipefail
umask 077
dir="$HOME/.local/lib/podflow-voice"
mkdir -p "$dir"
cd "$dir"
base=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium
for file in en_US-lessac-medium.onnx en_US-lessac-medium.onnx.json MODEL_CARD; do
    curl -fsSL --retry 2 "$base/$file" -o "$file.part"
done
sha256sum --check <<'SUMS'
5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f  en_US-lessac-medium.onnx.part
efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0  en_US-lessac-medium.onnx.json.part
SUMS
if [[ ! -x venv/bin/python ]]; then uv venv --python 3.12 venv; fi
uv pip install --python venv/bin/python piper-tts==1.9.2
for file in en_US-lessac-medium.onnx en_US-lessac-medium.onnx.json MODEL_CARD; do
    mv "$file.part" "$file"
done
