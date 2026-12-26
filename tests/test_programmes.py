"""Aucun accès Dreame. Le double simule 8.2 et conserve l'ordre exact des opérations."""

from unittest.mock import Mock

import pytest
from dreame_cli import maps, schedule
from dreame_cli.mcp_server import ToolError

import programmes as p

PLANS = [
    maps.SavedMap(
        2,
        "Niveau A",
        True,
        [
            maps.Room(6, "Atelier", 0),
            maps.Room(2, "Living Room", 1),
            maps.Room(4, "Bathroom", 6),
            maps.Room(1, "Balcony", 7, hidden=True),
        ],
    ),
    maps.SavedMap(4, "Etage B", False, [maps.Room(2, "Salle de bain d'en haut", 6)]),
]
PROFILS = {
    6: {"passages": 2, "aspiration": 3, "humidite": 32, "mode": 2},
    2: {"passages": 2, "aspiration": 2, "humidite": 21, "mode": 2},
    4: {"passages": 2, "aspiration": 2, "humidite": 32, "mode": 2},
}
AJOUT = {
    "carte": "Niveau A",
    "heure": "7:30",
    "jours": ["mardi", "samedi"],
    "pieces": ["atelier", "salle de bain"],
}
MODELE = "dreame.vacuum.r9547a"


class Robot:
    model = MODELE

    def __init__(self, raw=""):
        self.raw, self.fuseau, self.envois = raw, "Europe/Zurich", []

    def get_props(self, keys):
        return {"8.2": self.raw, "8.1": self.fuseau, "8.4": 0}

    def set_props(self, props):
        self.envois.append(("écriture", props))
        self.raw = props[p.HORAIRES]
        return [{"code": 0}]

    def action(self, siid, aiid, params):
        self.envois.append((siid, aiid, params))
        i = params[0]["value"]
        self.raw = ";".join(t for t in self.raw.split(";") if t.split("-")[0] != i)
        return {"code": 0}


def proposer(d, action="ajouter", **kw):
    kw.setdefault("avant_envoi", lambda: None)
    kw.setdefault("archiver", lambda _: "copie-locale")
    kw.setdefault("relire_plans", lambda: PLANS)
    kw.setdefault("profils", lambda plan: PROFILS)
    return p.proposer(d, PLANS, action, **kw)


def appliquer(d, action="ajouter", **kw):
    simulation = proposer(d, action, **kw)
    assert simulation["simulation"] and not simulation["envoye"]
    return proposer(d, action, **kw, version=simulation["version"], appliquer=True)


def test_vide_verifie_fuseau_decodage_ajout_modification_et_suppression():
    d = Robot()
    assert p.inventaire(d, PLANS)["programmes"] == []
    s = appliquer(d, **AJOUT)
    assert s["acquitte"] and s["confirme"] and not s["apres"]["enabled"]
    assert s["apres"]["time"] == "07:30" and s["apres"]["repeats"] == "0010001"
    assert [(r["room_id"], r["passes"], r["wetness"]) for r in s["apres"]["rooms"]] == [
        (6, 2, 32),
        (4, 2, 32),
    ]
    assert s["fuseau"] == "Europe/Zurich"
    assert appliquer(d, "activer", identifiant=1)["apres"]["enabled"]
    assert appliquer(d, "desactiver", identifiant=1)["apres"]["status"] == "0"
    assert (
        appliquer(d, "modifier", identifiant=1, jours="tous les jours", heure="20:45")[
            "apres"
        ]["repeats"]
        == "1111111"
    )
    assert appliquer(d, "supprimer", identifiant=1)["confirme"] and d.raw == ""
    assert d.envois[-1] == (8, 1, [{"piid": 3, "value": "1"}])
    assert len(d.envois) == 5


def test_conservation_stricte_de_la_liste_et_des_champs_non_modifies():
    code = schedule.RoomSetting(6, 1, 1, 3, 2, 1, 29).pack()
    d = Robot(f"8-0-11:00-10001-1-2-0-0-{code};13-2-09:34-110-1-2-0-0-{code}")
    brut = d.raw
    appliquer(d, "modifier", identifiant=13, heure="10:45")
    assert d.raw == brut.replace("09:34", "10:45")
    avant = d.raw.split(";")[0]
    s = appliquer(
        d, "modifier", identifiant=13, pieces=[{"piece": "atelier", "passages": 2}]
    )
    assert d.raw.split(";")[0] == avant
    r = s["apres"]["rooms"][0]
    assert r["passes"] == 2 and r["unk_b3lo"] == 1 and r["wetness"] == 29


