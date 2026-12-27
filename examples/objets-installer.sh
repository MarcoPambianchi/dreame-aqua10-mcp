#!/usr/bin/env bash
# Option Linux x86-64. Aucun compte, aucune modification de l'environnement MCP.
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")/.."
if (( $# )) || [[ "$(uname -sm)" != "Linux x86_64" ]]; then
    echo 'Usage sur Linux x86-64 : ./examples/objets-installer.sh' >&2
    exit 2
fi
dossier=.deps/objets
if [[ ! -d "$dossier" ]]; then
    uv venv --python 3.13 "$dossier"
fi
if [[ -L "$dossier" || ! -f "$dossier/pyvenv.cfg" || ! -x "$dossier/bin/python" ]]; then
    echo 'Environnement inattendu. Archiver .deps/objets avant de relancer.' >&2
    exit 1
fi
uv pip install --python "$dossier/bin/python" --require-hashes --only-binary :all: -r - <<'PAQUETS'
numpy==2.4.3 --hash=sha256:d5f51900414fc9204a0e0da158ba2ac52b75656e7dce7e77fb9f84bfa343b4cc
opencv-python-headless==4.13.0.92 --hash=sha256:0525a3d2c0b46c611e2130b5fdebc94cf404845d8fa64d2f3a3b679572a5bd22 --hash=sha256:0bd48544f77c68b2941392fcdf9bcd2b9cdf00e98cb8c29b2455d194763cf99e
PAQUETS
export CUDA_VISIBLE_DEVICES='' OPENCV_OPENCL_RUNTIME=disabled
"$dossier/bin/python" -I -B examples/objets.py --installer
printf 'Détecteur CPU prêt. Définir DREAME_ANALYSE=%q\n' "$PWD/examples/objets"
