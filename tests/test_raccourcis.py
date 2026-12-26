"""Simulations hors réseau, y compris avec le véritable encodeur de Tasshack."""

import base64
import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from dreame.device import DreameVacuumDevice, DreameVacuumDeviceInfo
from dreame.types import DreameVacuumProperty, Shortcut
from dreame_cli.maps import Room, SavedMap

import raccourcis as r


def nom(texte):
    return base64.b64encode(texte.encode()).decode()


def reponse(valeur):
    return {"code": 0, "out": [{"value": valeur}]}


class Robot:
    def __init__(self):
        self.index = [{"id": 26, "name": nom("Après dîner")}]
        self.plans = [{"id": 26, "mapId": "2"}]
        self.etapes = [[[4, 2, 32, 2, 2, 1, 0, 0, 2]]]
        self.appels = []
        self.editions = []
        self.acquittement = reponse("0")
        self.execution = True

    def get_props(self, cles):
        assert cles == [r.PropKey(4, 48)]
        self.appels.append("4.48")
        return {"4.48": json.dumps(self.index)}

    def action(self, siid, aiid, params):
        assert (siid, aiid) == (4, 8)
        assert len(params) == 1 and params[0]["piid"] == 10
        valeur = json.loads(params[0]["value"])
        cmd, cible = valeur["cmd"], valeur["params"]
        self.appels.append(cmd)
        if cmd == "GET_COMMANDS":
            assert cible == {}
            return reponse(json.dumps(self.plans))
        if cmd == "GET_COMMAND_BY_ID":
            assert cible == {"id": 26}
            return reponse(json.dumps(self.etapes))
        assert cmd == "EDIT_COMMAND"
        self.editions.append(params)
        if self.execution:
            if cible["type"] == 3:
                self.index[0]["name"] = cible["name"]
            else:
                assert cible == {"type": 4, "id": 26}
                self.index.pop(0)
                self.plans.pop(0)
        if isinstance(self.acquittement, Exception):
            raise self.acquittement
        return self.acquittement


def rez():
    return SavedMap(
        2, "Niveau A", True, [Room(1, "Balcon", 7, hidden=True), Room(4, "Bathroom", 2), Room(5, "Kitchen", 4)]
    )


def hd():
    return NS(
        capability=NS(shortcuts=True),
        status=NS(
            started=False,
            cleangenius_cleaning=False,
            customized_cleaning=False,
        ),
    )


def preparer(h, fonction, i):
    assert fonction == "start_shortcut"
    return r.Action.START_CUSTOM, [{"piid": 1, "value": 25}, {"piid": 10, "value": str(i)}]


def test_vide_448_aucune_action():
    d = Robot()
    d.index = []
    plans = Mock()
    assert r.lire(d, plans, True) == {"raccourcis": []}
    plans.assert_not_called()
    assert d.appels == ["4.48"]
    with pytest.raises(r.ToolError):
        r.modifier(d, "supprimer", 26, "Après dîner", appliquer=True)
    assert d.appels == ["4.48", "4.48"]


@pytest.mark.parametrize("brut", [None, "", "{}", "{", {"error": -1}, '[{"id":26,"name":"!!"}]'])
def test_erreur_lecture_ne_vaut_pas_suppression(brut):
    d = Mock()
    d.get_props.return_value = {"4.48": brut}
    with pytest.raises(r.ToolError):
        r.lire(d, [])
    d.action.assert_not_called()


def test_index_cartes_detail_facultatif_et_profil_special():
    d = Robot()
    d.index.append({"id": 25, "name": nom("Personnalisé"), "state": "0"})
    d.plans.append({"id": 25, "mapId": 4})
    plans = [rez(), SavedMap(4, "Etage B", False, [])]
    charger = Mock(return_value=plans)
    a, b = r.lire(d, charger)["raccourcis"]
    charger.assert_called_once_with()
    assert d.appels == ["4.48", "GET_COMMANDS"]
    assert a == {"id": 26, "nom": "Après dîner", "en_cours": False, "carte": "Niveau A", "carte_id": 2}
    assert b["carte"] == "Etage B" and b["en_cours"]
    d.etapes.append([[-2, 1, 16, 1, 2, -100, 10, 350, 510, 1, 1], [-1, 3, 16, 1, 0, 1]])
    a, b = r.lire(d, plans, True)["raccourcis"]
    assert d.appels.count("GET_COMMAND_BY_ID") == 1
    assert b["etapes"] == [[{"ordre": 1, "type": "profils_personnalises"}]]
    t = a["etapes"][0][0]
    assert (t["piece"], t["humidite"], t["niveau_eau"], t["pression_rouleau"]) == ("Bathroom", 32, 3, 2)
    zone = next(x for x in a["etapes"][1] if x["type"] == "zone")
    assert zone["zone_mm"] == [-100, 10, 350, 510] and zone["ordre"] == 2
    assert any(x["type"] == "tout" for x in a["etapes"][1])
    assert not d.editions


