"""Plan de démonstration avec l'éditeur et le décodeur réels. Aucun accès réseau."""

import json
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from dreame.types import MapData, Segment
from dreame_cli import maps

import profils as p


@pytest.fixture
def rez(monkeypatch):
    m = MapData()
    m.map_id, m.saved_map_id, m.saved_map_status, m.version = 33, 2, 2, 2
    m.timestamp_ms = 500
    m.new_map = m.empty_map = m.temporary_map = False
    m.hidden_segments = [1]
    m.cleanset = {
        "2": [2, 21, 2, 2, 2, 1, 0, 2, 0],
        "3": [3, 21, 1, 3, 2, 1, 0, 2, 0],
        "4": [2, 32, 2, 4, 2, 1, 0, 2, 0],
        "5": [2, 21, 2, 1, 2, 1, 0, 2, 0],
        "6": [3, 32, 2, 5, 2, 1, 0, 2, 0],
    }
    m.cleaning_sequence = {k: v[3] for k, v in m.cleanset.items()}
    noms = ["Balcony", "Living Room", "Bibliothèque", "Bathroom", "Kitchen", "Atelier"]
    active = maps.SavedMap(
        2, "Niveau A", True, [maps.Room(i, nom, 0, hidden=i == 1) for i, nom in enumerate(noms, 1)], version=2
    )
    m.segments = {}
    for r in reversed(active.rooms):
        z = Segment(r.id)
        z.name, z.visibility = r.name, not r.hidden
        if r.id in (3, 6):
            z.custom_name = r.name
        m.segments[r.id] = z
    hd = NS(
        capability=NS(
            map=False, customized_cleaning=True, custom_cleaning_mode=True, cleaning_route=True,
            segment_slow_clean_route=True, segment_mopping_settings=True, cleaning_route_v2=False,
            wetness_level=True, mop_clean_frequency=False, cleaning_sequence_v2=True,
            mop_temperature=False, mop_pressure=True, auto_change_mop=False, self_wash_base=True,
        ),
        status=NS(
            customized_cleaning=True, cleangenius_cleaning=False,
            segment_cleaning_route_list={"standard": 1, "intensive": 2, "deep": 3},
            segment_cleaning_mode_list={"sweeping": 0, "mopping": 1, "sweeping_and_mopping": 2},
        ),
    )
    lire = Mock(return_value=m)
    dates = Mock(side_effect=[{"updateDate": n} for n in (1, 2, 2, 3, 4)])
    monkeypatch.setattr(maps, "live_map", lire)
    monkeypatch.setattr(maps, "_cached_live_object", dates)
    monkeypatch.setattr(
        p.DreameMapVacuumMapEditor, "refresh_map", lambda *a, **kw: pytest.fail("Ordonnanceur interdit")
    )
    d = object()
    gardes = {"avant_envoi": Mock(), "envoyer": Mock(), "archiver": Mock(return_value="copie.json")}

    def editer(piece=6, **kw):
        return p.modifier(d, hd, active, active.room(piece), **(gardes | kw))

    return NS(
        d=d, hd=hd, m=m, active=active, editer=editer, lire=lire, dates=dates,
        **gardes,
    )


def test_simuler_sans_ordre_ni_creation_balcon(rez):
    avant = deepcopy(rez.m.cleanset)
    r = rez.editer(mode=1, passages=3, trajet=3, humidite=28, pression_rouleau=0)
    assert r["simulation"] and not r["envoye"] and not r["confirme"]
    assert r["modifications"] == {"mode": 1, "passages": 3, "trajet": 3, "humidite": 28, "pression_rouleau": 0}
    assert r["apres"]["aspiration"] == 3 and r["apres"]["niveau_eau"] == 3
    assert rez.m.cleanset == avant and "1" not in rez.m.cleanset
    assert rez.m.segments[6].wetness_level is None
    rez.lire.assert_called_once_with(rez.d)
    for action in (rez.dates, rez.avant_envoi, rez.envoyer, rez.archiver):
        action.assert_not_called()


@pytest.mark.parametrize("humidite,palier", [(1, 1), (5, 1), (6, 2), (26, 2), (27, 3), (32, 3)])
def test_paliers_du_pilote_et_carrelage(rez, humidite, palier):
    assert rez.editer(piece=4, humidite=humidite)["apres"]["niveau_eau"] == palier
    if palier == 3:
        with pytest.raises(p.ToolError, match="parquet"):
            rez.editer(piece=5, humidite=humidite)
    else:
        assert rez.editer(piece=5, humidite=humidite)["apres"]["niveau_eau"] == palier


