"""Câblage sans accès à la maison, aux identifiants ou au réseau."""

from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

import serveur as s


@pytest.mark.parametrize(
    "nom,entree",
    [
        ("programmer", {"action": "ajouter", "appliquer": "on"}),
        ("programmer", {"action": "modifier", "identifiant": True}),
        ("reinitialiser_entretien", {"element": "filtre", "remplace": "yes"}),
        (
            "modifier_zone",
            {"carte": "Niveau A", "action": "retirer", "type_zone": "mur", "numero": True},
        ),
        ("modifier_plage", {"fonction": "ne_pas_deranger", "actif": 1}),
        ("regarder", {"appliquer": 1}),
        ("nettoyer", {"carte": "Niveau A", "pieces": ["Atelier"], "appliquer": "True"}),
    ],
)
def test_mcp_pas_de_confirmation_par_conversion(nom, entree):
    outil = s.mcp._tool_manager.get_tool(nom)
    with pytest.raises(ValidationError):
        outil.fn_metadata.validate_arguments(entree)


def test_annotations_de_modification_persistante():
    for nom in (
        "programmer",
        "modifier_raccourci",
        "modifier_zone",
        "reinitialiser_entretien",
    ):
        outil = s.mcp._tool_manager.get_tool(nom)
        assert (
            outil.annotations.destructive_hint and not outil.annotations.read_only_hint
        )
        assert not outil.annotations.idempotent_hint


def test_journal_differe_des_consignes_du_jour():
    etape = {
        "wetness_level": 16,
        "cleaning_times": 3,
        "cleaning_mode": "sweeping_and_mopping",
        "events": [
            {"action": "suction_power_set", "completed": True, "value": "turbo"},
            *[
                {"action": "mop_humidity_adjusted", "completed": True, "value": h}
                for h in (22, 27, 32)
            ],
            {"action": "mop_humidity_adjusted", "completed": False, "value": 15},
        ],
    }
    r = s.lavage.consignes(
        etape, {"mode": 2, "passages": 2, "humidite": 32, "aspiration": 3}
    )
    assert (
        r["au_debut"]["humidite"] == 16
        and r["dernieres_consignes_connues"]["humidite"] == 32
    )
    assert r["ecarts_avec_profil_actuel"] == {
        "passages": {"journal": 3, "aujourdhui": 2}
    }
    assert len(r["modifications"]) == 4


@pytest.mark.parametrize("intensif", [0, 1])
def test_journal_changement_de_mode_et_maximum_distinct_du_niveau(intensif):
    v = [
        {"tp": 1000, "name": [1, 0, 0], "val": [[6, 0, 0, 1, 16, 1, 3], [0], [0]]},
        {"tp": 1100, "name": [1, 2], "val": [[], [1, 19, 1]]},
        {"tp": 1200, "name": [1, 2], "val": [[], [1, 17, intensif]]},
        {"tp": 1300, "name": [1, 2], "val": [[], [0, 19, 2]]},
    ]
    etape = s.signaux.progression(v)["steps"][0]
    bilan = s.lavage.consignes(etape, {"mode": 1, "aspiration": 1})
    assert bilan["au_debut"]["mode"] == "sweeping"
    assert bilan["dernieres_consignes_connues"]["mode"] == "mopping"
    assert bilan["dernieres_consignes_connues"]["aspiration_maximale"] is bool(intensif)
    assert bilan["dernieres_consignes_connues"]["aspiration"] == "standard"
    assert not bilan["ecarts_avec_profil_actuel"]
    assert len(bilan["modifications"]) == 2


def test_conserver_chaque_depart_sans_relier_les_traits():
    carte = SimpleNamespace(
        path=[SimpleNamespace(path_type=SimpleNamespace(value=k)) for k in "LLWLWSLLM"]
    )
    v = s.lavage.troncons(carte)
    assert [p["debut"] for p in v] == [0, 2, 4, 5, 8]
    assert [p["mode"] for p in v] == ["?", "W", "W", "S", "M"]
    assert sum(p["points"] for p in v) == len(carte.path)
    assert s.lavage.troncons(SimpleNamespace(path=None)) == []


@pytest.mark.parametrize(
    "origine,attendu",
    [
        ("SCHEDULED_ACTIVATION", True),
        ("THROUGH_APP", False),
        ("BY_BUTTON", False),
        ("THROUGH_VOICE", False),
        ("OTHER", None),
        (None, None),
    ],
)
def test_origine_declaree(origine, attendu):
    t = SimpleNamespace(
        startup_method=SimpleNamespace(name=origine),
        task_end_type=SimpleNamespace(name="STOP"),
    )
    r = s.lavage.origine(t)
    assert r["programme"] is attendu and r["fin"] == "STOP"


