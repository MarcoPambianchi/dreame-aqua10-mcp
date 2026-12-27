"""Vérifications d'entrées ambiguës et d'erreurs partielles sur doubles locaux."""

from contextlib import nullcontext
from unittest.mock import Mock

import pytest
from dreame_cli.maps import Room, SavedMap

import annonces
import contact
import serveur as s
import terrain
import vision


def test_un_nom_ne_peut_pas_etre_valide_par_sous_chaine():
    etat = {
        "source_presence": "registre",
        "presents": ["Ali", "Alice"],
        "residents": {"Ali": {"piece": "Salon", "present": True, "niveau": "haute"}},
        "sejour": {"directs": "Alice"},
    }
    assert not contact.proposer(etat, {}, "Ali", 20)["depart_possible"]
    etat["sejour"] = {"directs": {"Alice": {}}}
    assert not contact.proposer(etat, {}, "Ali", 20)["depart_possible"]
    etat["presents"] = "Alice"
    with pytest.raises(s.ToolError):
        contact.proposer(etat, {}, "Ali", 20)


@pytest.mark.parametrize("validite", [True, False, float("nan"), float("inf"), -1])
def test_validite_incoherente(validite):
    etat = {"presents": [], "residents": {}}
    with pytest.raises(s.ToolError, match="incohérent"):
        contact.proposer(etat, {}, "Alice", validite)


def test_aucune_deduction_sur_une_valeur_booleenne():
    etat = {
        "source_presence": "registre",
        "presents": ["Alice"],
        "residents": {"Alice": {
            "piece": "Salon", "present": True, "niveau": "haute", "source": "deduction_seul"
        }},
        "sejour": {"directs": {}, "nb_personnes": True},
    }
    assert not contact.proposer(etat, {}, "Alice", 20)["depart_possible"]


def test_pas_de_confusion_etage():
    etage = SavedMap(42, "Etage B", True, [Room(1, "Bathroom", 1)])
    assert terrain.piece(etage, "salle de bains").id == 1
    with pytest.raises(s.ToolError):
        terrain.piece(etage, "salle de bains du bas")


@pytest.mark.parametrize("code", [False, 0.0, "0", None])
def test_code_video_et_volume_obligatoirement_entier(code):
    d = Mock()
    d.action.return_value = {"code": code}
    d.set_props.return_value = [{"code": code}]
    d.get_props.return_value = {"7.1": 20}
    with pytest.raises(s.ToolError):
        vision.action(d, "test", 1, 1)
    with pytest.raises(s.ToolError):
        annonces.poser(d, 20)
    d.get_props.assert_not_called()


def test_ffprobe_absent_avant_ouverture(monkeypatch):
    monkeypatch.setenv("PATH", "")
    robot = Mock(side_effect=AssertionError)
    voix = Mock(side_effect=AssertionError)
    monkeypatch.setattr(s, "robot", robot)
    monkeypatch.setattr(vision, "preparer_voix", voix)
    with pytest.raises(s.ToolError, match="ffprobe"):
        s.filmer(images=2, appliquer=True)
    with pytest.raises(s.ToolError, match="ffprobe"):
        s.dialoguer("Bonjour", images=1, appliquer=True)
    robot.assert_not_called()
    voix.assert_not_called()


def test_une_panne_image_apres_envoi_preserve_la_preuve(monkeypatch, tmp_path):
    monkeypatch.setattr(s.medias, "verifier_ecoute", Mock())
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda **kwargs: nullcontext(Mock()))
    monkeypatch.setattr(s, "acces_direct", Mock())
    monkeypatch.setattr(vision, "preparer_voix", Mock())
    monkeypatch.setattr(s, "echange", Mock(return_value=({"transmis": True}, b"FLV")))
    monkeypatch.setattr(s.medias.subprocess, "run", Mock(side_effect=FileNotFoundError))
    r = s.dialoguer("Bonjour", images=1, appliquer=True)
    assert r["transmis"] is True and r["erreur_image"]
    s.echange.assert_called_once()