def test_piece_non_confirmee_et_autre_sol_mouille(rez):
    rez.active.room(6).name = rez.m.segments[6].custom_name = "Bibliothèque"
    with pytest.raises(p.ToolError, match="parquet"):
        rez.editer(humidite=30)
    with pytest.raises(p.ToolError, match="parquet"):
        rez.editer(piece=4, aspiration=3)
    assert rez.editer(humidite=22)["sol"] == "inconnu"


@pytest.mark.parametrize("demande", [
    {}, {"piece": 1, "mode": 1}, {"passages": True}, {"passages": 0}, {"passages": 4},
    {"humidite": 0}, {"humidite": 33}, {"humidite": 5.0}, {"humidite": "10"},
    {"aspiration": -1}, {"aspiration": 4}, {"mode": 3}, {"trajet": 4, "mode": 1},
    {"pression_rouleau": 1}, {"mode": 1, "aspiration": 1}, {"mode": 0, "humidite": 5},
    {"mode": 0, "pression_rouleau": 0}, {"trajet": 2}, {"mode": True},
])
def test_parametres_refuses(rez, demande):
    with pytest.raises(p.ToolError):
        rez.editer(**demande)
    rez.envoyer.assert_not_called()


@pytest.mark.parametrize("changer", [
    lambda x: setattr(x.active, "current", False),
    lambda x: setattr(x.m, "saved_map_id", 4),
    lambda x: setattr(x.m, "temporary_map", True),
    lambda x: setattr(x.m, "empty_map", True),
    lambda x: setattr(x.m, "new_map", True),
    lambda x: setattr(x.m, "version", 1),
    lambda x: setattr(x.m.segments[5], "name", "Bibliothèque"),
    lambda x: setattr(x.m.segments[5], "visibility", False),
    lambda x: x.m.cleanset.pop("5"),
    lambda x: x.m.cleanset.update({"1": x.m.cleanset["5"].copy()}),
    lambda x: x.m.cleanset["5"].pop(),
    lambda x: x.m.cleanset["5"].__setitem__(1, True),
    lambda x: x.m.cleanset["5"].__setitem__(5, 33),
    lambda x: x.m.cleanset["5"].__setitem__(6, 1),
    lambda x: x.m.cleanset["5"].__setitem__(7, 1),
    lambda x: x.m.cleanset["5"].__setitem__(8, 1),
    lambda x: x.m.cleaning_sequence.update({"5": True}),
    lambda x: x.m.cleaning_sequence.update({"7": 3}),
    lambda x: setattr(x.hd.capability, "mop_clean_frequency", True),
    lambda x: setattr(x.hd.capability, "mop_pressure", False),
    lambda x: setattr(x.hd.status, "cleangenius_cleaning", True),
    lambda x: setattr(x.hd.status, "customized_cleaning", False),
])
def test_cartes_ou_formes_non_verifiables(rez, changer):
    changer(rez)
    with pytest.raises(p.ToolError):
        rez.editer(passages=1)
    rez.envoyer.assert_not_called()


def test_un_paquet_verifie_avec_copie_et_relecture_meme_trame(rez):
    changements = {"passages": 3, "humidite": 6, "mode": 1, "trajet": 2, "pression_rouleau": 0}
    version = rez.editer(**changements)["version"]
    final = deepcopy(rez.m)
    final.cleanset["6"] = [3, 6, 3, 5, 1, 2, 0, 0, 0]
    rez.lire.side_effect = [rez.m, rez.m, final]
    historique = []
    rez.archiver.side_effect = lambda contenu: historique.append("copie") or "copie.json"
    rez.avant_envoi.side_effect = lambda: historique.append("controle")
    rez.envoyer.side_effect = lambda *args: historique.append("envoi")
    r = rez.editer(appliquer=True, version=version, **changements)
    assert historique == ["copie", "controle", "envoi"]
    assert r["envoye"] and r["confirme"] and r["acquitte"] and not r["simulation"]
    assert r["copie_locale"] == "copie.json"
    assert rez.archiver.call_args.args[0]["cleanset"] == rez.m.cleanset
    assert rez.archiver.call_args.args[0]["sequence"] == rez.m.cleaning_sequence
    rez.envoyer.assert_called_once()
    d, siid, aiid, params = rez.envoyer.call_args.args
    assert d is rez.d and (siid, aiid) == (6, 2)
    assert len(params) == 1 and params[0]["piid"] == 4
    assert json.loads(params[0]["value"]) == {"customeClean": [
        [6, 3, 6, 3, 1, 2, 0, 0], [5, 2, 21, 2, 2, 1, 0, 2],
        [4, 2, 32, 2, 2, 1, 0, 2], [3, 3, 21, 1, 2, 1, 0, 2],
        [2, 2, 21, 2, 2, 1, 0, 2],
    ]}
    assert [c.kwargs for c in rez.lire.call_args_list] == [{}, {}, {"refresh": True}, {"refresh": True}]


