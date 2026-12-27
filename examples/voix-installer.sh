#!/usr/bin/env bash
# Français, processeur uniquement. Les poids restent dans .deps/voix.
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")/.."
if (( $# )) || [[ "$(uname -sm)" != "Linux x86_64" ]]; then
    echo 'Usage sur Linux x86-64 : ./examples/voix-installer.sh' >&2
    exit 2
fi
for outil in ffmpeg uv; do
    command -v "$outil" >/dev/null || { echo "$outil est requis." >&2; exit 1; }
done
dossier=.deps/voix
if [[ ! -d "$dossier" ]]; then
    uv venv --python 3.13 "$dossier"
fi
if [[ -L "$dossier" || ! -f "$dossier/pyvenv.cfg" || ! -x "$dossier/bin/python" ]]; then
    echo 'Environnement inattendu. Archiver .deps/voix avant de relancer.' >&2
    exit 1
fi
uv pip install --python "$dossier/bin/python" --require-hashes -r examples/voix-requis.txt
export CUDA_VISIBLE_DEVICES='' OPENBLAS_NUM_THREADS=1
"$dossier/bin/python" -I -B examples/voix.py installer
echo 'Pour utiliser les deux moteurs dans le même terminal, exécutez'
echo 'export DREAME_TTS=local DREAME_ASR=local'
