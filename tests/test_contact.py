from unittest.mock import patch

import pytest

import contact as c


def etat(**k):
    return {
        "residents": {
            "Alice": {"piece": "Salon", "present": True, "source": "visage", "niveau": "haute", **k}
        },
        "presents": ["Alice"],
        "source_presence": "registre",
        "sejour": {"directs": {"Alice": {}}},
    }


def test_piece_fermee_et_repli_projecteur():
    e = etat(piece="Bibliothèque", source="deduction_seul_capteur")

    def lieu(age):
        return c.proposer(e, {"Bibliothèque": {"age_s": age}}, "Alice", 180)

    assert lieu(170)["sortie_fixe"] == "Enceinte test"
    for age in (181, None, -10):
        assert not lieu(age)["depart_possible"]
    e["guest_count"] = 1
    assert not lieu(10)["depart_possible"]
    e["guest_count"] = 0
    e["presents"].append("Bob")
    assert not lieu(10)["depart_possible"]


def test_presence_hausse_de_confiance_ne_suffit_pas():
    for e in [
        etat(present=False),
        etat(niveau="moyenne"),
        etat(piece="Jardin"),
        dict(etat(), source_presence="hue_repli"),
        etat(zone="escalier"),
        etat(zone="porte de la bibliothèque"),
        dict(etat(), sejour={}),
    ]:
        assert not c.proposer(e, {}, "Alice", 180)["depart_possible"]
    e = etat(zone="zone B")
    assert c.proposer(e, {}, "alice", 180)["piece"] == "Cuisine"
    e["presents"].append("Bob")
    assert c.proposer(e, {}, "Alice", 180)["depart_possible"]
    with pytest.raises(c.ToolError):
        c.proposer(e, {}, "Inconnu", 180)


def test_visite_sur_mauvais_etage_annulee():
    e = etat(piece="Bibliothèque d'en haut")
    r = c.proposer(e, {"Bibliothèque d'en haut": {"age_s": 20}}, "Alice", 180)
    assert r["carte"] == "Etage B" and r["piece"] == "Bureau"
    with patch.object(c, "estimer", return_value=r):
        with pytest.raises(c.ToolError):
            c.confirmer("Alice", "Niveau A", "Bibliothèque")
        assert c.confirmer("Alice", "Etage B", "Bureau") == r
