"""Aucun contact physique. Inclut les états observés lors du retour par Dreamehome."""

from contextlib import nullcontext
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

import annonces as a
import serveur as s


def parcours(monkeypatch, tmp_path, niveau=83):
    d = Mock()
    niveau_actuel = [niveau]

    def changer(params):
        niveau_actuel[0] = params[a.VOLUME]
        return [{"code": 0}]

    d.set_props.side_effect = changer
    d.get_props.side_effect = lambda _: {"7.1": niveau_actuel[0]}
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda **kw: nullcontext(d))
    monkeypatch.setattr(s.vision, "verifier_libre", lambda d: None)
    monkeypatch.setattr(
        s.status,
        "read",
        lambda *args: NS(
            values=dict(
                state="idle", status="standby", task="completed", error="no_error", charging="not_charging"
            )
        ),
    )
    monkeypatch.setattr(
        s, "preparer_trajet", Mock(return_value=(NS(name="Niveau A"), NS(id=2), 200, 900, None, "Salon"))
    )
    monkeypatch.setattr(s, "depart", Mock(return_value={"envoye": True, "visite": "a" * 32}))
    monkeypatch.setattr(s, "get_evenements", Mock(return_value={"transition_vue": True, "changements": []}))
    monkeypatch.setattr(
        s,
        "get_arrivee",
        Mock(return_value={"visite_active": True, "interruption": None, "cible_sous_robot": True}),
    )
    return d, niveau_actuel


def test_trajet_aller_suivi_et_restitution(tmp_path, monkeypatch):
    d, n = parcours(monkeypatch, tmp_path)
    r = s.trajet_discret("aller", "Niveau A", "Salon", appliquer=True)
    assert r["fin_confirmee"] and r["volume_fin"] == "rétabli et relu"
    assert d.set_props.call_count == 2 and n == [83] and a.en_attente(tmp_path) is None
    s.depart.assert_called_once()
    s.get_evenements.assert_called_once_with(95, "fin_tache")


def test_trajet_deja_sourd_et_timeout_sans_perdre_cle(tmp_path, monkeypatch):
    d, n = parcours(monkeypatch, tmp_path, 0)
    s.get_evenements.side_effect = s.ToolError("délai")
    r = s.trajet_discret("aller", "Niveau A", "Salon", appliquer=True)
    assert not r["fin_confirmee"] and r["visite"] == "a" * 32 and r["avertissement"]
    d.set_props.assert_not_called()
    assert n == [0]


def test_interruption_et_modification_humaine_de_volume(tmp_path, monkeypatch):
    d, n = parcours(monkeypatch, tmp_path)
    with pytest.raises(s.ToolError):
        with a.discret(tmp_path, s.robot, {}) as bas:
            bas(d)
            assert n == [0]
            n[0] = 20
            raise s.ToolError("interrompu")
    assert n == [20] and d.set_props.call_count == 1 and not a.en_attente(tmp_path)


def test_presence_change_au_depart_ordre_non_parti(tmp_path, monkeypatch):
    d, n = parcours(monkeypatch, tmp_path)
    monkeypatch.setattr(s.contact, "confirmer", Mock(side_effect=s.ToolError("déplacé")))
    with pytest.raises(s.ToolError):
        s.trajet_discret("aller", personne="Alice", appliquer=True)
    s.depart.assert_not_called()
    assert n == [83]


def test_recuperation_et_chevauchement(tmp_path, monkeypatch):
    d, n = parcours(monkeypatch, tmp_path, 0)
    a.garder(tmp_path, {"avant": 83})
    with pytest.raises(s.ToolError):
        s.trajet_discret("aller", "Niveau A", "Salon", appliquer=True)
    with a.exclusif(tmp_path), pytest.raises(s.ToolError):
        s.trajet_discret("restaurer", appliquer=True)
    assert s.trajet_discret("restaurer")["a_retablir"] == 83
    d.set_props.assert_not_called()
    s.trajet_discret("restaurer", appliquer=True)
    assert n == [83] and a.en_attente(tmp_path) is None