def test_priorite_etage_et_parametres_explicites():
    d = Robot()
    cas = {
        **AJOUT,
        "carte": "Etage B",
        "pieces": [
            {
                "piece": "2",
                "mode": "lavage",
                "aspiration": "forte",
                "passages": 3,
                "humidite": 32,
            }
        ],
    }
    s = proposer(d, **cas, actif=True)
    assert (
        s["apres"]["map_name"] == "Etage B"
        and s["apres"]["rooms"][0]["name"] == "Salle de bain d'en haut"
    )
    assert s["avertissements"] and not d.envois
    with pytest.raises(ToolError):
        proposer(d, **{**cas, "carte": "Niveau A"})


@pytest.mark.parametrize(
    "maj",
    [
        {"heure": "27:85"},
        {"heure": "00:61"},
        {"heure": "12:2"},
        {"jours": "127"},
        {"jours": []},
        {"pieces": ["Balcony"]},
        {"pieces": ["2", "salon"]},
        {"pieces": []},
        {"pieces": ["inconnue"]},
        {"pieces": [{"piece": "atelier", "passages": 4}]},
        {"pieces": [{"piece": "atelier", "humidite": False}]},
        {"pieces": [{"piece": "atelier", "aspiration": 8}]},
        {"pieces": [{"piece": "atelier", "humidite": 33}]},
        {"pieces": [{"piece": "salon", "humidite": 27}]},
        {"pieces": [{"piece": "salon", "ordre": 0}]},
        {"carte": "absente"},
        {"carte": "Etage B", "pieces": ["2"]},
        {"identifiant": 1},
    ],
)
def test_refus_sans_effet(maj):
    d = Robot()
    with pytest.raises(ToolError):
        proposer(d, **(AJOUT | maj))
    assert d.envois == []


@pytest.mark.parametrize("brut", [None, {}, {"error": -1}, False])
def test_erreur_non_assimilee_a_vide(brut):
    with pytest.raises(ToolError):
        p.inventaire(Robot(brut), PLANS)


@pytest.mark.parametrize(
    "mauvais",
    [
        "inconnu",
        "2-0-11:22-127-1-2-0-0-0",
        "2-0-27:85-1-1-2-0-0-0",
        "2-0-08:30-11-1-2-0-0-0-99",
    ],
)
def test_lire_les_autres_sans_ecraser_une_entree_inconnue(mauvais):
    d = Robot("1-2-08:00-1000001-1-99-0-0-0;" + mauvais)
    v = p.inventaire(d, PLANS)
    assert (
        v["programmes"][0]["map_name"] is None
        and v["erreurs"]
        and not v["liste_modifiable"]
    )
    with pytest.raises(ToolError):
        proposer(d, "supprimer", identifiant=1)
    assert not d.envois


def test_liste_ambigue_et_jour_ponctuel():
    t = "1-3-10:12-0000000-0-2-0-0-0"
    d = Robot(t + ";" + t)
    v = p.inventaire(d, PLANS)
    assert not v["liste_modifiable"] and v["ids_ambigus"] == [1]
    assert v["programmes"][0]["once"] and v["programmes"][0]["invalide"]
    with pytest.raises(ToolError):
        proposer(Robot(t), "activer", identifiant=1)
    with pytest.raises(ToolError):
        proposer(Robot(t), "desactiver", identifiant=1)


def test_modifier_un_horaire_sans_profil_direct_disponible():
    d = Robot()
    appliquer(d, **AJOUT)
    profils = Mock(side_effect=AssertionError("Lecture non nécessaire"))
    v = appliquer(
        d,
        "modifier",
        identifiant=1,
        pieces=[{"piece": "atelier", "passages": 3}, "salle de bain"],
        profils=profils,
    )
    assert v["apres"]["rooms"][0]["passes"] == 3
    profils.assert_not_called()


def test_ajustement_preserve_les_pieces_absentes_et_leur_ordre():
    d = Robot()
    appliquer(d, **AJOUT)
    blocs = d.raw.split("-")[-1].split(",")
    d.raw = d.raw.replace(blocs[0], "00" + blocs[0])
    avant = d.raw
    rep = appliquer(
        d,
        "modifier",
        identifiant=1,
        ajustements=[{"piece": "salle de bain", "passages": 3}],
    )
    assert [(r["room_id"], r["passes"]) for r in rep["apres"]["rooms"]] == [
        (6, 2),
        (4, 3),
    ]
    assert d.raw.split(",")[0] == avant.split(",")[0]
    assert rep["confirme"]
    for q in (
        [],
        ["salle de bain"],
        [{"piece": "2", "passages": 1}],
        [{"piece": "4"}],
        [{"piece": "4", "passages": 1}, {"piece": "salle de bain", "humidite": 10}],
    ):
        with pytest.raises(ToolError):
            proposer(d, "modifier", identifiant=1, ajustements=q)
    with pytest.raises(ToolError):
        proposer(
            d,
            "modifier",
            identifiant=1,
            ajustements=[{"piece": "4", "passages": 1}],
            pieces=["atelier"],
        )
    assert len(d.envois) == 2


