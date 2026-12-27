"""Tester les scripts distribués sans réseau, Docker, coffre ou robot."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]


def programme(chemin, script):
    chemin.parent.mkdir(exist_ok=True, parents=True)
    chemin.write_text("#!/bin/bash\nset -eu\n" + script + "\n")
    chemin.chmod(0o700)


def lancer(commande, base, env, succes=True):
    r = subprocess.run(commande, env=env, cwd=base, text=True, capture_output=True, timeout=40)
    assert (r.returncode == 0) == succes, (r.stdout, r.stderr)
    return r


@pytest.fixture
def atelier(tmp_path):
    binaires = tmp_path / "bin"
    binaires.mkdir()
    env = {
        "HOME": str(tmp_path),
        "PATH": str(binaires) + os.pathsep + os.defpath,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ALLOW_PROTOCOL": "file",
        "UV_OFFLINE": "1",
    }
    return tmp_path, binaires, env


def test_installer_revisions_locales_et_refus_fichier_modifie(atelier):
    base, binaires, env = atelier
    shutil.copy2(RACINE / "installer.sh", base)
    shutil.copytree(RACINE / "patches", base / "patches")
    # Réutiliser les deux dépôts de l'installation en lecture, sans accès Internet.
    amont = RACINE / ".deps/dreame-cli"
    options = {
        "url." + amont.as_uri() + ".insteadOf": "https://github.com/thehesiod/dreame-cli.git",
        "url." + (amont / "vendor/dreame-vacuum").as_uri() + ".insteadOf":
            "https://github.com/Tasshack/dreame-vacuum.git",
        "diff.noprefix": "true", "diff.context": "6", "core.abbrev": "12",
    }
    env["GIT_CONFIG_COUNT"] = str(len(options))
    for i, (cle, valeur) in enumerate(options.items()):
        env[f"GIT_CONFIG_KEY_{i}"] = cle
        env[f"GIT_CONFIG_VALUE_{i}"] = valeur
    programme(binaires / "uv", 'echo "$*" >> "$HOME/appels-uv"')
    programme(base / ".venv/bin/python", 'test "$1" = "-c" && test -n "$2"')
    # Simuler une interruption de téléchargement après git init.
    lancer(["git", "init", "-q", ".deps/dreame-cli"], base, env)
    lancement = ["./installer.sh", "--tests"]
    for _ in range(2):
        resultat = lancer(lancement, base, env)
        assert "Pilote prêt" in resultat.stdout
    journal = base / "appels-uv"
    appels = journal.read_text()
    assert appels.count("--frozen --python 3.13") == 2
    assert appels.count("pytest==") == 2
    lancer(["./installer.sh", "--tests", "--inconnu"], base, env, succes=False)
    assert journal.read_text() == appels
    for nom in ("voix", "objets"):
        programme(base / "examples" / (nom + "-installer.sh"), 'echo "$0" >> "$HOME/options"')
    lancer(["./installer.sh", "--tests", "--ia"], base, env)
    assert journal.read_text().count("pytest==") == 3
    assert (base / "options").read_text().splitlines() == [
        "./examples/voix-installer.sh", "./examples/objets-installer.sh"
    ]
    appels = journal.read_text()
    pilote = base / ".deps/dreame-cli/src/dreame_cli/maps.py"
    assert pilote.read_text().count("def fetch_with_data(") == 1
    with pilote.open("a") as f:
        f.write("\n# modification non prévue\n")
    lancer(lancement, base, env, succes=False)
    assert journal.read_text() == appels


@pytest.mark.parametrize("revision_correcte", [True, False])
def test_preparer_xp2p_isole_le_contexte_et_verifie_les_revisions(atelier, revision_correcte):
    base, binaires, env = atelier
    shutil.copy2(RACINE / "preparer-xp2p.sh", base)
    programme(base / ".venv/bin/python", 'echo "$HOME/donnees"')
    programme(binaires / "uname", 'echo "Linux x86_64"')
    programme(binaires / "ffmpeg", "exit 10")
    programme(binaires / "ffprobe", "exit 10")
    programme(binaires / "docker", """