def test_pas_de_modification_inutile(rez):
    v = rez.editer(aspiration=3)["version"]
    assert not rez.editer(aspiration=3, version=v, appliquer=True)["envoye"]
    rez.archiver.assert_not_called()
    rez.envoyer.assert_not_called()


def test_version_liee_a_la_cible_la_demande_et_aux_autres_profils(rez):
    v = rez.editer(aspiration=0)["version"]
    for kw in ({"piece": 5}, {"aspiration": 1}, {"archiver": None}, {"envoyer": None},
               {"avant_envoi": None}, {"version": None}, {"appliquer": "oui"}):
        with pytest.raises(p.ToolError):
            rez.editer(**({"appliquer": True, "version": v, "aspiration": 0} | kw))
    rez.m.cleanset["4"][2] = 3
    with pytest.raises(p.ToolError, match="simulation"):
        rez.editer(appliquer=True, version=v, aspiration=0)
    rez.envoyer.assert_not_called()


@pytest.mark.parametrize("quand", ["avant", "apres"])
@pytest.mark.parametrize("defaut", ["expiration", "date", "timestamp", "autre_piece", "ordre", "carte"])
def test_mise_a_jour_concurrente_ou_relecture_incertaine(rez, quand, defaut):
    version = rez.editer(passages=1)["version"]
    relu = deepcopy(rez.m)
    if quand == "apres":
        relu.cleanset["6"][2] = 1
    if defaut == "expiration":
        relu = maps.LiveMapStale()
    elif defaut == "date":
        rez.dates.side_effect = [{"updateDate": n} for n in ([1, 1] if quand == "avant" else [1, 2, 2, 3, 3])]
    elif defaut == "timestamp":
        relu.timestamp_ms -= 1
    elif defaut == "autre_piece":
        relu.cleanset["2"][1] = 10
    elif defaut == "ordre":
        relu.cleaning_sequence["2"] = 4
    elif defaut == "carte":
        relu.saved_map_id = 4
    if quand == "avant":
        rez.lire.side_effect = [rez.m, relu]
        with pytest.raises(p.ToolError):
            rez.editer(appliquer=True, version=version, passages=1)
        rez.envoyer.assert_not_called()
    else:
        rez.lire.side_effect = [rez.m, rez.m, relu]
        r = rez.editer(appliquer=True, version=version, passages=1)
        assert r["envoye"] and not r["confirme"] and "Ne pas répéter" in r["suite"]
        rez.envoyer.assert_called_once()


def test_ordre_sans_reponse_ne_pas_reessayer(rez):
    v = rez.editer(aspiration=1)["version"]
    rez.envoyer.side_effect = p.ToolError("Réponse incertaine")
    final = deepcopy(rez.m)
    final.cleanset["6"][0] = 1
    rez.lire.side_effect = [rez.m, rez.m, final]
    sortie = rez.editer(aspiration=1, appliquer=True, version=v)
    assert sortie["copie_locale"] == "copie.json"
    assert sortie["envoye"] and not sortie["acquitte"] and sortie["confirme"]
    assert "Ne pas répéter" in sortie["suite"]
    rez.envoyer.assert_called_once()


def test_archive_vide_bloque_profil(rez):
    v = rez.editer(aspiration=1)["version"]
    rez.archiver.return_value = None
    with pytest.raises(p.ToolError, match="copie"):
        rez.editer(aspiration=1, appliquer=True, version=v)
    rez.envoyer.assert_not_called()


def test_carte_republiee_pendant_le_controle_final(rez):
    v = rez.editer(aspiration=1)["version"]
    rez.dates.side_effect = [{"updateDate": n} for n in (1, 2, 3)]
    with pytest.raises(p.ToolError, match="republiée"):
        rez.editer(aspiration=1, appliquer=True, version=v)
    rez.avant_envoi.assert_called_once()
    rez.envoyer.assert_not_called()


def test_controle_de_derniere_seconde_et_echec_archivage(rez):
    v = rez.editer(aspiration=0)["version"]
    rez.avant_envoi.side_effect = p.ToolError("Occupé")
    with pytest.raises(p.ToolError, match="Occupé"):
        rez.editer(aspiration=0, appliquer=True, version=v)
    rez.archiver.side_effect = OSError("Archive impossible")
    with pytest.raises(OSError):
        rez.editer(aspiration=0, appliquer=True, version=v)
    rez.envoyer.assert_not_called()


def test_changement_de_format_dans_le_pilote(rez, monkeypatch):
    monkeypatch.setattr(p.DreameMapVacuumMapEditor, "cleanset", lambda *args: [[6, 2, 32]])
    with pytest.raises(p.ToolError, match="conserve"):
        rez.editer(aspiration=0)
    rez.envoyer.assert_not_called()
