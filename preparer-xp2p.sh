#!/usr/bin/env bash
# Option séparée. Les sources et le SDK restent chez l'utilisateur.
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
if [[ "$(uname -sm)" != 'Linux x86_64' ]]; then
  echo 'Les bibliothèques choisies nécessitent Linux x86-64.' >&2
  exit 1
fi
for outil in git docker ffmpeg ffprobe; do
  command -v "$outil" >/dev/null || { echo "$outil est requis." >&2; exit 1; }
done
racine="$(.venv/bin/python -c 'import configuration; print(configuration.repertoire())')"
export GIT_TERMINAL_PROMPT=0
sources() {
  local dossier="$racine/${1#*/}"
  if [[ ! -d "$dossier/.git" ]]; then
    git init -q "$dossier"
  fi
  if ! git -C "$dossier" rev-parse --verify --quiet HEAD >/dev/null; then
    git -C "$dossier" fetch -q --depth=1 --no-tags "https://github.com/$1.git" "$2"
    git -C "$dossier" checkout -q --detach "$2"
  fi
  [[ "$(git -C "$dossier" rev-parse HEAD)" == "$2" ]] || {
    echo "Révision différente pour $1. Archiver ce répertoire avant de poursuivre." >&2
    exit 1
  }
  git -C "$dossier" diff --quiet HEAD --
}
sources giogandola98/ha-dreame-camera f7d276f94327b40ce8760c6225377eef88765a1a
sources Web3Dave/dreame-vacuum-unlocked e03b10bba4cecd4a8a1a7a62e7eb4a77d96afcb0
# Aucun fichier local dans le contexte de construction. Les archives statiques
# utilisent LTO GCC 9. Les clients sont ensuite compilés hors réseau.
docker build -t dreame-aqua10-mcp:build - <<'DOCKER'
FROM ubuntu:20.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake
DOCKER
exec ./construire-xp2p.sh