def test_migration_cache_et_relecture_apres_expiration(appareil, monkeypatch):
    from datetime import UTC, datetime

    d, *_ = appareil
    h = SimpleNamespace(
        date=datetime(2026, 12, 1, tzinfo=UTC),
        object_name="test",
        cleaning_time=1,
        cleaned_area=1,
        completed=True,
        blocked_segments=None,
        task_interrupt_reason=None,
    )
    cle = s.hashlib.sha256(b"test").hexdigest()[:16]
    passage = int(h.date.timestamp())
    s.exporter(f"trace-v4-{passage}-{cle}", {"passage": passage, "version": 4})
    lecture = Mock(side_effect=s.CloudError("Expiré"))
    monkeypatch.setattr(s, "lire_couches", lecture)
    monkeypatch.setattr(s.history, "_records", lambda d: [h])
    assert s.get_historique(origines=True)["passages"][0]["origine"] is None
    assert s.trace(d, h)["version"] == 4
    m = SimpleNamespace(
        cleaning_map_data=None,
        path=[],
        obstacles=None,
        laser_obstacles=None,
        cleaned_segments=[],
        saved_map_id=2,
        startup_method=SimpleNamespace(name="SCHEDULED_ACTIVATION"),
    )
    lecture = Mock(return_value=(m, {}))
    monkeypatch.setattr(s, "lire_couches", lecture)
    monkeypatch.setattr(s.signaux, "extraire", lambda *args: {})
    assert s.get_historique(origines=True)["passages"][0]["origine"]["programme"]
    assert s.trace(d, h)["version"] == 5
    lecture.assert_called_once_with(d, h)
    assert len(list(s.BASE.glob("trace-v*.json"))) == 2


@pytest.fixture
def appareil(monkeypatch, tmp_path):
    d = Mock()
    plan = s.maps.SavedMap(
        2, "Niveau A", True, [s.maps.Room(4, "Bathroom", 6, floor_material=2)], version=2
    )
    canal = Mock(return_value=nullcontext(d))
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", canal)
    monkeypatch.setattr(s.maps, "fetch", Mock(return_value=[plan]))
    monkeypatch.setattr(s.settings, "headless", Mock(return_value=object()))
    etat = {
        "charging": "charging",
        "state": "charging",
        "task": "completed",
        "status": "charging",
        "error": "no_error",
    }
    monkeypatch.setattr(
        s.status, "read", Mock(return_value=SimpleNamespace(values=etat))
    )
    monkeypatch.setattr(s.vision, "verifier_libre", Mock())
    return d, plan, canal


@pytest.mark.parametrize(
    "outil,arguments",
    [
        ("nettoyer", {"carte": "Niveau A", "pieces": ["Bibliothèque"]}),
        ("programmer", {"action": "ajouter", "appliquer": True}),
        ("programmer", {"action": "activer", "version": "autre"}),
        ("programmer", {"action": "ajouter", "actif": 1}),
        ("modifier_plage", {"fonction": "ne_pas_deranger", "actif": "on"}),
        ("modifier_carte", {"carte": "Niveau A", "action": "rotation", "angle": True}),
        ("modifier_profil", {"carte": "Niveau A", "piece": "Bibliothèque", "autre": "x"}),
    ],
)
def test_apercu_sans_ordre_injecte(appareil, outil, arguments):
    _, _, canal = appareil
    with pytest.raises(s.ToolError):
        s.get_simulation(outil, arguments)
    canal.assert_not_called()


@pytest.mark.parametrize(
    "nom,module,arguments",
    [
        ("modifier_plage", s.plages, {"fonction": "ne_pas_deranger", "actif": True}),
        (
            "modifier_carte",
            s.cartographie,
            {"carte": "Niveau A", "action": "rotation", "angle": 90},
        ),
    ],
)
def test_apercu_uniquement_en_lecture(appareil, monkeypatch, nom, module, arguments):
    d, _, canal = appareil
    action = Mock(return_value={"version": "v", "envoye": False})
    monkeypatch.setattr(module, "modifier", action)
    rep = s.get_simulation(nom, arguments)
    assert rep == {"outil": nom, "version": "v", "envoye": False, "simulation": True}
    canal.assert_called_once_with(ecriture=False)
    assert action.call_args.kwargs["appliquer"] is False
    assert action.call_args.kwargs["version"] is None
    assert not d.method_calls
    assert s.mcp._tool_manager.get_tool("get_simulation").annotations.read_only_hint


@pytest.mark.parametrize("erreur", [KeyError("6.8"), TypeError(), AttributeError()])
def test_carte_incomplete_ne_bloque_pas_les_autres_reglages(
    appareil, monkeypatch, erreur
):
    hd = SimpleNamespace(
        info=SimpleNamespace(model="dreame.vacuum.r9547a"),
        data={},
        status=SimpleNamespace(floor_direction_cleaning_available=False),
        capability=SimpleNamespace(floor_direction_cleaning=True),
    )
    a = s.settings.Setting(
        "child_lock", "switch", "off", 0, ["off", "on"], "4.27", True
    )
    b = s.settings.Setting(
        "floor_direction_cleaning",
        "switch",
        "off",
        0,
        ["off", "on"],
        "4.50:MaterialDirectionClean",
        True,
    )
    monkeypatch.setattr(s.settings, "read", Mock(return_value=(hd, [a, b])))
    s.maps.fetch.side_effect = erreur
    assert s.get_reglages(nom="child_lock")["child_lock"]["writable"]
    s.maps.fetch.assert_not_called()
    opts = s.get_reglages()
    assert opts["child_lock"]["writable"]
    assert not opts["floor_direction_cleaning"]["writable"]
    s.maps.fetch.assert_called_once()


