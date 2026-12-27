"""Interphone ponctuel. Client p2p_intercom de Web3Dave et protocole ha-dreame-camera."""

import hashlib
import io
import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import wave
from contextlib import contextmanager
from pathlib import Path
from select import select
from urllib.parse import urlparse

import requests
from dreame_cli.mcp_server import ToolError
from urllib3.exceptions import HTTPError


def video(d, path, **body):
    rep = d._activate()._api_call("dreame-third-video/tx/" + path, {"did": d.did, **body})
    if not rep or not rep.get("success"):
        raise ToolError("Session vidéo Dreame indisponible.")
    return rep["data"]["data"]


def action(d, session, a, p, **obj):
    data = json.dumps({**obj, "session": session}, separators=(",", ":"))
    rep = d.action(10001, a, [{"piid": p, "value": data}])
    if not isinstance(rep, dict) or type(rep.get("code")) is not int or rep["code"] != 0:
        raise ToolError(f"Refus Dreame vidéo à l’étape {p}. Aucun nouvel essai automatique.")


def identifier(d, session, pin):
    action(d, session, 4, 1100, open=True)
    action(d, session, 4, 1102, oldcode=hashlib.sha256(pin.encode()).hexdigest(), lazymode=0)


class CameraOccupee(ToolError):
    """Une session a été observée en cours dans Dreamehome."""


def verifier_libre(d):
    """Chez Dreame la fin peut être dans operType ou operation. L’audio fermé a status=1."""
    lignes = d.cloud_props(["10001.1", "10001.2"])
    if not lignes or not any(l.get("key") == "10001.1" for l in lignes):
        raise ToolError("État de la caméra Dreame indisponible.")
    for ligne in lignes:
        valeur = ligne.get("value")
        if not valeur and ligne.get("key") == "10001.2":
            continue
        if isinstance(valeur, str):
            try:
                valeur = json.loads(valeur)
            except ValueError:
                valeur = None
        if isinstance(valeur, dict) and "start" in (valeur.get("operation"), valeur.get("operType")):
            raise CameraOccupee("Caméra déjà en cours dans Dreamehome.")
        if not isinstance(valeur, dict) or "end" not in (valeur.get("operation"), valeur.get("operType")):
            raise ToolError("Caméra Dreame occupée ou état inconnu. Vérifier la vidéo dans Dreamehome.")


def adresse_locale(url):
    try:
        cible = urlparse(url)
        port = cible.port
    except ValueError:
        raise ToolError("Adresse locale non valide.") from None
    if (cible.hostname not in {"127.0.0.1", "localhost"} or cible.scheme != "http"
            or port == 0 or cible.username is not None or cible.password is not None):
        raise ToolError("Adresse locale XP2P indisponible.")


def service_local(nom):
    valeur = os.environ.get(nom, "")
    if not valeur:
        raise ToolError(f"Configurer le service local {nom}. Voir docs/MEDIAS.md.")
    adresse_locale(valeur)
    u = urlparse(valeur)
    if u.username is not None or u.password is not None or u.query or u.fragment:
        raise ToolError("Service local non valide.")
    return valeur.rstrip("/")


def verifier_pont(base, parole):
    client = base / ("p2p_intercom_udp" if parole else "xp2p_bridge_udp")
    if not client.is_file() or not os.access(client, os.X_OK):
        raise ToolError("Pont caméra absent. Voir docs/MEDIAS.md. Aucun appel lancé.")
    if not shutil.which("ffmpeg"):
        raise ToolError("FFmpeg absent. Aucun appel lancé.")


class ArretFlux(ToolError):
    pass


def pause(duree, arret):
    if arret is None:
        if duree:
            time.sleep(duree)
    elif select([arret], [], [], duree)[0]:
        raise ArretFlux("Arrêt à l’ouverture.")


def attendre_pont(events, arret):
    if arret is None:
        return attendre(events)
    # Réveiller la file même si le processus du pont ne répond pas.
    lecture, ecriture = os.pipe()

    def annuler():
        if arret in select([arret, lecture], [], [])[0]:
            events.put("ARRÊT")

    fil = threading.Thread(target=annuler, daemon=True)
    fil.start()
    try:
        ligne = attendre(events)
        pause(0, arret)
        return ligne
    finally:
        os.close(ecriture)
        fil.join()
        os.close(lecture)