@pytest.mark.parametrize("etapes", [[], [[]], [[[]]], [[[-2, 1, 16, 1, 2]]], [[[4, False, 16, 1, 2]]]])
def test_format_inconnu_aucun_depart(etapes):
    d, prepare = Robot(), Mock()
    d.etapes = etapes
    with pytest.raises(r.ToolError):
        r.depart(d, hd(), rez(), 26, "Après dîner", prepare)
    prepare.assert_not_called()


def test_editions_simulees_par_defaut_aucune_archive_et_nom_identique():
    d, copie = Robot(), Mock()
    a = r.modifier(d, "supprimer", 26, "Après dîner", archiver=copie)
    assert a["simulation"] and "définitive" in a["attention"]
    b = r.modifier(d, "renommer", 26, "Après dîner", "Après le repas")
    assert b["simulation"] and b["nouveau_nom"] == "Après le repas"
    c = r.modifier(d, "renommer", 26, "Après dîner", "Après dîner", True)
    assert c["inchange"] and not c["envoye"]
    copie.assert_not_called()
    assert not d.editions


@pytest.mark.parametrize("action", ["supprimer", "renommer"])
def test_modification_unique_identique_au_pilote_et_relue(action):
    d, copie, controle = Robot(), Mock(return_value="copie.json"), Mock()
    nouveau = "Étage et salon" if action == "renommer" else None
    args = (d, action, 26, "Après dîner", nouveau)
    simulation = r.modifier(*args)
    rep = r.modifier(
        *args, appliquer=True, version=simulation["version"], avant_envoi=controle, archiver=copie
    )
    controle.assert_called_once_with()
    assert rep["envoye"] and rep["acquitte"] and rep["confirme"] and not rep["simulation"]
    assert d.appels[d.appels.index("EDIT_COMMAND"):] == (
        ["EDIT_COMMAND", "4.48", "GET_COMMANDS"] + (["GET_COMMAND_BY_ID"] if nouveau else [])
    )
    h = hd()
    h._property_changed = Mock()
    h.status.shortcuts = {26: Shortcut(id=26, name="Après dîner")}
    h.call_action = Mock(return_value=reponse("0"))
    h.call_shortcut_action = lambda cmd, params: DreameVacuumDevice.call_shortcut_action(h, cmd, params)
    if nouveau:
        DreameVacuumDevice.rename_shortcut(h, 26, nouveau)
        assert rep["relu"]["nom"] == nouveau
        copie.assert_not_called()
    else:
        DreameVacuumDevice.delete_shortcut(h, 26)
        assert rep["relu"] is None and rep["archive"] == "copie.json"
        copie.assert_called_once_with(rep["avant"])
        assert rep["avant"]["parametres"] == d.etapes
    assert len(d.editions) == 1
    h.call_action.assert_called_once_with(r.Action.SHORTCUTS, d.editions[0])


@pytest.mark.parametrize("anomalie", ["carte", "etapes", "reste"])
def test_nom_correct_et_etat_incoherent_ne_suffisent_pas(anomalie):
    d = Robot()
    action = d.action

    def appareil(*args):
        rep = action(*args)
        if d.appels[-1] == "EDIT_COMMAND":
            if anomalie == "etapes":
                d.etapes = []
            else:
                d.plans = [{"id": 26, "mapId": "4"}]
        return rep

    d.action = appareil
    args = (d, "supprimer", 26, "Après dîner") if anomalie == "reste" else (
        d, "renommer", 26, "Après dîner", "Autre"
    )
    version = r.modifier(*args)["version"]
    rep = r.modifier(*args, appliquer=True, version=version, avant_envoi=Mock(), archiver=Mock(return_value="copie"))
    assert rep["envoye"] and not rep["confirme"] and rep["avertissement"]
    assert len(d.editions) == 1


