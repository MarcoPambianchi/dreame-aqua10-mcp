"""Trousseau système ou systemd-creds utilisateur. Aucune reprise en clair."""

import hashlib
import os
import subprocess
import tempfile

from dreame_cli.mcp_server import ToolError


def _systemd(base, nom, donnee):
    fichier = base / (nom + ".cred")
    cmd = ["systemd-creds", "--user", "--name=dreame-" + nom]
    if donnee is None:
        return subprocess.run(
            cmd + ["decrypt", "-", "-"], input=fichier.read_bytes(), capture_output=True, check=True
        ).stdout.decode()
    resultat = subprocess.run(
        cmd + ["encrypt", "-", "-"], input=donnee.encode(), capture_output=True, check=True
    ).stdout
    if not resultat:
        raise ValueError("Sortie vide")
    with tempfile.NamedTemporaryFile(dir=base, delete=False) as f:
        f.write(resultat)
    os.replace(f.name, fichier)


def _trousseau(base, nom, donnee):
    from keyring.backends.SecretService import Keyring

    service = "dreame-aqua10-mcp/" + hashlib.sha256(os.fsencode(base.resolve())).hexdigest()[:16]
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
