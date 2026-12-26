"""Vérifier hors ligne le transport MCP, les commandes et la sortie image."""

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


def main():
    if not settings.discover():
        raise SystemExit("Catalogue des réglages manquant. Relancer ./installer.sh.")
    try:
        configuration.maison()
    except configuration.ToolError as erreur:
        raise SystemExit(str(erreur)) from None
    l, c = asyncio.run(verifier_stdio())
    print(f"MCP OK · {l+c} outils · {l} lectures · {c} commandes en simulation par défaut.")
    print("Catalogue des réglages, configuration, deux simulations et transfert PNG vérifiés hors ligne.")
    base = configuration.repertoire()
    for nom, present in (
        ("FFmpeg et ffprobe", bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))),
        ("Client caméra", os.access(base / "xp2p_bridge_udp", os.X_OK)),
        ("Client interphone", os.access(base / "p2p_intercom_udp", os.X_OK)),
        ("Analyse d’images", bool(os.getenv("DREAME_ANALYSE") or os.getenv("DREAME_GARDIEN"))),
        ("Présence", bool(os.getenv("DREAME_PRESENCE"))),
        ("Synthèse vocale", bool(os.getenv("DREAME_TTS"))),
        ("Transcription", bool(os.getenv("DREAME_ASR"))),
    ):
        print(f"  {nom} · {'détecté' if present else 'option non configurée'}")
    print("Aucun accès au robot, aux services optionnels ni au coffre.")


if __name__ == "__main__":
    main()