def test_refus_si_liste_ambiguë_nom_obsolete_ou_reserve():
    d = Robot()
    d.index.append({"id": 25, "name": nom("Personnalisé")})
    for args in (
        ("supprimer", 25, "Personnalisé"),
        ("supprimer", 26, "Après dîner"),
        ("renommer", 26, "Après dîner", "PERSONNALISÉ"),
        ("renommer", 26, "Après dîner", "  "),
        ("renommer", 26, "Ancien", "Nouveau"),
        ("creer", 27, "Test"),
        ("supprimer", 26, "Après dîner", "un nom"),
        ("supprimer", 129, "Test"),
    ):
        with pytest.raises(r.ToolError):
            r.modifier(d, *args, appliquer=True)
    d.index[0]["state"] = "1"
    with pytest.raises(r.ToolError, match="en cours"):
        r.modifier(d, "renommer", 26, "Après dîner", "Nouveau", True)
    d.index.append(dict(d.index[0]))
    with pytest.raises(r.ToolError, match="ambigu"):
        r.lire(d, [])
    assert not d.editions


def test_changement_par_application_avant_suppression():
    d = Robot()

    def archiver(fiche):
        d.etapes[0][0][3] = 3
        return "copie.json"

    args = (d, "supprimer", 26, "Après dîner")
    version = r.modifier(*args)["version"]
    with pytest.raises(r.ToolError, match="modifié"):
        r.modifier(*args, appliquer=True, archiver=archiver, avant_envoi=Mock(), version=version)
    assert not d.editions


def test_version_liee_aux_etapes_au_nom_et_a_la_demande():
    d, controle, copie = Robot(), Mock(), Mock()
    args = (d, "renommer", 26, "Après dîner", "Après le repas")
    version = r.modifier(*args)["version"]
    options = {"appliquer": True, "version": version, "avant_envoi": controle, "archiver": copie}
    with pytest.raises(r.ToolError, match="version"):
        r.modifier(d, "supprimer", 26, "Après dîner", **options)
    with pytest.raises(r.ToolError, match="version"):
        r.modifier(*args[:-1], "Autre demande", **options)
    d.etapes[0][0][3] += 1
    with pytest.raises(r.ToolError, match="version"):
        r.modifier(*args, **options)
    controle.assert_not_called()
    copie.assert_not_called()
    assert not d.editions


def test_aucune_suppression_sans_copie_et_controle():
    d = Robot()
    args = (d, "supprimer", 26, "Après dîner")
    version = r.modifier(*args)["version"]
    for copie, controle in (
        (None, Mock()),
        (Mock(return_value=None), Mock()),
        (Mock(), None),
        (Mock(), Mock(side_effect=r.ToolError("Occupé"))),
    ):
        with pytest.raises(r.ToolError):
            r.modifier(*args, appliquer=True, version=version, avant_envoi=controle, archiver=copie)
    assert not d.editions


@pytest.mark.parametrize(
    "acquittement,execution",
    [
        (TimeoutError(), True),
        ({"code": 0}, True),
        ({"code": -1}, False),
        (reponse("0"), False),
        (reponse("1"), False),
    ],
)
def test_perte_reponse_ou_relecture_divergente_aucun_renvoi(acquittement, execution):
    d = Robot()
    d.acquittement, d.execution = acquittement, execution
    args = (d, "renommer", 26, "Après dîner", "Nouveau")
    rep = r.modifier(*args, appliquer=True, version=r.modifier(*args)["version"], avant_envoi=Mock())
    assert rep["confirme"] is execution
    assert rep["acquitte"] is (acquittement == reponse("0"))
    assert "sans répéter" in rep["avertissement"] and len(d.editions) == 1


def test_depart_hors_reseau_avec_les_capacites_et_la_commande_du_pilote():
    d = Robot()
    h = DreameVacuumDevice("simule", "", "", account_type="dreame", device_id="0")
    h.info = DreameVacuumDeviceInfo({"model": "dreame.vacuum.r9547a", "fw_ver": "4.3.9_3955"})
    assert h._protocol.device is None and h._protocol.device_cloud is None
    h.schedule_update = Mock()
    h.reload_shortcuts = Mock()
    h._handle_properties(
        [
            {"did": str(DreameVacuumProperty.SHORTCUTS.value), "code": 0, "value": json.dumps(d.index)},
            {"did": str(DreameVacuumProperty.TASK_STATUS.value), "code": 0, "value": 0},
            {"did": str(DreameVacuumProperty.STATUS.value), "code": 0, "value": 6},
        ]
    )
    assert h.capability.wetness_level and h.capability.cleaning_route
    assert h.capability.mop_pressure and not h.capability.mop_temperature

    def encoder(h, fonction, i):
        h.call_action = Mock(return_value={"code": 0})
        getattr(h, fonction)(i)
        h.call_action.assert_called_once()
        return h.call_action.call_args.args

    cmd, cibles, fiche = r.depart(d, h, rez(), 26, "Après dîner", encoder)
    assert cmd == preparer(h, "start_shortcut", 26)
    assert [p.id for p in cibles] == [4] and fiche["carte"] == "Niveau A"
    assert not d.editions and h._protocol.device is None and h._protocol.device_cloud is None


