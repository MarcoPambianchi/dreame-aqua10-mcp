"""Saisie interactive des accès. Ne conserve jamais le mot de passe."""

import getpass
import os
import re
import sys
import warnings

import serveur as s


def saisir():
    os.umask(0o077)
    if not sys.stdin.isatty():
        sys.exit("Saisie interactive requise.")
    warnings.simplefilter("error", getpass.GetPassWarning)
    mode = sys.argv[1:]
    if mode == ["camera"]:
        pin = getpass.getpass("Code caméra de Dreamehome, quatre chiffres > ")
        if not re.fullmatch("[0-9]{4}", pin) or pin != getpass.getpass("Confirmer > "):
            sys.exit("Code non enregistré.")
        s.coffre("camera", pin)
        print("Code caméra enregistré. Aucune ouverture de la caméra.")
    elif mode[:1] == ["compte"] and len(mode) <= 2:
        region = mode[1] if len(mode) == 2 else "eu"
        if not re.fullmatch("[a-z]{2}", region):
            sys.exit("Code région invalide.")
        utilisateur = input("Adresse Dreamehome > ").strip()
        mot = getpass.getpass("Mot de passe Dreamehome > ")
        if not utilisateur or not mot:
            sys.exit("Adresse et mot de passe requis.")
        with (s.BASE / "session.lock").open("a") as verrou:
            s.fcntl.flock(verrou, s.fcntl.LOCK_EX)
            s.session_locale()
            cloud = s.DreameCloud.login_with_password(utilisateur, mot, region)
            cloud.disconnect()
        print("Connexion réussie. Session enregistrée dans le coffre.")
    else:
        sys.exit("Usage : ./dreame-mcp compte [eu] | camera")


if __name__ == "__main__":
    try:
        saisir()
    except s.ToolError as erreur:
        sys.exit(str(erreur))
    except Exception:
        sys.exit("Saisie ou connexion impossible. Vérifier la région, le compte et le coffre.")
