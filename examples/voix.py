"""Moteurs français locaux. Le téléchargement est réservé à la commande installer."""

import hashlib
import io
import json
import subprocess
import sys
import tempfile
import wave
import zipfile
from pathlib import Path
from urllib.request import urlopen

BASE = Path(__file__).resolve().parents[1] / ".deps/voix"
PIPER = "fr_FR-siwis-medium.onnx"
VOSK = "vosk-model-small-fr-0.22"
SOURCE = ("https://huggingface.co/rhasspy/piper-voices/resolve/"
          "6992629d6fdfcf57cbf19cae34e747a532a390f6/fr/fr_FR/siwis/medium/")
POIDS = {
    PIPER: (SOURCE + PIPER, "b1d946fd68d0347155fa59bce0a018924abbef3c1561181db45ca463d83963ef"),
    PIPER + ".json": (SOURCE + PIPER + ".json", "3b3efdbcdcae930c40d8255527170ec5c87bf05e510b67f53d75fd028df40f43"),
    VOSK + ".zip": ("https://alphacephei.com/vosk/models/" + VOSK + ".zip",
                   "cabf6180e177eb9b3a9a9d43a437bd5e549f3a7d09525e5d69a3fed787be12ad"),
}


def empreinte(fichier):
    with fichier.open("rb") as entree:
        return hashlib.file_digest(entree, "sha256").hexdigest()


def installer():
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        for nom, (url, attendu) in POIDS.items():
            cible = BASE / nom
            if not cible.exists():
                copie = Path(tmp) / nom
                print("Téléchargement de", nom, flush=True)
                with urlopen(url, timeout=120) as rep, copie.open("wb") as out:
                    while bloc := rep.read(1024 * 1024):
                        out.write(bloc)
                if empreinte(copie) != attendu:
                    raise ValueError("Téléchargement non conforme.")
                copie.replace(cible)
            if cible.is_symlink() or empreinte(cible) != attendu:
                raise ValueError("Archiver le modèle différent avant de relancer.")
        # L’archive provient de la révision vérifiée octet par octet ci-dessus.
        with zipfile.ZipFile(BASE / (VOSK + ".zip")) as z:
            z.extractall(tmp)
        origine = Path(tmp) / VOSK
        if not (BASE / VOSK).exists():
            origine.rename(BASE / VOSK)
        else:
            for f in origine.rglob("*"):
                if f.is_file() and empreinte(f) != empreinte(BASE / f.relative_to(tmp)):
                    raise ValueError("Modèle Vosk local différent. Archiver .deps/voix.")


def convertir(source, frequence):
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "wav", "-i", "pipe:0",
         "-ac", "1", "-ar", str(frequence), "-f", "s16le", "pipe:1"],
        input=source, capture_output=True, check=True, timeout=60,
    ).stdout


def prononcer(texte):
    from contextlib import chdir
    from piper import PiperVoice
    from piper.phonemize_espeak import ESPEAK_DATA_DIR

    if not texte.strip():
        raise ValueError("Phrase vide.")
    sortie = io.BytesIO()
    # Le moteur C tronque les longs chemins absolus vers phontab. Seul ce
    # processus vocal change de dossier, jamais le serveur MCP.
    with chdir(ESPEAK_DATA_DIR.parent):
        moteur = PiperVoice.load(BASE / PIPER, use_cuda=False, espeak_data_dir=ESPEAK_DATA_DIR.name)
        with wave.open(sortie, "wb") as fichier:
            moteur.synthesize_wav(texte, fichier)
    return sortie.getvalue()


def ecouter(wav):
    from vosk import KaldiRecognizer, Model, SetLogLevel

    SetLogLevel(-1)
    moteur = KaldiRecognizer(Model(str(BASE / VOSK)), 16000)
    if wav is None:
        return
    parties = []
    with wave.open(io.BytesIO(wav), "rb") as entree:
        if entree.getparams()[:3] != (1, 2, 16000):
            raise ValueError("Format WAV attendu en mono 16 bits à 16 kHz.")
        while bloc := entree.readframes(4000):
            if moteur.AcceptWaveform(bloc):
                parties.append(json.loads(moteur.Result())["text"])
    parties.append(json.loads(moteur.FinalResult())["text"])
    return " ".join(partie for partie in parties if partie)


def essai():
    phrase = "Bonjour, le robot est prêt pour le nettoyage de la cuisine."
    voix = prononcer(phrase)
    contenu = io.BytesIO()
    with wave.open(contenu, "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "PCM"))
        f.writeframes(convertir(voix, 16000))
    entendu = ecouter(contenu.getvalue())
    if not entendu:
        raise ValueError("Aucun mot reconnu.")
    print("Phrase d’essai en mémoire ·", phrase)
    print("Reconnaissance locale ·", entendu)


if __name__ == "__main__":
    action, = sys.argv[1:]
    if action == "installer":
        installer()
        essai()
    elif action == "tester":
        essai()
    elif action == "parler":
        sys.stdout.buffer.write(convertir(prononcer(sys.stdin.buffer.read().decode("utf-8")), 24000))
    elif action == "verifier":
        ecouter(None)
    elif action == "transcrire":
        print(json.dumps({"text": ecouter(sys.stdin.buffer.read())}))
    else:
        sys.exit("Commande inconnue.")
