"""Client du même serveur MCP pour les installations sans agent ni MCPorter."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import mcp
from mcp.client.stdio import StdioServerParameters


class Refus(Exception):
    """Erreur présentable sans reproduire le contenu des paramètres."""


def sans_doublons(paires):
    objet = dict(paires)
    if len(objet) != len(paires):
        raise ValueError
    return objet


def arguments(texte, outil, appliquer):
    try:
        valeurs = json.loads(texte, object_pairs_hook=sans_doublons)
        json.dumps(valeurs, allow_nan=False)
    except (ValueError, RecursionError):
        raise Refus("JSON invalide ou champ en double.") from None
    if not isinstance(valeurs, dict):
        raise Refus("Fournir un objet JSON.")
    champs = outil.input_schema.get("properties", {})
    if valeurs.keys() - champs.keys():
        raise Refus("Paramètre inconnu. Consulter ./dreame-mcp outils " + outil.name)
    if "appliquer" in valeurs and valeurs["appliquer"] is not False:
        raise Refus("Pour agir, retirer appliquer du JSON et passer --appliquer séparément.")
    if appliquer:
        if "appliquer" not in champs or "appliquer" in valeurs or outil.annotations.read_only_hint:
            raise Refus("L’option --appliquer est incompatible avec cette demande.")
        valeurs["appliquer"] = True
    return valeurs


def environnement_serveur():
    cles = {
        "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "LANG", "LC_ALL",
        "KEYRING_PROPERTY_SCHEME", "KEYRING_PROPERTY_PREFERRED_COLLECTION",
        "DREAME_HOME", "DREAME_COFFRE", "DREAME_TTS", "DREAME_ASR", "DREAME_ANALYSE",
        "DREAME_GARDIEN", "DREAME_REFERENTIEL", "DREAME_PRESENCE", "DREAME_EMPLACEMENTS",
    }
    return {cle: valeur for cle, valeur in os.environ.items() if cle in cles}


async def executer(options):
    environnement = environnement_serveur()
    params = StdioServerParameters(command=str(Path(__file__).resolve().with_name("dreame-mcp")), env=environnement)
    async with mcp.Client(params) as client:
        try:
            return await appeler(client, options)
        except Refus as refus:
            # Fermer la session normalement pour éviter l’emballage en ExceptionGroup.
            erreur = refus
    raise erreur


async def appeler(client, options):
    outils = {o.name: o for o in (await client.list_tools()).tools}
    if options.mode == "outils" and not options.nom:
        return sorted(outils)
    if options.nom not in outils:
        raise Refus("Outil inconnu. Voir ./dreame-mcp outils.")
    outil = outils[options.nom]
    if options.mode == "outils":
        return outil.model_dump(mode="json", by_alias=True, exclude_none=True)
    texte = sys.stdin.read() if options.json == "-" else options.json
    reponse = await client.call_tool(options.nom, arguments(texte, outil, options.appliquer))
    if reponse.is_error:
        message = next((c.text for c in reponse.content if c.type == "text"), "Appel refusé.")
        raise Refus(message)
    if len(reponse.content) == 1 and reponse.content[0].type == "text":
        try:
            return json.loads(reponse.content[0].text)
        except ValueError:
            return reponse.content[0].text
    return [c.model_dump(mode="json", by_alias=True, exclude_none=True) for c in reponse.content]


def main():
    p = argparse.ArgumentParser(prog="./dreame-mcp", description=__doc__, allow_abbrev=False)
    modes = p.add_subparsers(dest="mode", required=True)
    modes.add_parser("outils").add_argument("nom", nargs="?")
    appel = modes.add_parser("appel", allow_abbrev=False)
    appel.add_argument("nom")
    appel.add_argument("json", nargs="?", default="{}", help="Objet JSON ou - pour lire l’entrée standard")
    appel.add_argument("--appliquer", action="store_true", help="Envoyer une commande réelle après vérification")
    options = p.parse_args()
    try:
        resultat = asyncio.run(executer(options))
    except Refus as erreur:
        sys.exit(str(erreur))
    except Exception:
        sys.exit("Réponse MCP indisponible. Vérifier l’état avant de répéter une commande.")
    print(json.dumps(resultat, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