def test_reprise_pendant_retour_bloque_ancienne_visite(tmp_path, monkeypatch):
    d, n = parcours(monkeypatch, tmp_path)
    cle = "a" * 32
    v = s.status.read().values
    s.coordination.Main(tmp_path).reserver(v, "visite", cle)
    monkeypatch.setattr(s, "lire_visite", Mock(return_value={}))
    monkeypatch.setattr(s, "agir", Mock(return_value={"envoye": True}))
    s.get_arrivee.return_value = {
        "retour_confirme": True,
        "interruption": None,
        "etat": {"state": "charging"},
    }
    s.get_evenements.side_effect = [
        {"transition_vue": True, "changements": []},
        {"changements": [{"propriete": "2.1", "valeur": 23}]},
    ]
    r = s.trajet_discret("retour", visite=cle, appliquer=True)
    assert n == [83] and not r["fin_confirmee"] and r["bilan"]["interruption"]
    assert s.coordination.Main(tmp_path).observer(v)["disponible"]
    assert s.get_arrivee.call_count == 2
    s.agir.assert_called_once()


@pytest.mark.parametrize(
    "k,v", [("2.1", 23), ("4.1", 13), ("10001.1", {"operation": "start"}), ("10001.2", {"operType": "start"})]
)
def test_carte_en_panne_apres_reprise(monkeypatch, tmp_path, k, v):
    parcours(monkeypatch, tmp_path)
    cle = "b" * 32
    main = s.coordination.Main(tmp_path)
    main.reserver(s.status.read().values, "visite", cle)
    s.get_evenements.return_value = {"transition_vue": False, "changements": [{"propriete": k, "valeur": v}]}
    s.get_arrivee.side_effect = s.ToolError("carte indisponible")
    r = {"visite": cle}
    s.suivi_trajet(r, False)
    assert not r["fin_confirmee"] and main.observer(s.status.read().values)["disponible"]


def test_double_echec_de_trajet_et_retablissement(tmp_path, monkeypatch):
    d, n = parcours(monkeypatch, tmp_path)
    s.depart.side_effect = s.ToolError("interruption")
    monkeypatch.setattr(a, "retablir", Mock(side_effect=s.ToolError("panne")))
    with pytest.raises(s.ToolError, match="restaurer"):
        s.trajet_discret("aller", "Niveau A", "Salon", appliquer=True)
    assert n == [0] and a.en_attente(tmp_path) == 83


def test_retour_discret_pendant_depart_en_charge(tmp_path, monkeypatch):
    d, n = parcours(monkeypatch, tmp_path)
    cle = "c" * 32
    v = s.status.read().values
    s.coordination.Main(tmp_path).reserver(v, "visite", cle)
    monkeypatch.setattr(s, "lire_visite", Mock(return_value={}))
    v.update(task="cruising_point", charging="charging")
    monkeypatch.setattr(s.status, "read", lambda *a: NS(values=v))
    d.action.return_value = {"code": 0}
    s.get_arrivee.return_value = {"retour_confirme": True, "interruption": None, "etat": v}
    r = s.trajet_discret("retour", visite=cle, appliquer=True)
    d.action.assert_called_once_with(3, 1)
    assert r["envoye"] and n == [83]


@pytest.mark.parametrize("mode,sid,pid,valeur", [("charge", 3, 2, 1), ("fin_tache", 4, 7, 0)])
def test_reprise_dans_le_meme_message_que_la_fin(tmp_path, monkeypatch, mode, sid, pid, valeur):
    d = Mock()
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda **kw: nullcontext(d))

    def connecter(recevoir, pret):
        pret()
        recevoir(
            {
                "method": "properties_changed",
                "params": [
                    {"siid": sid, "piid": pid, "value": valeur},
                    {"siid": 2, "piid": 1, "value": 23},
                ],
            }
        )

    d._activate().connect.side_effect = connecter
    ev = s.get_evenements(1, mode)
    assert len(ev["changements"]) == 2 and not ev["transition_vue"]
    assert s.surveiller_reprise(ev, "c" * 32)
