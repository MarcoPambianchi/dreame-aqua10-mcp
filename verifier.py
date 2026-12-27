"""Vérifier hors ligne le transport MCP, les commandes et la sortie image."""

import argparse
import asyncio
import json
import os
import shutil
import tempfile
from pathlib import Path

import mcp
from dreame_cli import settings
from mcp.client.stdio import StdioServerParameters
from PIL import Image

import configuration
import stockage
import vision

RACINE = Path(__file__).resolve().parent


def verifier_catalogue(outils):
    lectures = [o for o in outils if o.annotations and o.annotations.read_only_hint is True]
    commandes = [o for o in outils if o not in lectures]
    if len(lectures) != 34 or len(commandes) != 27 or len({o.name for o in outils}) != 61:
        raise RuntimeError("Catalogue incomplet ou différent de la version documentée.")
    for o in commandes:
        champ = o.input_schema.get("properties", {}).get("appliquer", {})
        if champ.get("type") != "boolean" or champ.get("default") is not False:
            raise RuntimeError(f"Absence de simulation par défaut dans {o.name}.")
    return len(lectures), len(commandes)


async def verifier_stdio():
    with tempfile.TemporaryDirectory(prefix="aqua10-verification-") as dossier:
        # Ce processus ne peut pas charger les accès ni les données du propriétaire.
        environnement = {
            "HOME": dossier, "DREAME_HOME": dossier, "DREAME_COFFRE": "interdit-pendant-la-verification",
            "PYTHONWARNINGS": "ignore::FutureWarning:miio.miot_device",
        }
        fichier = Path(dossier) / "plan-1.png"
        Image.new("RGB", (4, 4), "#217f97").save(fichier)
        serveur = StdioServerParameters(command=str(RACINE / "dreame-mcp"), args=[], env=environnement)
        async with mcp.Client(serveur, read_timeout_seconds=30) as client:
            outils = (await client.list_tools()).tools
            l, c = verifier_catalogue(outils)
            for nom, params in (("regarder", {}), ("dialoguer", {"texte": "Essai hors ligne"})):
                rep = await client.call_tool(nom, params)
                if rep.is_error or json.loads(rep.content[0].text).get("simulation") is not True:
                    raise RuntimeError(f"Simulation échouée pour {nom}.")
            photo = await client.call_tool("get_image", {"fichier": fichier.name})
            if photo.is_error or photo.content[0].type != "image" or photo.content[0].mime_type != "image/png":
                raise RuntimeError("Image MCP manquante.")
            return l, c


def executable(chemin):
    return chemin.is_absolute() and chemin.is_file() and os.access(chemin, os.X_OK)


def audio(nom):
    valeur = os.getenv(nom)
    if not valeur:
        return "non configuré"
    if valeur == "local":
        base = RACINE / ".deps/voix"
        fichiers = (["fr_FR-siwis-medium.onnx", "fr_FR-siwis-medium.onnx.json"] if nom == "DREAME_TTS"
                    else ["vosk-model-small-fr-0.22/am/final.mdl", "vosk-model-small-fr-0.22/graph/HCLr.fst"])
        if executable(base / "bin/python") and all((base / f).is_file() for f in fichiers):
            return "fichiers locaux présents"
        return "invalide · exécuter ./examples/voix-installer.sh"
    try:
        vision.service_local(nom)
    except configuration.ToolError:
        return "invalide · consulter docs/MEDIAS.md"
    return "adresse locale valide, service non interrogé"


def programme(nom):
    valeur = os.getenv(nom)
    if not valeur:
        return "non configuré"
    chemin = Path(valeur)
    if not executable(chemin):
        return "invalide · vérifier le chemin absolu et les droits"
    if chemin.resolve() == RACINE / "examples/objets":
        if not (executable(RACINE / ".deps/objets/bin/python") and (RACINE / ".deps/objets/nanodet.onnx").is_file()):
            return "invalide · exécuter ./examples/objets-installer.sh"
    return "exécutable présent, non lancé"


def analyse():
    if os.getenv("DREAME_ANALYSE") or not os.getenv("DREAME_GARDIEN"):
        return programme("DREAME_ANALYSE")
    dossier = Path(os.environ["DREAME_GARDIEN"])
    if executable(dossier / "venv-reid/bin/python") and (dossier / "state/run/modeles.sock").is_socket():
        return "client et socket présents, service non interrogé"
    return "invalide · vérifier le client et le socket du Gardien"


def main():
    parser = argparse.ArgumentParser(prog="./dreame-mcp verifier", allow_abbrev=False)
    parser.add_argument("--coffre", action="store_true", help="tester le coffre avec une entrée temporaire")
    options = parser.parse_args()
    if not settings.discover():
        raise SystemExit("Catalogue des réglages manquant. Relancer ./installer.sh.")
    try:
        base = configuration.repertoire()
        configuration.maison()
        if options.coffre:
            print("Coffre testé avec une entrée temporaire ·", stockage.verifier(base))
    except configuration.ToolError as erreur:
        raise SystemExit(str(erreur)) from None
    l, c = asyncio.run(verifier_stdio())
    print(f"MCP OK · {l+c} outils · {l} lectures · {c} commandes en simulation par défaut.")
    print("Catalogue des réglages, configuration, deux simulations et transfert PNG vérifiés hors ligne.")
    convertisseur = base / "dreame-vacuum-unlocked/dreame_vacuum_unlocked/dreame_lib/flv_audio.py"
    for nom, present in (
        ("FFmpeg et ffprobe", bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))),
        ("Client caméra", executable(base / "xp2p_bridge_udp")),
        ("Client interphone et convertisseur", executable(base / "p2p_intercom_udp") and convertisseur.is_file()),
    ):
        print(f"  {nom} · {'fichiers présents' if present else 'option non configurée'}")
    erreurs = []
    for nom, etat in (
        ("Analyse d’images", analyse()),
        ("Présence", programme("DREAME_PRESENCE")),
        ("Synthèse vocale", audio("DREAME_TTS")),
        ("Transcription", audio("DREAME_ASR")),
    ):
        print(f"  {nom} · {etat}")
        if etat.startswith("invalide"):
            erreurs.append(nom)
    print("Aucun accès au robot ni aux services optionnels." if options.coffre else
          "Aucun accès au robot, aux services optionnels ni au coffre.")
    if erreurs:
        raise SystemExit("Options configurées à corriger · " + ", ".join(erreurs))


if __name__ == "__main__":
    main()
