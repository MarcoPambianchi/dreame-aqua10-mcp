"""Vues du robot pour les clients image, vidéo et le service local du Gardien."""

import io
import json
import os
import shutil
import subprocess
import wave
from pathlib import Path

import requests
from dreame_cli.mcp_server import ToolError

import perception
import vision

def transcrire(wav):
    """Transcription sur le service déjà en mémoire. Ne persiste pas le son."""
    asr = vision.service_local("DREAME_ASR")
    try:
        with requests.Session() as client:
            client.trust_env = False
            if client.get(asr + "/sante", timeout=2, allow_redirects=False).json().get("charge") is not True:
                raise ToolError("Transcription locale indisponible.")
            rep = client.post(
                asr + "/v1/audio/transcriptions",
                files={"file": ("visite.wav", wav, "audio/wav")},
                data={"language": "fr"},
                timeout=60,
                allow_redirects=False,
            )
            if rep.status_code != 200:
                raise ToolError("Transcription locale refusée.")
            texte = rep.json()["text"].strip()
        with wave.open(io.BytesIO(wav)) as entree:
            duree = entree.getnframes() / entree.getframerate()
    except (KeyError, AttributeError, ValueError, requests.RequestException, wave.Error, EOFError):
        raise ToolError("Réponse du moteur local indisponible.") from None
    return {
        "texte_entendu": texte or None,
        "secondes_decodables": round(duree, 3),
        "moteur": "transcription-locale",
        "source": "micro Dreame",
        "audio_conserve": False,
    }


def verifier_images(images):
    if images and not shutil.which("ffprobe"):
        raise ToolError("Extraction de vues indisponible. Installer ffprobe avant la prise.")


def pistes(flv):
    types = {8: 0, 9: 0}
    pos = 13
    while pos + 11 <= len(flv):
        nature = flv[pos] & 31
        suivant = pos + int.from_bytes(flv[pos + 1 : pos + 4], "big") + 15
        if suivant > len(flv):
            break
        if nature in types:
            types[nature] += 1
        pos = suivant
    return {"paquets_audio": types[8], "paquets_video": types[9]}


def convertir(contenu, arguments, format_entree="flv"):
    try:
        rep = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-threads",
                "1",
                "-protocol_whitelist",
                "pipe",
                "-f",
                format_entree,
                "-i",
                "pipe:0",
                "-map_metadata",
                "-1",
                *arguments,
                "pipe:1",
            ],
            input=contenu,
            capture_output=True,
            timeout=30,
        )
    except OSError:
        raise ToolError("FFmpeg inaccessible.") from None
    except subprocess.TimeoutExpired:
        raise ToolError("Décodage vidéo trop lent.") from None
    if rep.returncode != 0 or not rep.stdout:
        raise ToolError("Séquence vidéo indécodable.")
    return rep.stdout


def clip(flux):
    # Le son est traité séparément et n'est jamais copié par inadvertance dans le MP4.
    sortie = convertir(
        flux,
        [
            "-map",
            "0:v:0",
            "-an",
            "-c:v",
            "copy",
            "-movflags",
            "frag_keyframe+empty_moov+default_base_moof",
            "-f",
            "mp4",
        ],
    )
    if sortie[4:8] != b"ftyp":
        raise ToolError("Vidéo MP4 invalide.")
    return sortie


def echantillons(contenu, n, *, fmt="flv"):
    """Décoder des trames effectivement reçues, sans créer d'image intermédiaire."""
    try:
        p = subprocess.run(
            [
                "ffprobe",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "pipe",
                "-f",
                fmt,
                "-select_streams",
                "v:0",
                "-show_entries",
                "frame=best_effort_timestamp_time",
                "-of",
                "json",
                "-i",
                "pipe:0",
            ],
            input=contenu,
            capture_output=True,
            timeout=20,
            check=True,
        )
        pts = [float(t["best_effort_timestamp_time"]) for t in json.loads(p.stdout)["frames"]]
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        raise ToolError("Horodatages vidéo manquants.") from None
    if not pts or not 1 <= n <= 16:
        raise ToolError("Impossible d’extraire ces images.")
    indices = perception.choisir(min(n, len(pts)), len(pts))
    select = "select=" + "+".join(f"eq(n\\,{i})" for i in indices)
    donnees = convertir(
        contenu,
        [
            "-an",
            "-vf",
            select,
            "-fps_mode",
            "passthrough",
            "-threads",
            "1",
            "-c:v",
            "mjpeg",
            "-q:v",
            "3",
            "-f",
            "image2pipe",
        ],
        format_entree=fmt,
    )
    photos = []
    pos = 0
    for i in indices:
        fin = donnees.find(b"\xff\xd9", pos)
        if fin < 0 or donnees[pos : pos + 2] != b"\xff\xd8":
            raise ToolError("Trame vidéo incomplète.")
        photos.append((round(pts[i] - pts[0], 3), donnees[pos : fin + 2]))
        pos = fin + 2
    return {"images_recues": len(pts), "intervalle_s": round(pts[-1] - pts[0], 3)}, photos


def modele(images, visages=False, mouvement=False, profondeur=False, *, relief=False, corps=False):
    if not 1 <= len(images) <= 16:
        raise ToolError("Le service d’analyse attend 1 à 16 images.")
    entree = b"".join(len(img).to_bytes(4, "big") + img for img in images)
    externe = os.environ.get("DREAME_ANALYSE")
    gardien = os.environ.get("DREAME_GARDIEN")
    if externe and os.path.isabs(externe):
        cmd = [externe]
        cmd_pose = [externe, "--corps"]
        dossier = None
    elif not externe and gardien and os.path.isabs(gardien):
        dossier = Path(gardien)
        script = Path(__file__).with_name("perception.py")
        cmd = [dossier / "venv-reid/bin/python", script]
        cmd_pose = [dossier.parent / "mot-eveil/livekit-wakeword/.venv-carte/bin/python", script, "--corps"]
    else:
        raise ToolError("Configurer DREAME_ANALYSE ou DREAME_GARDIEN. Les images restent lisibles via get_image.")
    if visages:
        cmd.append("--visages")
    if mouvement:
        cmd.append("--mouvement")
    if profondeur:
        cmd.append("--profondeur")
    if relief:
        cmd.append("--relief")
    try:
        rep = subprocess.run(cmd, input=entree, capture_output=True, check=True, timeout=70, cwd=dossier)
        resultat = json.loads(rep.stdout)
        if not isinstance(resultat, dict) or not isinstance(resultat.get("proximite" if relief else "vues"), list):
            raise ValueError
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ToolError("Analyse locale indisponible. Ne pas déduire une absence.") from None
    if corps:
        try:
            rep = subprocess.run(cmd_pose, input=entree, capture_output=True, check=True, timeout=70)
            resultat["corps"] = json.loads(rep.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            resultat["corps"] = {"indisponible": True, "raison": "Pose 2D indisponible. Présence inconnue."}
    return resultat


def reponse(flux, secondes):
    mesures = pistes(flux)
    try:
        if not mesures["paquets_audio"]:
            raise ToolError("Piste audio absente. Ambiance inconnue.")
        mesures.update(transcrire(vision.decoder(flux, True, secondes)))
    except ToolError as erreur:
        mesures.update(texte_entendu=None, erreur_ecoute=str(erreur))
    return mesures
