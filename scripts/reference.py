#!/usr/bin/env python3
"""Génère la référence depuis la liste réellement exposée par le serveur."""

import argparse
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
FICHIER = RACINE / "docs/OUTILS.md"

GROUPES = {
    "État et coordination": "get_etat get_coordination get_evenements get_pieces get_equipements get_mesures rendre_la_main",
    "Nettoyage et station": "piloter nettoyer laver_piece nettoyer_zone get_bilan_lavage get_station station",
    "Programmation et réglages": "get_simulation get_reglages regler get_programmes programmer modifier_profil get_raccourcis modifier_raccourci lancer_raccourci get_plages modifier_plage get_entretien reinitialiser_entretien",
    "Cartographie et relevés": "get_plans get_geometrie modifier_carte get_zones modifier_zone get_laser actualiser_archive_laser get_evolution",
    "Historique et observations": "get_historique get_parcours get_signaux get_memoire_sol get_photo get_photo_carte",
    "Navigation sans nettoyage": "get_position get_points_de_vue get_cadrage get_contact aller_voir aller_dans_piece trajet_discret get_arrivee tourner",
    "Image, son et analyse": "regarder filmer flux_video arreter_flux get_vue get_image get_analyse get_relief parler ecouter dialoguer",
}


def valeur(x):
    return json.dumps(x, ensure_ascii=False)


def type_champ(s):
    if "enum" in s:
        return " | ".join(map(valeur, s["enum"]))
    if "anyOf" in s:
        return " | ".join(map(type_champ, s["anyOf"]))
    if s.get("type") == "array":
        return "[" + type_champ(s["items"]) + "]"
    return s.get("type", "JSON")


def documenter(outils):
    commandes = {o.name: o for o in outils}
    lignes = [
        "# Référence des outils MCP", "",
        "Cette page est produite par [le générateur](../scripts/reference.py) à partir des schémas MCP. "
        "Les champs sans valeur par défaut sont obligatoires. Les options entre guillemets sont des chaînes JSON.", "",
        "Une lecture peut joindre Dreamehome et enregistrer un fichier privé. Toute commande utilise "
        "`appliquer=false` par défaut. Lisez [le guide pratique](USAGES.md) avant d’envoyer une commande. "
        "Les accès caméra, voix, présence et analyse ont des [prérequis séparés](MEDIAS.md).", "",
    ]
    for groupe, noms in GROUPES.items():
        lignes.extend(["## " + groupe, ""])
        for nom in noms.split():
            o = commandes.pop(nom)
            mode = "Lecture" if o.annotations.read_only_hint else "Commande"
            lignes.extend(["### " + nom, "", "**" + mode + "** · " + o.description, ""])
            schema = o.input_schema
            if schema["properties"]:
                lignes.extend(["```text"])
                for cle, champ in schema["properties"].items():
                    defaut = "" if cle in schema.get("required", []) else " = " + valeur(champ.get("default"))
                    lignes.append(cle + "  " + type_champ(champ) + defaut)
                lignes.extend(["```", ""])
    if commandes:
        raise RuntimeError(f"Outils non classés {list(commandes)}")
    return "\n".join(lignes)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    choix = args.add_mutually_exclusive_group()
    choix.add_argument("--check", action="store_true", help="vérifier la référence versionnée")
    choix.add_argument("--json", action="store_true", help="émettre les schémas MCP sur stdout")
    options = args.parse_args()
    sys.path.insert(0, str(RACINE))
    with tempfile.TemporaryDirectory() as repertoire:
        os.environ["DREAME_HOME"] = repertoire
        os.environ["DREAME_COFFRE"] = "desactive"
        import serveur

        outils = asyncio.run(serveur.mcp.list_tools())
        contenu = documenter(outils)
        if options.json:
            print(json.dumps([o.model_dump(mode="json", by_alias=True, exclude_none=True) for o in outils],
                             ensure_ascii=False, indent=2))
        elif options.check:
            if contenu != FICHIER.read_text(encoding="utf-8"):
                raise SystemExit("Référence obsolète. Relancer le script sans --check.")
            print(f"Référence à jour · {len(outils)} outils")
        else:
            FICHIER.write_text(contenu, encoding="utf-8")


if __name__ == "__main__":
    main()
