"""Flux privé à la demande, sans son. Une seule vue JPEG remplacée atomiquement.

Le verrou de session protège l'unique source XP2P. Les autres clients consultent
l'image sans ouvrir de deuxième appel. Le tube d'arrêt ne dépend pas de Dreame.
"""

import fcntl
import os
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from select import select
from tempfile import TemporaryDirectory

from dreame_cli.mcp_server import ToolError

import vision


@contextmanager
def canal(base, visite=None):
    with TemporaryDirectory(dir=base, prefix="actif-") as nom:
        chemin = Path(nom)
        (chemin / "visite").write_text(visite or "")
        os.mkfifo(chemin / "fin", 0o600)
        with (chemin / "actif").open("xb") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            fd = os.open(chemin / "fin", os.O_RDWR | os.O_NONBLOCK)
            try:
                yield chemin, fd
            finally:
                os.close(fd)


def actif(base):
    for p in base.glob("actif-*"):
        if p.is_symlink() or not p.is_dir():
            continue
        try:
            with (p / "actif").open("rb") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    return p
        except FileNotFoundError:
            pass
    raise ToolError("Aucun flux Dreame ouvert par ce serveur.")


def arreter(base, visite=None, ordre_direct=False):
    try:
        dossier = actif(base)
        if not ordre_direct and (dossier / "visite").read_text() != (visite or ""):
            raise ToolError("Arrêt réservé à la visite en cours ou à la demande directe de l’utilisateur.")
        fd = os.open(dossier / "fin", os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            os.write(fd, b"1")
        finally:
            os.close(fd)
    except OSError:
        raise ToolError("Flux déjà terminé ou arrêt indisponible.") from None


def lire(base):
    try:
        with os.fdopen(os.open(actif(base) / "vue.jpg", os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
            img = f.read()
            date = os.fstat(f.fileno()).st_mtime_ns // 1_000_000
    except OSError:
        raise ToolError("Aucune trame disponible, ouverture en cours ou terminée.") from None
    if not img.startswith(b"\xff\xd8") or not img.endswith(b"\xff\xd9"):
        raise ToolError("Vue Dreame incomplète.")
    if not 0 <= time.time_ns() // 1_000_000 - date <= 10000:
        raise ToolError("Vue figée ou horloge incohérente. Direct non confirmé.")
    return img, date


def demarrer(url, dossier):
    vision.adresse_locale(url)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ToolError("FFmpeg absent.")
    # Un JPEG par image décodée. Pas d’URL publiée aux modèles ni de serveur permanent.
    return subprocess.Popen(
        [
            os.path.abspath(ffmpeg),
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-threads",
            "1",
            "-protocol_whitelist",
            "http,tcp",
            "-rw_timeout",
            "10000000",
            "-analyzeduration",
            "1",
            "-probesize",
            "32",
            "-f",
            "flv",
            "-i",
            url,
            "-map",
            "0:v:0",
            "-an",
            "-threads",
            "1",
            "-fps_mode",
            "passthrough",
            "-c:v",
            "mjpeg",
            "-q:v",
            "3",
            "-f",
            "image2",
            "-update",
            "1",
            "-atomic_writing",
            "1",
            str(dossier / "vue.jpg"),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={"PATH": os.defpath},
    )


def diffuser(base, url, secondes, prolonger, *, ouvert=None):
    if ouvert is None:
        with canal(base) as etat:
            return diffuser(base, url, secondes, prolonger, ouvert=etat)
    chemin, fd = ouvert
    if select([fd], [], [], 0)[0]:
        return {
            "duree_s": 0,
            "fin": "arrêt demandé",
            "image_decodee": False,
            "micro": False,
            "enregistrement": False,
        }
    else:
        proc = demarrer(url, chemin)
        debut = time.monotonic()
        fin = debut + secondes
        prochaine = debut + 20
        motif = "durée"
        try:
            # ffmpeg écrit vers le fichier uniquement. La fermeture de stdout
            # réveille select si le décodeur s'arrête avant la fin.
            with proc.stdout as sortie:
                while True:
                    reste = min(fin, prochaine) - time.monotonic()
                    r, _, _ = select([fd, sortie], [], [], max(0, reste))
                    if fd in r:
                        motif = "arrêt demandé"
                        break
                    if sortie in r:
                        motif = "source terminée"
                        break
                    if time.monotonic() >= fin:
                        break
                    prolonger()
                    prochaine += 20
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        image = (chemin / "vue.jpg").is_file()
        return {
            "duree_s": round(time.monotonic() - debut, 2),
            "fin": motif,
            "image_decodee": image,
            "micro": False,
            "enregistrement": False,
        }
