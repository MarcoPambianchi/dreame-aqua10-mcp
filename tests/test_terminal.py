"""Contrôles du lanceur dreame-mcp, hors réseau et sans trousseau personnel."""

import json
import logging
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

import configuration
import stockage
import terminal

RACINE = Path(__file__).resolve().parents[1]


def lancer(base, *args):
    return subprocess.run(
        [RACINE / "dreame-mcp", *args], cwd=base, timeout=40, text=True, capture_output=True,
        env={"HOME": str(base), "PATH": os.defpath, "DREAME_COFFRE": "systemd-user",
             "DREAME_HOME": str(base / "vide")},
    )


def test_outils_et_lecture_hors_connexion(tmp_path):
    liste = lancer(tmp_path, "outils")
    assert liste.returncode == 0 and len(json.loads(liste.stdout)) == 61
    schema = json.loads(lancer(tmp_path, "outils", "regarder").stdout)
    assert schema["inputSchema"]["properties"]["appliquer"]["default"] is False
    photo = lancer(tmp_path, "appel", "regarder")
    assert photo.returncode == 0 and json.loads(photo.stdout) == {"simulation": True}
    statut = lancer(tmp_path, "appel", "get_etat")
    assert statut.returncode and "./dreame-mcp compte" in statut.stderr
    assert "Traceback" not in statut.stderr
    assert "40 à 100" in lancer(tmp_path, "appel", "regarder", '{"luminosite":101}').stderr


def test_confirmation_separee():
    outil = NS(name="parler", input_schema={"properties": {"texte": {}, "appliquer": {}}},
               annotations=NS(read_only_hint=False))
    for texte in ['{"appliquer":true}', '{"appliquer":1}', '{"texte":"a","texte":"b"}',
                  '{"inconnu":"valeur"}', '[]', '{"texte":NaN}', '{"texte":1e999}', 'null', 'oops']:
        with pytest.raises(terminal.Refus):
            terminal.arguments(texte, outil, False)
    assert terminal.arguments('{"texte":"ok"}', outil, True) == {"texte": "ok", "appliquer": True}
    with pytest.raises(terminal.Refus):
        terminal.arguments('{"appliquer":false}', outil, True)
    outil.annotations.read_only_hint = True
    with pytest.raises(terminal.Refus):
        terminal.arguments('{}', outil, True)


def test_diagnostic_coffre_separe(tmp_path, monkeypatch):
    from keyring.backends import SecretService

    backend = Mock()
    backend.get_password.side_effect = lambda service, nom: backend.set_password.call_args.args[-1]
    monkeypatch.setattr(SecretService, "Keyring", lambda: backend)
    monkeypatch.setenv("DREAME_COFFRE", "secret-service")
    assert stockage.verifier(tmp_path) == "secret-service"
    service, nom, _ = backend.set_password.call_args.args
    assert service != stockage._service(tmp_path)
    backend.delete_password.assert_called_once_with(service, nom)
    assert not list(tmp_path.iterdir())
    backend.get_password.side_effect = OSError("information confidentielle")
    with pytest.raises(configuration.ToolError, match="Coffre inaccessible"):
        stockage.verifier(tmp_path)
    assert backend.delete_password.call_count == 2


def test_premier_acces_systemd_guide(tmp_path, monkeypatch):
    monkeypatch.setenv("DREAME_COFFRE", "systemd-user")
    appel = Mock(side_effect=AssertionError())
    monkeypatch.setattr(stockage.subprocess, "run", appel)
    with pytest.raises(configuration.ToolError, match="dreame-mcp camera"):
        stockage.coffre(tmp_path, "camera")
    appel.assert_not_called()


def test_corps_http_prive(caplog):
    import serveur

    assert serveur.MODELE
    logging.getLogger("dreame.protocol").error("Login failed: %s", "reponse-privee")
    assert "reponse-privee" not in caplog.text


def test_erreur_mcp_sans_texte_ni_visite(tmp_path):
    erreur = lancer(tmp_path, "appel", "parler", '{"visite":"factice-confidentiel"}')
    assert erreur.returncode and "outils parler" in erreur.stderr
    assert "factice-confidentiel" not in erreur.stderr + erreur.stdout


def test_client_garde_la_collection_mais_pas_les_secrets(monkeypatch):
    monkeypatch.setenv("KEYRING_PROPERTY_SCHEME", "KeePassXC")
    monkeypatch.setenv("KEYRING_PROPERTY_PREFERRED_COLLECTION", "/test/collection")
    monkeypatch.setenv("DREAME_PASSWORD", "non-transmis")
    monkeypatch.setenv("KEYRING_PROPERTY_INCONNU", "non-transmis")
    env = terminal.environnement_serveur()
    assert env["KEYRING_PROPERTY_SCHEME"] == "KeePassXC"
    assert env["KEYRING_PROPERTY_PREFERRED_COLLECTION"] == "/test/collection"
    assert "non-transmis" not in env.values()