test "$*" = "build -t dreame-aqua10-mcp:build -"
cat > "$HOME/image"
""")
    programme(base / "construire-xp2p.sh", 'test -s "$HOME/image" && touch "$HOME/compilation"')
    programme(binaires / "git", """
case "$1" in
    init) mkdir -p "$3/.git" ;;
    -C)
        case "$3" in
            fetch) test "$GIT_TERMINAL_PROMPT" = 0 ;;
            checkout) echo "$6" > "$2/.git/revision" ;;
            rev-parse)
                [[ "$4" != "--verify" || -f "$2/.git/revision" ]] || exit 1
                if [[ "$CORRECT" == non && "$2" == */dreame-vacuum-unlocked ]]; then
                    echo incorrect
                else
                    cat "$2/.git/revision"
                fi ;;
            diff) test "$4" = --quiet ;;
            *) exit 3 ;;
        esac ;;
    *) exit 4 ;;
esac
""")
    env["CORRECT"] = "oui" if revision_correcte else "non"
    r = lancer(["./preparer-xp2p.sh"], base, env, succes=revision_correcte)
    assert (base / "compilation").exists() is revision_correcte
    if revision_correcte:
        dockerfile = (base / "image").read_text()
        assert "FROM ubuntu:20.04" in dockerfile and "COPY " not in dockerfile
        for nom in ("ha-dreame-camera", "dreame-vacuum-unlocked"):
            ref = (base / "donnees" / nom / ".git/revision").read_text().strip()
            assert re.fullmatch("[0-9a-f]{40}", ref)
            assert ref in (RACINE / "construire-xp2p.sh").read_text()
    else:
        assert "Révision différente" in r.stderr and not (base / "image").exists()


def test_adaptateur_presence_klex_sortie_json_et_chemin(atelier):
    base, _, env = atelier
    adaptateur = RACINE / "examples/presence_klex.py"
    commande = [sys.executable, str(adaptateur)]
    module = base / "emplacements.py"
    module.write_text("""
print("diagnostic interne")
MOUVEMENT_ACTIF_S = 42
def _chemins_defaut():
    return {"hue": "fictif"}
def _lire_json(chemin):
    assert chemin == "fictif"
    return {"piece": "Atelier"}
def evaluer(now, sources):
    assert sources["hue"]["piece"] == "Atelier"
    return {"presents": ["Alice"], "source_presence": "registre", "interne": "exclu"}
def _pieces_mouvement(hue, now):
    return {hue["piece"]: {"age_s": 5}}
""")
    env["DREAME_EMPLACEMENTS"] = module.name
    lancer(commande, base, env, succes=False)
    env["DREAME_EMPLACEMENTS"] = str(module)
    sortie = json.loads(lancer(commande, base, env).stdout)
    assert sortie["lecture_s"] > 0 and sortie["validite_s"] == 42
    assert sortie["etat"] == {"presents": ["Alice"], "source_presence": "registre"}
    assert sortie["mouvements"] == {"Atelier": {"age_s": 5}}


def test_reference_et_schemas_publies(atelier):
    base, _, env = atelier
    commande = [sys.executable, str(RACINE / "scripts/reference.py")]
    assert "61 outils" in lancer([*commande, "--check"], base, env).stdout
    objets = json.loads(lancer([*commande, "--json"], base, env).stdout)
    reference = (RACINE / "docs/OUTILS.md").read_text()
    titres = re.findall(r"^### (\w+)$", reference, flags=re.M)
    assert len(titres) == len(objets) == 61
    assert sorted(titres) == sorted(t["name"] for t in objets)
    commandes = [t for t in objets if not t["annotations"]["readOnlyHint"]]
    assert len(commandes) == 27
    assert all(t["inputSchema"]["properties"]["appliquer"]["default"] is False for t in commandes)