def test_format_global_inconnu_consultable_et_desactivable():
    d = Robot("1-1-10:12-0111110-1-2-128-9999-0")
    assert p.inventaire(d, PLANS)["programmes"][0]["enabled"]
    with pytest.raises(ToolError, match="globaux"):
        proposer(d, "modifier", identifiant=1, heure="11:12")
    assert appliquer(d, "desactiver", identifiant=1)["confirme"]
    with pytest.raises(ToolError, match="globaux"):
        proposer(d, "activer", identifiant=1)
    assert len(d.envois) == 1


def test_version_changement_profil_ou_horaire_et_demande_alteree():
    d = Robot()
    s = proposer(d, **AJOUT)
    for changement in (
        {"heure": "12:18"},
        {"actif": True},
        {"profils": lambda plan: {**PROFILS, 6: {**PROFILS[6], "humidite": 31}}},
    ):
        with pytest.raises(ToolError, match="périmée"):
            proposer(d, **(AJOUT | changement), appliquer=True, version=s["version"])
    d.raw = "2-0-09:00-1000001-1-2-0-0-0"
    with pytest.raises(ToolError, match="périmée"):
        proposer(d, **AJOUT, appliquer=True, version=s["version"])
    assert not d.envois


def test_application_modifie_avant_envoi_ou_version_absente():
    d = Robot()
    with pytest.raises(ToolError):
        proposer(d, **AJOUT, appliquer=True)
    with pytest.raises(ToolError, match="changé"):
        appliquer(
            d,
            **AJOUT,
            avant_envoi=lambda: setattr(d, "raw", "2-0-09:00-1000001-1-2-0-0-0"),
        )
    assert not d.envois


def test_archivage_requis_et_indisponibilite_robot():
    d = Robot()

    def non():
        raise ToolError("occupé")

    for arguments in (
        {"archiver": None},
        {"archiver": lambda _: None},
        {"avant_envoi": non},
        {"avant_envoi": None},
    ):
        with pytest.raises(ToolError):
            appliquer(d, **AJOUT, **arguments)
    assert not d.envois


def test_changement_materiau_et_reduction_de_la_quantite_eau():
    from copy import deepcopy

    avant = deepcopy(PLANS)
    avant[0].room(6).floor_material = 2
    apres = deepcopy(avant)
    apres[0].room(6).floor_material = 1
    assert p.version_liste("", "Europe/Zurich", avant) != p.version_liste(
        "", "Europe/Zurich", apres
    )
    with pytest.raises(ToolError, match="Eau haute"):
        p.proposer(Robot(), apres, "ajouter", profils=lambda _: PROFILS, **AJOUT)


def test_acquittement_perdu_lecture_confirme_sans_double_envoi():
    d = Robot()

    def ecrire(props):
        Robot.set_props(d, props)
        raise OSError("connexion terminée")

    d.set_props = ecrire
    s = appliquer(d, **AJOUT)
    assert s["confirme"] and not s["acquitte"] and len(d.envois) == 1


def test_accuse_sans_effet_pas_de_repetition(monkeypatch):
    d = Robot()
    d.set_props = Mock(return_value=[{"code": 0}])
    monkeypatch.setattr(schedule, "_confirm", lambda d, a: None)
    with pytest.raises(ToolError, match="Ne pas renvoyer"):
        appliquer(d, **AJOUT)
    assert d.set_props.call_count == 1


def test_heure_et_liste_sont_distinctes():
    d = Robot()
    appliquer(d, **AJOUT, actif=True)
    s = proposer(d, **AJOUT, actif=True)
    assert s["apres"]["id"] == 2 and s["avertissements"]
    assert len(d.envois) == 1


def test_relecture_apres_suppression_avec_deux_taches():
    d = Robot()
    appliquer(d, **AJOUT)
    appliquer(d, **AJOUT)
    garder = d.raw.split(";")[1]
    reponse = appliquer(d, "supprimer", identifiant=1)
    assert (
        reponse["apres"] is None
        and d.raw == garder
        and reponse["autres_preserves"] == 1
    )
