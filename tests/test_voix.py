"""Essais de examples/voix.py et examples/voix-installer.sh sans modèle ni réseau."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import wave
import zipfile
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest

import medias
import serveur
import verifier
import vision
from examples import voix

RACINE = Path(__file__).resolve().parents[1]


def test_installation_interrompue_et_empreinte(tmp_path, monkeypatch):
    monkeypatch.setattr(voix, "BASE", tmp_path)
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(voix.VOSK + "/am/final.mdl", b"modele")
    digest = hashlib.sha256(archive.getvalue()).hexdigest()
    monkeypatch.setattr(voix, "POIDS", {voix.VOSK + ".zip": ("exemple", digest)})
    ouvrir = Mock(side_effect=[io.BytesIO(b"erreur"), io.BytesIO(archive.getvalue())])
    monkeypatch.setattr(voix, "urlopen", ouvrir)
    with pytest.raises(ValueError, match="Téléchargement"):
        voix.installer()
    assert not list(tmp_path.iterdir())
    voix.installer()
    voix.installer()
    assert ouvrir.call_count == 2
    f = tmp_path / voix.VOSK / "am/final.mdl"
    assert f.read_bytes() == b"modele"
    f.write_bytes(b"modifie")
    with pytest.raises(ValueError, match="différent"):
        voix.installer()
    assert f.read_bytes() == b"modifie"


@pytest.mark.parametrize("nom", ["voix", "objets"])
def test_installateurs_hors_ligne_sans_telechargement(tmp_path, nom):
    # Lancer les vrais scripts avec uv et Python factices, sans environnement utilisateur.
    dossier = tmp_path / "examples"
    dossier.mkdir()
    for fichier in ("voix-installer.sh", "voix-requis.txt", "objets-installer.sh"):
        shutil.copy2(RACINE / "examples" / fichier, dossier)
    def executable(p, code):
        p.write_text("#!/bin/bash\nset -eu\n" + code)
        p.chmod(0o700)

    executable(tmp_path / "ffmpeg", "exit 99")
    executable(tmp_path / "uname", 'echo "Linux x86_64"')
    executable(tmp_path / "uv", """
if [[ "$1" == venv ]]; then
    mkdir -p "$4/bin"
    touch "$4/pyvenv.cfg"
    cp "$HOME/double" "$4/bin/python"
else
    [[ "$*" == *--require-hashes* ]]
    echo "$*" >> "$HOME/commandes"
