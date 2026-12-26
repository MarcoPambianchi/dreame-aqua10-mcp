"""Rejeu hors ligne des paires du R9547A. Aucun transport Dreame dans ces tests."""

import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from dreame.device import DreameVacuumDeviceStatus
from dreame.types import DreameVacuumAction as A
from dreame.types import DreameVacuumActionMapping
from dreame.types import DreameVacuumProperty as P
from dreame_cli.mcp_server import ToolError

import entretien as e


@pytest.fixture
def robot():
    # Données de test sans carte, compte ni session.
    data = {
        P.MAIN_BRUSH_LEFT: 98, P.MAIN_BRUSH_TIME_LEFT: 294,
        P.SIDE_BRUSH_LEFT: 97, P.SIDE_BRUSH_TIME_LEFT: 194,
        P.FILTER_LEFT: 96, P.FILTER_TIME_LEFT: 144,
        P.MOP_PAD_LEFT: 95, P.MOP_PAD_TIME_LEFT: 105,
        P.SENSOR_DIRTY_LEFT: 80, P.SENSOR_DIRTY_TIME_LEFT: 24,
        P.ONBOARD_DIRTY_WATER_TANK_LEFT: 80, P.ONBOARD_DIRTY_WATER_TANK_TIME_LEFT: 24,
        P.WHEEL_DIRTY_LEFT: 80, P.WHEEL_DIRTY_TIME_LEFT: 24,
        P.FLUFFING_ROLLER_DIRTY_LEFT: 80, P.FLUFFING_ROLLER_DIRTY_TIME_LEFT: 24,
        P.WATER_OUTLET_FILTER_DIRTY_LEFT: 80, P.WATER_OUTLET_FILTER_DIRTY_TIME_LEFT: 24,
        P.DUST_BAG_DRYING_LEFT: 0,
    }
    hd = NS(
        info=NS(model=e.MODELE, firmware_version="4.3.9_3955"),
        capability=NS(
            disable_mop_consumable=False, disable_sensor_cleaning=False, onboard_dirty_water_tank=True,
            wheel=True, fluffing_roller=False, water_outlet_filter=True,
        ),
        data={p.value: v for p, v in data.items()},
    )
    hd.get_property = lambda p: hd.data.get(p.value)
    hd.status = DreameVacuumDeviceStatus(hd)
    return NS(model=e.MODELE, did="simulation-locale", get_props=Mock()), hd


def test_inventaire(robot):
    d, hd = robot
    elements = e.lire(d, hd)["elements"]
    assert len(elements) == 9
    assert sum(f["reinitialisable"] for f in elements.values()) == 8
    assert elements["rouleau_lavant"]["heures_restantes"] == 105
    assert elements["rouleau_lavant"]["usure_pct"] == 5
    assert "usure_pct" not in elements["capteurs"]
    assert elements["capteurs"]["intervention"] == "nettoyage"
    assert elements["rouleau_auxiliaire"]["restant_pct"] == 80
    assert not elements["rouleau_auxiliaire"]["reinitialisable"]
    assert "sac" not in json.dumps(elements)
    d.get_props.assert_not_called()


@pytest.mark.parametrize("nom", ["rouleau_auxiliaire", "tous", 9, None, "RESET_FILTER", ["filtre"]])
def test_element_inconnu_ou_non_confirme(robot, nom):
    with pytest.raises(ToolError):
        e.reinitialiser(*robot, nom)


@pytest.mark.parametrize("propriete,valeur", [
    (P.FILTER_LEFT, True), (P.FILTER_LEFT, 101), (P.FILTER_LEFT, 100), (P.FILTER_LEFT, -1),
    (P.FILTER_TIME_LEFT, None), (P.FILTER_TIME_LEFT, -2), (P.FILTER_TIME_LEFT, "144"),
])
def test_valeur_invalide_ou_compteur_deja_plein(robot, propriete, valeur):
    robot[1].data[propriete.value] = valeur
    assert not e.lire(*robot)["elements"]["filtre"]["reinitialisable"]
    with pytest.raises(ToolError):
        e.reinitialiser(*robot, "filtre")


def test_zero_reel_et_proprietes_absentes(robot):
    d, hd = robot
    hd.data = {P.FILTER_LEFT.value: 0, P.FILTER_TIME_LEFT.value: 0}
    assert e.reinitialiser(d, hd, "filtre")["avant"]["usure_pct"] == 100
    hd.data.pop(P.FILTER_TIME_LEFT.value)
    assert not e.lire(d, hd)["elements"]["filtre"]["reinitialisable"]
    assert "capteurs" not in e.lire(d, hd)["elements"]


def test_action_ou_modele_change(robot, monkeypatch):
    d, hd = robot
    monkeypatch.setitem(DreameVacuumActionMapping, A.RESET_FILTER, {"siid": 9, "aiid": 1})
    assert not e.lire(d, hd)["elements"]["filtre"]["reinitialisable"]
    assert e.lire(d, hd)["elements"]["brosse_principale"]["reinitialisable"]
    hd.info.model = "autre"
    with pytest.raises(ToolError):
        e.reinitialiser(d, hd, "brosse_principale")