@contextmanager
def direct(d, base, pin, audio=False, valide=None, *, parole=False, arret=None):
    pause(0, arret)
    verifier_pont(base, parole)
    verifier_libre(d)
    ident = video(d, "mgr/dev/getIdentity", os="ios")
    produit, nom = ident["productId"], ident["deviceName"]
    session = uuid.uuid4().hex
    identifier(d, session, pin)
    pause(0, arret)
    monitor = {"token": "tx", "channelId": f"{produit}/{nom}", "operType": "monitor"}
    voix = False
    try:
        action(d, session, 1, 1, **monitor, operation="start")
        if valide:
            valide()
        if audio or parole:
            voix = True
            action(d, session, 2, 2, operType="intercom", operation="start")
        pause(1 if parole else 2, arret)
        info = video(d, "dev/getP2PInfo")["p2pInfo"]
        with tempfile.TemporaryDirectory(dir=base) as dossier:
            path = Path(dossier) / "config"
            path.write_text(
                f"product_id={produit}\ndevice_name={nom}\napp_id=\napp_key=\nlan_host=\nlan_port=\n"
            )
            env = {"XP2P_INFO": info, "PATH": os.defpath}
            if parole:
                commande = [base / "p2p_intercom_udp", path, "-", "channel=0"]
            else:
                env.update(XP2P_PRODUCT_ID=produit, XP2P_DEVICE_NAME=nom, XP2P_QUALITY="standard")
                commande = [base / "xp2p_bridge_udp"]
            proc = subprocess.Popen(
                commande,
                cwd=dossier,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
            )
            events = queue.Queue()

            def lire():
                for ligne in proc.stdout:
                    if ligne.startswith("READY "):
                        events.put("LIVE_URL: " + ligne[6:].strip())
                    elif ligne.startswith(("LIVE_URL:", "SENT ")):
                        events.put(ligne.strip())
                events.put(None)

            threading.Thread(target=lire, daemon=True).start()
            try:
                liens = {}
                while "LIVE_URL" not in liens:
                    ligne = attendre_pont(events, arret)
                    tag, _, url = ligne.partition(": ")
                    adresse_locale(url)
                    liens[tag] = url
                # En deux essais, 1280x720 reçu sans la requête status qui
                # bloquait le transport. Délai mesuré avant les premières vues.
                pause(3, arret)
                yield liens, proc, events, Path(dossier), session
            finally:
                if proc.poll() is None:
                    try:
                        proc.stdin.close()
                        proc.wait(timeout=5)
                    except (BrokenPipeError, subprocess.TimeoutExpired):
                        proc.kill()
                        proc.wait()
    finally:
        try:
            if voix:
                action(d, session, 2, 2, operType="intercom", operation="end")
        finally:
            action(d, session, 1, 1, **monitor, operation="end")


def attendre(events, duree=0):
    try:
        recu = events.get(timeout=30 + duree)
    except queue.Empty:
        recu = None
    if not recu:
        raise ToolError("Le client Tencent n’a pas confirmé la transmission.")
    return recu


def lire_flv(url, audio=False, secondes=3, *, sequence=False):
    """Attend une image H.264 complète ou les paquets audio, jamais les deux ensemble.

    Le R9547A annonce les deux pistes même si l’une ne démarre pas. La durée de
    collecte audio part du premier octet, indépendamment du délai de connexion.
    Limites de la lecture ponctuelle issues de mova-local-ha, EXTRAS §6.5.
    """
    adresse_locale(url)
    data = bytearray()
    position = debut = None
    son = False
    try:
        with requests.Session() as client:
            client.trust_env = False
            with client.get(url, stream=True, allow_redirects=False, timeout=(5, 10)) as rep:
                if rep.status_code != 200:
                    raise ToolError("Le lecteur local n’a pas fourni de vidéo.")
                while len(data) < 8_000_000:
                    bloc = rep.raw.read1(32768)
                    if not bloc:
                        break
                    if debut is None:
                        debut = time.monotonic()
                    data.extend(bloc)
                    if position is None and len(data) >= 13:
                        if data[:3] != b"FLV" or int.from_bytes(data[5:9], "big") != 9:
                            raise ToolError("Format vidéo inattendu.")
                        position = 13
                    while position is not None and position + 11 <= len(data):
                        n = int.from_bytes(data[position + 1 : position + 4], "big")
                        suivant = position + n + 15
                        if suivant > len(data):
                            break
                        sorte = data[position] & 31
                        if n > 1 and sorte == 8:
                            son = True
                        if (
                            n > 1
                            and sorte == 9
                            and not (audio or sequence)
                            and data[position + 11 : position + 13] == b"\x17\x01"
                        ):
                            return bytes(data[:suivant])
                        position = suivant
                    if time.monotonic() - debut >= (secondes if audio or sequence else 10):
                        break
    except (requests.RequestException, HTTPError, OSError):
        if not ((audio and son) or (sequence and position and position > 13)):
            raise ToolError("Flux XP2P interrompu ou trop lent.") from None
    if sequence and position and position > 13:
        return bytes(data[:position])
    if audio and son:
        return bytes(data[:position])
    if audio:
        raise ToolError("Aucune piste du micro reçue. Le niveau sonore de la pièce reste inconnu.")
    raise ToolError("Pas d’image complète dans le flux de la caméra.")