fi
""")
    executable(tmp_path / "double", 'echo "$*" >> "$HOME/commandes"')
    env = {"HOME": str(tmp_path), "PATH": str(tmp_path) + os.pathsep + os.defpath}
    cmd = [dossier / (nom + "-installer.sh")]
    subprocess.run(cmd, env=env, check=True)
    lignes = (tmp_path / "commandes").read_text()
    assert "--python .deps/" + nom + "/bin/python" in lignes
    assert "examples/" + nom + ".py" in lignes and "installer" in lignes
    assert subprocess.run(cmd + ["imprevu"], env=env).returncode != 0


def test_ia_hors_ligne_sans_modele(monkeypatch, tmp_path):
    monkeypatch.setattr(verifier, "RACINE", tmp_path)
    monkeypatch.setenv("DREAME_ANALYSE", "/exemple/inexistant")
    assert verifier.analyse().startswith("invalide")
    monkeypatch.setenv("DREAME_PRESENCE", "relatif")
    assert verifier.programme("DREAME_PRESENCE").startswith("invalide")
    for url in ("https://example.invalid", "http://localhost:invalide", "local", "http://["):
        monkeypatch.setenv("DREAME_TTS", url)
        assert verifier.audio("DREAME_TTS").startswith("invalide")
    monkeypatch.setenv("DREAME_TTS", "http://127.0.0.1:4399/voix")
    assert "non interrogé" in verifier.audio("DREAME_TTS")


@pytest.mark.parametrize("etat,code", [([], 200), ({"charge": True}, 500), ({"charge": 1}, 200)])
def test_dialogue_verifie_le_retour_avant_envoi(monkeypatch, etat, code):
    service = Mock()
    service.get.return_value.status_code = code
    service.get.return_value.json.return_value = etat
    monkeypatch.setattr(medias.requests, "Session", lambda: nullcontext(service))
    robot = Mock(side_effect=AssertionError)
    monkeypatch.setattr(serveur, "robot", robot)
    with pytest.raises(serveur.ToolError, match="Transcription"):
        serveur.dialoguer("Phrase", appliquer=True)
    robot.assert_not_called()
    service.post.assert_not_called()


@pytest.mark.parametrize("donnee", [None, [], {"text": None}, {"text": 4}])
def test_retour_asr_invalide_apres_transmission(monkeypatch, donnee):
    monkeypatch.setenv("DREAME_ASR", "local")
    monkeypatch.setattr(vision, "voix_locale", lambda *a: json.dumps(donnee).encode())
    monkeypatch.setattr(medias, "pistes", lambda *a: {"paquets_audio": 1})
    monkeypatch.setattr(vision, "decoder", lambda *a: b"wav")
    retour = medias.reponse(b"flv", 3)
    assert retour["texte_entendu"] is None and retour["erreur_ecoute"]


def test_audio_local_sans_argument_prive(monkeypatch):
    monkeypatch.setenv("DREAME_ASR", "local")
    monkeypatch.setenv("DREAME_TEXTE_PRIVE", "hors-commande")
    commande = Mock()
    commande.return_value.stdout = b'{"text":"texte"}'
    monkeypatch.setattr(vision.subprocess, "run", commande)
    medias.verifier_ecoute()
    assert commande.call_args.args[0][-1] == "verifier"
    audio = io.BytesIO()
    with wave.open(audio, "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "PCM"))
        f.writeframes(bytes(32000))
    assert medias.transcrire(audio.getvalue())["texte_entendu"] == "texte"
    assert commande.call_args.kwargs["input"] == audio.getvalue()
    assert "DREAME_TEXTE_PRIVE" not in commande.call_args.kwargs["env"]
    assert commande.call_args.args[0][-1] == "transcrire"
    commande.side_effect = OSError("détail")
    with pytest.raises(serveur.ToolError, match="voix-installer"):
        medias.verifier_ecoute()


@pytest.mark.parametrize("index", [True, -1, 1, "0", None])
def test_analyse_ne_date_pas_une_image_inconnue(index):
    with pytest.raises(ValueError):
        medias.valider_analyse({"vues": [{"index": index}]}, 1)


@pytest.mark.parametrize("grille", [["x"], [[True]], [[1], [2, 3]], [[float("inf")]], []])
def test_grille_invalide(grille):
    with pytest.raises(ValueError):
        medias.valider_analyse({"proximite": grille}, 1, True)


def test_piper_dossier_profond(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace

    depart = Path.cwd()
    dossier = tmp_path / ("Dossier accentué " * 8) / "piper" / "espeak-ng-data"
    dossier.mkdir(parents=True)
    def synthetiser(texte, fichier):
        assert Path.cwd() == dossier.parent
        fichier.setparams((1, 2, 22050, 0, "NONE", "PCM"))
        fichier.writeframes(bytes(100))
    moteur = Mock()
    moteur.load.return_value.synthesize_wav.side_effect = synthetiser
    monkeypatch.setitem(sys.modules, "piper", SimpleNamespace(PiperVoice=moteur))
    monkeypatch.setitem(sys.modules, "piper.phonemize_espeak", SimpleNamespace(ESPEAK_DATA_DIR=dossier))
    assert voix.prononcer("Bonjour").startswith(b"RIFF")
    assert moteur.load.call_args.kwargs == {"use_cuda": False, "espeak_data_dir": "espeak-ng-data"}
    assert moteur.load.call_args.args[0].is_absolute()
    assert Path.cwd() == depart