def test_depart_plusieurs_etapes_zone_et_tout_le_plan():
    d, plan = Robot(), rez()
    d.etapes.extend([[[-2, 1, 21, 1, 2, 20, 10, 50, 40, 0, 1]], [[-1, 2, 16, 1, 2, 1]]])
    zone = Mock(return_value=plan.room(5))
    _, cibles, fiche = r.depart(d, hd(), plan, 26, "Après dîner", preparer, valider_zone=zone)
    assert [p.id for p in cibles] == [4, 5] and len(fiche["etapes"]) == 3
    zone.assert_called_once_with(20, 10, 50, 40)
    assert not d.editions


@pytest.mark.parametrize(
    "ligne",
    [
        [5, 2, 27, 2, 2, 1],
        [1, 2, 21, 2, 2, 1],
        [60, 2, 16, 2, 2, 1],
        [-1, 2, 32, 1, 2, 1],
        [-2, 1, 32, 1, 2, 20, 10, 50, 40, 0, 1],
        [4, 2, 21, 8, 2, 1],
    ],
)
def test_protection_de_toutes_les_etapes(ligne):
    d, plan, prepare = Robot(), rez(), Mock()
    d.etapes.append([ligne])
    with pytest.raises(r.ToolError):
        r.depart(d, hd(), plan, 26, "Après dîner", prepare, valider_zone=lambda *args: plan.room(5))
    prepare.assert_not_called()


def test_plan_incoherent_ou_commande_inattendue():
    d, prepare = Robot(), Mock(return_value=preparer(None, "start_shortcut", 27))
    d.plans[0]["mapId"] = 4
    with pytest.raises(r.ToolError, match="plan actif"):
        r.depart(d, hd(), rez(), 26, "Après dîner", prepare)
    prepare.assert_not_called()
    d.plans[0]["mapId"] = 2
    with pytest.raises(r.ToolError, match="inattendue"):
        r.depart(d, hd(), rez(), 26, "Après dîner", prepare)
    assert not d.editions


@pytest.mark.parametrize("attribut", ["started", "cleangenius_cleaning", "customized_cleaning"])
def test_tache_active_ou_profil_non_verifie(attribut):
    d, h, prepare = Robot(), hd(), Mock()
    setattr(h.status, attribut, True)
    with pytest.raises(r.ToolError):
        r.depart(d, h, rez(), 26, "Après dîner", prepare)
    prepare.assert_not_called()


def test_changement_entre_le_controle_du_rectangle_et_le_depart():
    d, plan, prepare = Robot(), rez(), Mock()
    d.etapes.append([[-2, 1, 21, 1, 2, 20, 10, 50, 40, 0, 1]])

    def zone(*points):
        d.etapes[1][0][7] += 50
        return plan.room(5)

    with pytest.raises(r.ToolError, match="modifiés"):
        r.depart(d, hd(), plan, 26, "Après dîner", prepare, valider_zone=zone)
    prepare.assert_not_called()


def test_depart_personnalise_lit_tous_les_profils_visibles_et_refuse_eau_haute_sur_parquet():
    d, h, plan = Robot(), hd(), rez()
    d.index[0]["id"] = d.plans[0]["id"] = 25
    h.status.customized_cleaning = True
    profils = {
        i: {"mode": 2, "aspiration": 1, "passages": 2, "humidite": 21, "niveau_eau": 2} for i in (4, 5)
    }
    _, pieces, fiche = r.depart(d, h, plan, 25, "Après dîner", preparer, profils=lambda: profils)
    assert [p.id for p in pieces] == [4, 5] and len(fiche["profils_lus"]) == 2
    assert "GET_COMMAND_BY_ID" not in d.appels
    profils[5]["humidite"] = 32
    with pytest.raises(r.ToolError, match="trop humide"):
        r.depart(d, h, plan, 25, "Après dîner", preparer, profils=lambda: profils)