def test_selection_et_version_du_reglage(appareil, monkeypatch):
    d, _, canal = appareil
    a = s.settings.Setting("child_lock", "switch", "off", 0, None, "4.27", True)
    b = s.settings.Setting("fill_light", "switch", "on", 1, None, "4.28", True)
    monkeypatch.setattr(s.settings, "read", Mock(return_value=(None, [a, b])))
    assert len(s.get_reglages()) == 2
    assert list(s.get_reglages(nom="child_lock")) == ["child_lock"]
    with pytest.raises(s.ToolError):
        s.get_reglages(nom="inconnu")
    ecrire = Mock(return_value=1)
    monkeypatch.setattr(s.reglages, "ecrire", ecrire)
    args = {"nom": "child_lock", "valeur": "on"}
    essai = s.get_simulation("regler", args)
    assert essai["simulation"] and not essai["envoye"]
    canal.assert_called_with(ecriture=False)
    version = essai["version"]
    with pytest.raises(s.ToolError, match="périmée"):
        s.regler("fill_light", "off", appliquer=True, version=version)
    a.value, a.raw = "on", 1
    with pytest.raises(s.ToolError, match="périmée"):
        s.regler(**args, appliquer=True, version=version)
    ecrire.assert_not_called()
    a.value, a.raw = "off", 0
    assert s.regler(**args, appliquer=True, version=version)["envoye"]
    ecrire.assert_called_once_with(d, None, a, "on", None)


def test_changement_de_matiere_juste_avant_depart(appareil):
    d, plan, _ = appareil
    autre = deepcopy(plan)
    autre.room(4).floor_material = 1
    s.maps.fetch.return_value = [autre]
    assert s.lavage.sol(plan, plan.room(4)) == "carrelage"
    assert s.lavage.sol(autre, autre.room(4)) == "parquet"
    with pytest.raises(s.ToolError, match="changé"):
        s.demarrer_menage(d, (0, []), True, active=plan, cibles=plan.rooms)
    assert not d.action.called


@pytest.mark.parametrize(
    "fonction,module,methode,params",
    [
        (s.get_zones, s.zones, "lire", {"carte": "Niveau A"}),
        (s.get_entretien, s.entretien, "lire", {}),
        (s.get_plages, s.plages, "lire", {}),
        (s.get_programmes, s.programmes, "inventaire", {}),
    ],
)
def test_lectures(appareil, monkeypatch, fonction, module, methode, params):
    d, _, canal = appareil
    action = Mock(return_value={"contenu": "lu"})
    monkeypatch.setattr(module, methode, action)
    assert fonction(**params) == action.return_value
    assert action.call_args.args[0] is d
    canal.assert_called_once_with()
    assert not d.method_calls


@pytest.mark.parametrize(
    "fonction,module,methode,params",
    [
        (
            s.reinitialiser_entretien,
            s.entretien,
            "reinitialiser",
            {"element": "filtre", "remplace": True},
        ),
        (
            s.modifier_zone,
            s.zones,
            "modifier",
            {
                "carte": "Niveau A",
                "action": "convertir",
                "type_zone": "interdit",
                "numero": 1,
            },
        ),
        (
            s.modifier_plage,
            s.plages,
            "modifier",
            {"fonction": "ne_pas_deranger", "actif": False},
        ),
        (
            s.modifier_profil,
            s.profils,
            "modifier",
            {"carte": "Niveau A", "piece": "salle de bain", "humidite": 32},
        ),
        (
            s.programmer,
            s.programmes,
            "proposer",
            {"action": "activer", "identifiant": 3},
        ),
    ],
)
def test_commandes_en_deux_temps(
    appareil, monkeypatch, fonction, module, methode, params
):
    d, _, canal = appareil
    action = Mock(return_value={"version": "étape"})
    monkeypatch.setattr(module, methode, action)
    assert fonction(**params) == action.return_value
    assert action.call_args.kwargs["appliquer"] is False
    canal.assert_called_once_with(ecriture=False)
    assert fonction(**params, version="étape", appliquer=True) == action.return_value
    canal.assert_called_with(ecriture=True)
    kw = action.call_args.kwargs
    assert kw["appliquer"] is True and kw["version"] == "étape"
    kw["avant_envoi"]()
    s.vision.verifier_libre.assert_called_once_with(d)
    chemin = s.Path(kw["archiver"]({"avant": [1, 2]}))
    assert chemin.parent == s.BASE and s.json.loads(chemin.read_bytes()) == {
        "avant": [1, 2]
    }
    assert not d.method_calls
