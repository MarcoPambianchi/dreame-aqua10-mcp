#!/usr/bin/env python3
"""Adaptateur facultatif pour une installation Klex avec emplacements.py."""

import contextlib
import importlib.util
import io
import json
import os
import time
from pathlib import Path


def lire():
    chemin = Path(os.environ["DREAME_EMPLACEMENTS"])
    if not chemin.is_absolute() or not chemin.is_file():
        raise SystemExit("Choisir le module emplacements.py local.")
    spec = importlib.util.spec_from_file_location("emplacements_locaux", chemin)
    maison = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(maison)
    now = time.time()
    hue = maison._lire_json(maison._chemins_defaut()["hue"])
    etat = maison.evaluer(now, sources={"hue": hue})
    return {
        "lecture_s": now,
        "validite_s": maison.MOUVEMENT_ACTIF_S,
        "etat": {k: etat[k] for k in ("residents", "presents", "source_presence", "invites", "guest_count", "sejour")
                 if k in etat},
        "mouvements": maison._pieces_mouvement(hue, now),
    }


if __name__ == "__main__":
    with contextlib.redirect_stdout(io.StringIO()):
        etat = lire()
    print(json.dumps(etat, ensure_ascii=False))
