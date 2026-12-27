"""Trousseau système ou systemd-creds utilisateur. Aucune reprise en clair."""

import hashlib
import os
import secrets
from pathlib import Path
import subprocess
import tempfile

from dreame_cli.mcp_server import ToolError


def _systemd(base, nom, donnee):
    fichier = base / (nom + ".cred")
    cmd = ["systemd-creds", "--user", "--name=dreame-" + nom]
    if donnee is None:
        try:
            contenu = fichier.read_bytes()
        except FileNotFoundError:
            return None
        return subprocess.run(
            cmd + ["decrypt", "-", "-"], input=contenu, capture_output=True, check=True
        ).stdout.decode()
    resultat = subprocess.run(
        cmd + ["encrypt", "-", "-"], input=donnee.encode(), capture_output=True, check=True
    ).stdout
    if not resultat:
        raise ValueError("Sortie vide")
    with tempfile.NamedTemporaryFile(dir=base, delete=False) as f:
        f.write(resultat)
    os.replace(f.name, fichier)


def _service(base):
    return "dreame-aqua10-mcp/" + hashlib.sha256(os.fsencode(base.resolve())).hexdigest()[:16]


def _trousseau(base, nom, donnee):
    from keyring.backends.SecretService import Keyring

    service = _service(base)
    acces = Keyring()
    if donnee is None:
        return acces.get_password(service, nom)
    acces.set_password(service, nom, donnee)


def coffre(base, nom, donnee=None):
    if nom not in {"session", "camera"}:
        raise ToolError("Entrée de coffre inconnue.")
    mode = os.environ.get("DREAME_COFFRE", "secret-service")
    moteur = {"secret-service": _trousseau, "systemd-user": _systemd}.get(mode)
    if moteur is None:
        raise ToolError("DREAME_COFFRE doit valoir secret-service ou systemd-user.")
    try:
        valeur = moteur(base, nom, donnee)
    except Exception:
        raise ToolError("Coffre inaccessible. Vérifier le trousseau et DREAME_COFFRE. Voir docs/INSTALLATION.md.") from None
    if donnee is None and not valeur:
        action = "compte" if nom == "session" else "camera"
        raise ToolError("Aucun accès enregistré. Exécuter ./dreame-mcp " + action + " dans un terminal privé.")
    return valeur


def verifier(base):
    """Vérifie une écriture et une lecture réelles, sans toucher aux entrées du compte."""
    mode = os.environ.get("DREAME_COFFRE", "secret-service")
    with tempfile.TemporaryDirectory(prefix="diagnostic-", dir=base) as temporaire:
        test = Path(temporaire)
        temoin = secrets.token_hex()
        coffre(test, "session", temoin)
        try:
            if coffre(test, "session") != temoin:
                raise ToolError("Le coffre ne restitue pas la valeur d’essai.")
        finally:
            if mode == "secret-service":
                from keyring.backends.SecretService import Keyring

                try:
                    Keyring().delete_password(_service(test), "session")
                except Exception:
                    raise ToolError("Le trousseau n’a pas retiré la donnée d’essai.") from None
    return mode