@pytest.mark.parametrize("nom,confirmation,service,indice,pct,heures,apres", [
    ("brosse_principale", "remplace", 9, 2, 98, 294, 300),
    ("brosse_laterale", "remplace", 10, 2, 97, 194, 200),
    ("filtre", "remplace", 11, 1, 96, 144, 150),
    ("rouleau_lavant", "remplace", 18, 1, 95, 105, 110),
    ("capteurs", "nettoye", 16, 1, 80, 24, 30),
    ("reservoir_eau_sale", "nettoye", 26, 2, 80, 24, 30),
    ("roues", "nettoye", 30, 2, 80, 24, 30),
    ("filtre_sortie_eau", "nettoye", 35, 2, 80, 24, 30),
])
def test_ordre_unique_et_relecture(robot, nom, confirmation, service, indice, pct, heures, apres):
    d, hd = robot
    actions = []
    archives = []

    def archiver(etat):
        actions.append("copie")
        archives.append(etat)
        return "copie.json"

    def relire(cles):
        actions.append("lecture")
        assert [str(cle) for cle in cles] == [f"{service}.{indice}", f"{service}.{3 - indice}"]
        valeurs = (100, apres) if (service, 1) in actions else (pct, heures)
        return dict(zip(map(str, cles), valeurs))

    d.get_props = relire
    controle = {
        "avant_envoi": lambda: actions.append("controle"),
        "archiver": archiver,
        "envoyer": lambda appareil, siid, aiid: actions.append((siid, aiid)),
    }
    simulation = e.reinitialiser(d, hd, nom, **controle)
    assert simulation["simulation"] and not simulation["envoye"]
    assert simulation["confirmation_requise"] == confirmation
    assert not actions
    resultat = e.reinitialiser(
        d, hd, nom, appliquer=True, version=simulation["version"], **{confirmation: True}, **controle,
    )
    assert actions == ["controle", "copie", "lecture", (service, 1), "lecture"]
    assert resultat["acquitte"] and resultat["confirme"]
    assert resultat["relu"]["heures_restantes"] == apres
    assert resultat["archive"] == "copie.json"
    assert archives == [{
        "element": nom, "avant": simulation["avant"], "version": simulation["version"], confirmation: True,
    }]
    assert d.did not in json.dumps([archives, resultat])


@pytest.fixture
def requete(robot):
    return {
        "appliquer": True, "remplace": True, "version": e.reinitialiser(*robot, "filtre")["version"],
        "avant_envoi": Mock(return_value=None), "archiver": Mock(return_value="copie.json"),
        "envoyer": Mock(return_value=None),
    }


@pytest.mark.parametrize("changements", [
    {"version": None}, {"version": "autre"}, {"remplace": False}, {"remplace": 1},
    {"nettoye": True}, {"appliquer": "oui"}, {"avant_envoi": None}, {"archiver": None},
    {"avant_envoi": lambda: False}, {"archiver": lambda etat: ""},
])
def test_garde_absente_ou_refusee(robot, requete, changements):
    with pytest.raises(ToolError):
        e.reinitialiser(*robot, "filtre", **(requete | changements))
    requete["envoyer"].assert_not_called()
    robot[0].get_props.assert_not_called()


def test_version_liee_au_geste_au_compteur_et_au_robot(robot, requete):
    d, hd = robot
    for nom in ("brosse_principale", "capteurs"):
        with pytest.raises(ToolError):
            e.reinitialiser(d, hd, nom, **requete)
    hd.data[P.FILTER_TIME_LEFT.value] = 143
    with pytest.raises(ToolError, match="Version"):
        e.reinitialiser(d, hd, "filtre", **requete)
    hd.data[P.FILTER_TIME_LEFT.value] = 144
    d.did = "autre-robot"
    with pytest.raises(ToolError, match="Version"):
        e.reinitialiser(d, hd, "filtre", **requete)
    requete["envoyer"].assert_not_called()


@pytest.mark.parametrize("valeurs", [{"11.1": 96, "11.2": 143}, {"11.1": 96}, {"11.1": True, "11.2": 144}])
def test_changement_concurrent_ou_reponse_incomplete(robot, requete, valeurs):
    robot[0].get_props.return_value = valeurs
    with pytest.raises(ToolError, match="Aucun envoi"):
        e.reinitialiser(*robot, "filtre", **requete)
    requete["envoyer"].assert_not_called()


def test_relecture_impossible_avant_envoi(robot, requete):
    robot[0].get_props.side_effect = TimeoutError()
    with pytest.raises(ToolError, match="Aucun envoi"):
        e.reinitialiser(*robot, "filtre", **requete)
    requete["envoyer"].assert_not_called()


@pytest.mark.parametrize("erreur,apres,acquitte,confirme", [
    (ToolError("Réponse incertaine"), {"11.1": 100, "11.2": 150}, False, True),
    (ToolError("Ordre refusé par le robot"), {"11.1": 96, "11.2": 144}, False, False),
    (TimeoutError(), {"11.1": 96, "11.2": 144}, False, False),
    (None, TimeoutError(), True, False),
    (None, {"11.1": 100, "11.2": 144}, True, False),
    (None, {"11.1": 99, "11.2": 150}, True, False),
    (None, {"11.1": 100, "11.2": {"error": -1}}, True, False),
])
def test_perte_ou_relecture_incertaine_sans_repetition(robot, requete, erreur, apres, acquitte, confirme):
    d, hd = robot
    d.get_props.side_effect = [{"11.1": 96, "11.2": 144}, apres]
    requete["envoyer"].side_effect = erreur
    resultat = e.reinitialiser(d, hd, "filtre", **requete)
    assert resultat["envoye"] and resultat["acquitte"] is acquitte and resultat["confirme"] is confirme
    assert "sans répéter" in resultat["avertissement"]
    if isinstance(erreur, ToolError):
        assert resultat["erreur_envoi"] == str(erreur)
    assert d.get_props.call_count == 2
    requete["envoyer"].assert_called_once_with(d, 11, 1)
