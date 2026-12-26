"""Tests sans réseau. Valeurs reproduites d’après la lecture filtrée du R9547A."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from dreame.device import DreameVacuumDevice
from dreame.types import DreameVacuumProperty as P
from dreame.types import DreameVacuumPropertyMapping

import plages as p


class Robot:
    model = "dreame.vacuum.r9547a"

    def __init__(self):
        self.props = {
            "8.1": "Europe/Zurich",
            "5.4": '[{"id":0,"en":false,"st":"22:00","et":"08:00","wk":127,"ss":0}]',
            "3.3": '{"enable":false,"startTime":"22:00","endTime":"08:00"}',
        }
        self.lectures = []
        self.envois = []
        self.ack = [{"code": 0}]
        self.executer = True

    def get_props(self, cles):
        self.lectures.append([str(cle) for cle in cles])
        return {str(cle): self.props.get(str(cle)) for cle in cles}

    def set_props(self, valeurs):
        self.envois.append(valeurs)
        if self.executer:
            self.props.update({str(k): v for k, v in valeurs.items()})
        if isinstance(self.ack, Exception):
            raise self.ack
        return self.ack


def appliquer(d, fonction, **params):
    rep = p.modifier(d, fonction, **params)
    return p.modifier(
        d, fonction, **params, version=rep["version"], appliquer=True,
        avant_envoi=Mock(), archiver=Mock(return_value="copie.json"),
    )


def test_lecture_groupée_et_proprietes_du_pilote():
    d = Robot()
    plage = {"actif": False, "debut": "22:00", "fin": "08:00"}
    assert p.lire(d) == {
        "fuseau": "Europe/Zurich",
        p.DND: [dict(plage, identifiant=0, masque_jours=127, tous_les_jours=True)],
        p.CHARGE: plage,
    }
    assert d.lectures == [["8.1", "5.4", "3.3"]] and not d.envois
    for cle, prop in [(p.DND, P.DND_TASK), (p.CHARGE, P.OFF_PEAK_CHARGING)]:
        assert p.PROPRIETES[cle] == p.PropKey(**DreameVacuumPropertyMapping[prop])


def test_lecture_groupee_et_proprietes_du_pilote():
    """Un retour de charge manquant ne fait pas perdre la plage de silence active."""
    d = Robot()
    d.props["5.4"] = '[{"id":2,"en":true,"st":"23:15","et":"07:30","wk":127,"ss":0}]'
    d.props.pop("3.3")
    avant = d.props.copy()
    bilan = p.lire(d)
    assert bilan[p.DND] == [
        {"identifiant": 2, "actif": True, "debut": "23:15", "fin": "07:30", "masque_jours": 127, "tous_les_jours": True}
    ]
    assert bilan[p.CHARGE] is None and set(bilan["erreurs"]) == {p.CHARGE}
    assert d.lectures == [["8.1", "5.4", "3.3"]] and not d.envois
    assert d.props == avant


@pytest.mark.parametrize("fonction", [p.CHARGE, p.DND])
def test_simulation_sans_effet_puis_ordre_identique_au_pilote(fonction):
    d, controle, archive = Robot(), Mock(), Mock(return_value="plage.json")
    params = {"actif": True, "debut": "23:30", "fin": "00:01", "avant_envoi": controle, "archiver": archive}
    sim = p.modifier(d, fonction, **params)
    assert sim["simulation"] and sim["modification"] and not sim["envoye"]
    assert not d.envois and not controle.called and not archive.called
    assert sim["avant"]["actif"] is False and sim["apres"]["actif"] is True
    source = p.PROPRIETES[fonction]
    avant = d.props[str(source)]
    # Comparer au vrai setter, isolé de tout protocole, minuterie ou appareil.
    local = SimpleNamespace(
        status=SimpleNamespace(), get_property=lambda prop: avant,
        set_property=lambda prop, valeur: valeur,
    )
    if fonction == p.DND:
        DreameVacuumDevice._dnd_task_changed(local)
        attendu = DreameVacuumDevice.set_dnd_tasks(local, True, "23:30", "00:01")
    else:
        attendu = DreameVacuumDevice.set_off_peak_charging_config(local, True, "23:30", "00:01")
    rep = p.modifier(d, fonction, **params, appliquer=True, version=sim["version"])
    assert rep["envoye"] and rep["confirme"] and rep["acquitte"] and not rep["simulation"]
    assert rep["archive"] == "plage.json"
    controle.assert_called_once_with()
    archive.assert_called_once_with({
        "fonction": fonction, "avant": avant, "apres": attendu,
        "fuseau": "Europe/Zurich", "version": sim["version"],
    })
    assert d.envois == [{source: attendu}]
    assert d.lectures == [["8.1", str(source)]] * 4  # simulation puis lecture, contrôle et confirmation


def test_une_plage_parmi_plusieurs_preserve_ordre_masques_options_et_types():
    d = Robot()
    a = {"id": 8, "en": 1, "st": "20:30", "et": "03:45", "wk": 31, "ss": -1, "extra": "x y"}
    b = {"id": 0, "en": 0, "st": "06:00", "et": "07:10", "wk": 64, "ss": 1, "extra": {"k": [1]}}
    d.props["5.4"] = json.dumps([a, b])
    for identifiant in [None, 3, False, "0"]:
        with pytest.raises(p.ToolError):
            p.modifier(d, p.DND, identifiant=identifiant, actif=True)
    rep = appliquer(d, p.DND, identifiant=0, actif=True, fin="09:15")
    assert rep["confirme"]
    assert rep["apres"] == {
        "identifiant": 0, "actif": True, "debut": "06:00", "fin": "09:15",
        "masque_jours": 64, "tous_les_jours": False,
    }
    assert d.props["5.4"] == json.dumps([a, dict(b, en=1, et="09:15")], separators=(",", ":"))


def test_charge_desactivee_conserve_activation_et_champs_inconnus():
    d = Robot()
    donnees = dict(json.loads(d.props["3.3"]), option={"champ": "à conserver"})
    d.props["3.3"] = json.dumps(donnees)
    rep = appliquer(d, p.CHARGE, debut="00:00")
    assert rep["confirme"] and not rep["apres"]["actif"]
    assert json.loads(d.props["3.3"]) == dict(donnees, startTime="00:00")
    assert len(d.envois) == 1


def test_archive_original_exact_et_champ_decimal_conserve():
    d = Robot()
    brut = '{ "enable": false, "startTime": "22:00", "endTime": "08:00", "extra": 1.25 }'
    d.props["3.3"] = brut
    version = p.modifier(d, p.CHARGE, actif=True)["version"]
    archiver = Mock(return_value="copie")
    p.modifier(d, p.CHARGE, actif=True, appliquer=True, version=version, avant_envoi=Mock(), archiver=archiver)
    assert archiver.call_args.args[0]["avant"] == brut
    assert json.loads(d.props["3.3"])["extra"] == 1.25


@pytest.mark.parametrize("valeur", [
    "[]", '{"enable":1,"startTime":"22:00","endTime":"08:00"}',
    '{"enable":false,"startTime":"22:00","endTime":"08:00","extra":1.25000000000000001}',
])
def test_charge_inconnue_ou_perte_de_precision_refusee(valeur):
    d = Robot()
    d.props["3.3"] = valeur
    lu = p.lire(d)
    assert lu[p.CHARGE] is None and lu[p.DND][0]["identifiant"] == 0
    with pytest.raises(p.ToolError):
        p.modifier(d, p.CHARGE, debut="20:10")
    assert not d.envois


@pytest.mark.parametrize("parametres", [
    {}, {"actif": 1}, {"actif": "false"}, {"actif": True, "appliquer": 1},
    {"debut": "08:00"}, {"fin": "22:00"}, {"debut": "8:30"}, {"debut": "00:60"},
    {"fin": "24:00"}, {"fin": "09:00\n"}, {"fin": 600},
])
def test_entrees_refusees(parametres):
    d = Robot()
    with pytest.raises(p.ToolError):
        p.modifier(d, p.DND, **parametres)
    assert not d.envois


@pytest.mark.parametrize("valeur", [
    None, {"error": -1}, "", "{}", "null", "[null]", "NaN", "{", "[{}]",
    '[{"id":0,"en":false,"st":"22:00","et":"08:00","wk":127,"ss":0,"id":2}]',
    '[{"id":0,"en":false,"st":"22:00","et":"08:00","wk":127,"ss":0,"x":NaN}]',
])
def test_format_inconnu_ne_masque_pas_la_charge(valeur):
    d = Robot()
    d.props["5.4"] = valeur
    rep = p.lire(d)
    assert rep[p.DND] is None and p.DND in rep["erreurs"]
    assert rep[p.CHARGE]["debut"] == "22:00"
    with pytest.raises(p.ToolError):
        p.modifier(d, p.DND, actif=True)
    assert not d.envois


@pytest.mark.parametrize("champ,valeur", [
    ("wk", 0), ("wk", 128), ("ss", -2), ("en", 2), ("id", False), ("id", -1),
    ("st", "22:10:30"), ("et", None),
])
def test_ligne_dnd_inconnue(champ, valeur):
    d = Robot()
    original = json.loads(d.props["5.4"])[0]
    d.props["5.4"] = json.dumps([{**original, champ: valeur}])
    with pytest.raises(p.ToolError):
        p.modifier(d, p.DND, actif=True)


def test_aucune_creation_ni_cible_ambigue():
    d = Robot()
    with pytest.raises(p.ToolError):
        p.modifier(d, p.CHARGE, identifiant=0, actif=True)
    with pytest.raises(p.ToolError):
        p.modifier(d, "autre", actif=True)
    d.props["5.4"] = json.dumps(json.loads(d.props["5.4"]) * 2)
    with pytest.raises(p.ToolError):
        p.modifier(d, p.DND, identifiant=0, actif=True)
    d.props["5.4"] = "[]"
    assert p.lire(d)[p.DND] == []
    with pytest.raises(p.ToolError):
        p.modifier(d, p.DND, actif=True)
    assert not d.envois


def test_pas_decriture_si_inchange():
    d = Robot()
    resultat = p.modifier(d, p.DND, actif=False, appliquer=True)
    assert not resultat["modification"] and not resultat["envoye"] and not d.envois


def test_version_liee_a_la_demande_a_la_plage_entiere_et_au_fuseau():
    d = Robot()
    version = p.modifier(d, p.DND, actif=True)["version"]
    options = {"appliquer": True, "avant_envoi": Mock(), "archiver": Mock(return_value="copie")}
    with pytest.raises(p.ToolError):
        p.modifier(d, p.DND, actif=True, **options)
    with pytest.raises(p.ToolError):
        p.modifier(d, p.DND, actif=True, debut="23:00", version=version, **options)
    d.props["8.1"] = "Europe/London"
    with pytest.raises(p.ToolError):
        p.modifier(d, p.DND, actif=True, version=version, **options)
    d.props["8.1"] = "Europe/Zurich"
    d.props["5.4"] = d.props["5.4"].replace('"ss":0', '"ss":-1')
    with pytest.raises(p.ToolError):
        p.modifier(d, p.DND, actif=True, version=version, **options)
    assert not d.envois and not options["avant_envoi"].called and not options["archiver"].called


def test_controles_et_concurrence_avant_envoi():
    d = Robot()
    version = p.modifier(d, p.DND, actif=True)["version"]
    params = {"actif": True, "appliquer": True, "version": version}
    with pytest.raises(p.ToolError):
        p.modifier(d, p.DND, **params)
    with pytest.raises(p.ToolError, match="occupé"):
        p.modifier(d, p.DND, **params, avant_envoi=Mock(side_effect=p.ToolError("occupé")), archiver=Mock())
    with pytest.raises(p.ToolError, match="Copie"):
        p.modifier(d, p.DND, **params, avant_envoi=Mock(), archiver=Mock(return_value=None))

    def archiver(etat):
        d.props["5.4"] = d.props["5.4"].replace("false", "0")
        return "copie"

    with pytest.raises(p.ToolError, match="modifié"):
        p.modifier(d, p.DND, **params, avant_envoi=Mock(), archiver=archiver)
    assert not d.envois


@pytest.mark.parametrize("ack,execution,acquitte", [
    (TimeoutError(), True, False), (TimeoutError(), False, False), (None, False, False),
    ([{"code": -1}], False, False), ([{"code": False}], True, False), ([{"code": 0}], False, True),
])
def test_reponse_perdue_ou_refus_relecture_uniquement(ack, execution, acquitte):
    d = Robot()
    d.ack, d.executer = ack, execution
    rep = appliquer(d, p.CHARGE, actif=True)
    assert rep["acquitte"] is acquitte and rep["confirme"] is execution
    assert rep["envoye"] and rep["avertissement"] and len(d.envois) == 1
    assert len(d.lectures) == 4


@pytest.mark.parametrize(
    "nouveau", [None, '{"enable":true,"startTime":"21:00","endTime":"08:00"}'],
)
def test_relecture_perdue_ou_changement_hors_cible(nouveau):
    d = Robot()
    ecrire = d.set_props

    def changer(valeurs):
        ack = ecrire(valeurs)
        d.props["3.3"] = nouveau
        return ack

    d.set_props = changer
    rep = appliquer(d, p.CHARGE, actif=True)
    assert rep["acquitte"] and not rep["confirme"] and len(d.envois) == 1


def test_fuseau_ou_modele_non_confirme():
    d = Robot()
    d.props["8.1"] = {"error": -1}
    with pytest.raises(p.ToolError, match="Fuseau"):
        p.modifier(d, p.CHARGE, actif=True)
    d.model = "autre"
    with pytest.raises(p.ToolError, match="modèle"):
        p.modifier(d, p.CHARGE, actif=True)
    assert not d.envois