def capture(url, audio=False):
    return decoder(lire_flv(url, audio), audio)


def decoder(flux, audio=False, secondes=3):
    args = (
        ["-vn", "-t", str(secondes), "-ac", "1", "-ar", "16000", "-f", "s16le"]
        if audio
        else ["-an", "-frames:v", "1", "-threads", "1", "-c:v", "mjpeg", "-f", "image2pipe"]
    )
    try:
        rep = subprocess.run(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "flv", "-i", "pipe:0", *args, "pipe:1"],
            input=flux,
            capture_output=True,
            check=False,
            timeout=20,
        )
    except OSError:
        raise ToolError("Décodeur FFmpeg inaccessible.") from None
    except subprocess.TimeoutExpired:
        raise ToolError("Le flux n’a pas répondu à temps.") from None
    if rep.returncode or not rep.stdout:
        raise ToolError("Pas de média décodable sur ce flux.")
    if audio:
        if len(rep.stdout) < 1000 or len(rep.stdout) % 2 or not any(rep.stdout):
            raise ToolError("Piste muette ou invalide, impossible de conclure sur la pièce.")
        with io.BytesIO() as sortie:
            with wave.open(sortie, "wb") as fichier:
                fichier.setparams((1, 2, 16000, 0, "NONE", "PCM"))
                fichier.writeframes(rep.stdout)
            return sortie.getvalue()
    if not rep.stdout.startswith(b"\xff\xd8") or not rep.stdout.endswith(b"\xff\xd9"):
        raise ToolError("Photo incomplète.")
    return rep.stdout


RACINE = Path(__file__).resolve().parent


def voix_locale(action, contenu=b""):
    """Le texte et le WAV passent par des tubes, jamais dans les arguments."""
    try:
        return subprocess.run(
            [RACINE / ".deps/voix/bin/python", "-I", "-B", RACINE / "examples/voix.py", action],
            input=contenu, capture_output=True, check=True, timeout=120,
            env={"PATH": os.environ.get("PATH", os.defpath), "CUDA_VISIBLE_DEVICES": "",
                 "OPENBLAS_NUM_THREADS": "1", "LANG": "C.UTF-8"},
        ).stdout
    except (OSError, subprocess.SubprocessError):
        raise ToolError("Moteur vocal local indisponible. Vérifier ./examples/voix-installer.sh et FFmpeg.") from None


def voix_http(texte):
    url = service_local("DREAME_TTS")
    try:
        with requests.Session() as client:
            client.trust_env = False
            rep = client.post(url, json={"texte": texte}, timeout=120, allow_redirects=False)
            pcm = rep.content
            if rep.status_code != 200 or rep.headers.get("Content-Type", "").split(";")[0] != "audio/pcm":
                raise ToolError("La synthèse locale n’a pas fourni de phrase utilisable.")
    except requests.RequestException:
        raise ToolError("Service de synthèse vocale indisponible.") from None
    return pcm


def preparer_voix(base, dossier, texte):
    import sys
    import wave

    wav = Path(dossier) / "voix.wav"
    if os.getenv("DREAME_TTS") == "local":
        pcm = voix_locale("parler", texte.encode("utf-8"))
    else:
        pcm = voix_http(texte)
    if not pcm or len(pcm) % 2:
        raise ToolError("La synthèse locale n’a pas fourni de phrase utilisable.")
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(24000)
        # Deux secondes de silence pour amorcer la voie montante (Web3Dave).
        f.writeframes(bytes(2 * 24000 * 2) + pcm)
    sortie = wav.with_suffix(".flv")
    mux = base / "dreame-vacuum-unlocked/dreame_vacuum_unlocked/dreame_lib/flv_audio.py"
    try:
        subprocess.run([sys.executable, mux, wav, sortie], check=True, capture_output=True, timeout=60)
    except (subprocess.SubprocessError, OSError):
        raise ToolError("Conversion audio indisponible. Vérifier le client interphone et FFmpeg.") from None
    return sortie


def parler(proc, events, fichier):
    import wave

    with wave.open(str(fichier.with_suffix(".wav")), "rb") as voix:
        duree = voix.getnframes() / voix.getframerate()
    proc.stdin.write(str(fichier) + "\n")
    proc.stdin.flush()
    if attendre(events, duree) != f"SENT {fichier} rc=0":
        raise ToolError("Transmission vocale non confirmée.")
