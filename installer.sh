#!/usr/bin/env bash
# Linux. Aucun accès au robot, aucun secret requis.
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
racine="$(pwd -P)"
for outil in git uv sha256sum; do
  command -v "$outil" >/dev/null || { echo "$outil est requis." >&2; exit 1; }
done
tests=0
ia=0
for option in "$@"; do
  case "$option" in
    --tests) tests=1 ;;
    --ia) ia=1 ;;
    *) echo 'Usage: ./installer.sh [--tests] [--ia]' >&2; exit 2 ;;
  esac
done
# Les sources des pilotes restent dans le répertoire ignoré par Git.
mkdir -p .deps
client="$racine/.deps/dreame-cli"
pilote=203ef3c507d5d3aaab4627323eaed6e9f71ebdf6
protocole=fb5d3754fa1cef4247f6506cae5dd6731cbf0477
obtenir() {
  local projet=$1 revision=$2 dossier=$3
  if [[ ! -d "$dossier/.git" ]]; then
    git init -q "$dossier"
  fi
  # Reprendre aussi après une coupure réseau sur le premier téléchargement.
  if ! git -C "$dossier" rev-parse --verify --quiet HEAD >/dev/null; then
    git -C "$dossier" fetch -q --no-tags --depth=1 "https://github.com/$projet.git" "$revision"
    git -C "$dossier" -c core.autocrlf=false checkout -q --detach "$revision"
  fi
  if [[ "$(git -C "$dossier" rev-parse HEAD)" != "$revision" ]]; then
    echo "Révision inattendue dans $dossier. Archiver .deps et relancer." >&2
    exit 1
  fi
}
export GIT_TERMINAL_PROMPT=0
obtenir thehesiod/dreame-cli "$pilote" "$client"
obtenir Tasshack/dreame-vacuum "$protocole" "$client/vendor/dreame-vacuum"
correctif="$racine/patches/dreame-cli.patch"
if ! git -C "$client" apply --reverse --check "$correctif" 2>/dev/null; then
  git -C "$client" apply --check "$correctif"
  git -C "$client" apply "$correctif"
fi
git -C "$client/vendor/dreame-vacuum" diff --quiet HEAD --
# Tester les fichiers corrigés, sans dépendre du format de git diff de l’utilisateur.
(
  cd "$client"
  git diff --quiet HEAD --ignore-submodules=all -- . ':!src/dreame_cli/maps.py' ':!src/dreame_cli/settings.py'
  sha256sum -c - <<'SOMMES'
5c8d1783844bfa8bfe9d9c8a1c951b0e630d6148460d295d40660c0893d5af51  src/dreame_cli/maps.py
dba642014856cf5ce00648cdd3e3cea42aaad375898675dc42bc833475e71abd  src/dreame_cli/settings.py
SOMMES
)

export UV_PROJECT_ENVIRONMENT="$racine/.venv"
uv sync --project "$client" --frozen --python 3.13
if (( tests )); then
  uv pip install --python "$racine/.venv/bin/python" 'pytest==9.2.0'
fi
"$racine/.venv/bin/python" -c 'from dreame_cli.maps import fetch_with_data; import dreame.map, mcp; from dreame_cli.settings import discover; assert discover()'
if (( ia )); then
  ./examples/voix-installer.sh
  ./examples/objets-installer.sh
  echo 'Options locales prêtes. Lancer ./dreame-mcp --ia verifier'
fi
echo "Pilote prêt. Lancer ./dreame-mcp depuis $racine"
