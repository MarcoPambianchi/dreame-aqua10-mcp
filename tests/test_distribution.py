"""Régressions propres à la distribution, aucune connexion Dreamehome."""

import asyncio
import io
import json
import os
import shutil
import stat
import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from PIL import Image
from pydantic import ValidationError

import acces
import configuration as c
import contact
import flux
import lavage
import medias
import serveur
import stockage
import verifier
import vision

RACINE = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.configuration_locale


@pytest.fixture(autouse=True)
def isoler(monkeypatch, tmp_path):
    monkeypatch.setenv("DREAME_HOME", str(tmp_path / "prive"))
    c.maison.cache_clear()
    yield
    c.maison.cache_clear()


def test_aucun_plan_precharge_et_eau_haute_refusee():
    base = c.repertoire()
    assert stat.S_IMODE(base.stat().st_mode) == 0o700
    assert not any(base.iterdir())
    assert c.maison() == c.Maison()
    a, p = NS(map_id=42, name="Démo"), NS(id=7, name="Buanderie", hidden=False, floor_material=2)
    with pytest.raises(c.ToolError):
        lavage.niveau_eau(a, p, 3, "haute")
    assert lavage.niveau_eau(a, p, 3, "selon_sol") == 2


def test_charger_exemple_et_refuser_incoherences():
    shutil.copyfile(RACINE / "examples/maison.example.toml", c.repertoire() / "maison.toml")
    maison = c.maison()
    assert maison.destinations["Atelier"].zones["evier"] == "Laverie"
    a, p = NS(map_id=42, name="Démo"), NS(id=7, name="Buanderie", hidden=False, floor_material=2)
    assert lavage.niveau_eau(a, p, 1, "haute") == 3
    p.floor_material = 1
    assert lavage.sol(a, p) == "parquet"
    p.floor_material, p.name = 2, "Autre"
    assert lavage.sol(a, p) == "inconnu"
    with pytest.raises(ValidationError):
        c.Maison(sols=maison.sols * 2)
    with pytest.raises(ValidationError):
        c.Maison(destinations={"Atelier": maison.destinations["Atelier"]})


def test_fichier_invalide_sans_fuite():
    (c.repertoire() / "maison.toml").write_text('cle="sentinelle"')
    with pytest.raises(c.ToolError) as e:
        c.maison()
    assert "sentinelle" not in str(e.value)


def test_repertoire_de_donnees_privatif(monkeypatch, tmp_path):
    public = tmp_path / "ouvert"
    public.mkdir()
    public.chmod(0o755)
    lien = tmp_path / "lien"
    lien.symlink_to(public)
    for chemin in ["relatif", str(RACINE / "data"), str(public), str(lien), ""]:
        monkeypatch.setenv("DREAME_HOME", chemin)
        with pytest.raises(c.ToolError):
            c.repertoire()


def test_compte_ne_persiste_que_la_session(monkeypatch, capsys):
    accueil = c.repertoire()
    enregistrer = Mock()
    cloud = Mock()

    def login(identifiant, mot, region):
        assert mot == "entree-factice"
        serveur.auth.save(serveur.auth.StoredAccount(identifiant, region, "dreame", "session-factice"))
        return cloud

    monkeypatch.setattr(serveur, "BASE", accueil)
    monkeypatch.setattr(sys, "argv", ["acces.py", "compte"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(acces.getpass, "getpass", lambda *_: "entree-factice")
    monkeypatch.setattr("builtins.input", lambda *_: "alice@example.invalid")
    monkeypatch.setattr(serveur.DreameCloud, "login_with_password", login)
    monkeypatch.setattr(serveur, "coffre", enregistrer)
    monkeypatch.setattr(serveur.auth, "save", Mock())
    monkeypatch.setattr(serveur.auth, "load", Mock())
    monkeypatch.setattr(os, "umask", Mock())
    acces.saisir()
    cloud.disconnect.assert_called_once()
    enregistrer.assert_called_once()
    nom, valeur = enregistrer.call_args.args
    assert nom == "session" and json.loads(valeur)["refresh_token"] == "session-factice"
    assert "entree-factice" not in valeur
    sortie = capsys.readouterr().out
    assert not any(x in sortie for x in ("alice@", "entree-factice", "session-factice"))
    assert [p.name for p in accueil.iterdir()] == ["session.lock"]


def test_coffre_secret_service_separe(monkeypatch, tmp_path):
    from keyring.backends import SecretService

    monkeypatch.setenv("DREAME_COFFRE", "secret-service")
    backend = Mock()
    monkeypatch.setattr(SecretService, "Keyring", lambda: backend)
    stockage.coffre(c.repertoire(), "session", "valeur")
    service = backend.set_password.call_args.args[0]
    backend.get_password.return_value = "valeur"
    assert stockage.coffre(c.repertoire(), "session") == "valeur"
    backend.get_password.assert_called_with(service, "session")
    stockage.coffre(tmp_path / "autre", "session", "valeur")
    assert backend.set_password.call_args.args[0] != service
    backend.get_password.side_effect = OSError("sentinelle")
    with pytest.raises(c.ToolError) as e:
        stockage.coffre(c.repertoire(), "camera")
    assert "sentinelle" not in str(e.value)
    assert not list(c.repertoire().iterdir())


def test_coffre_systemd_sans_arguments_secrets(monkeypatch):
    base = c.repertoire()
    monkeypatch.setenv("DREAME_COFFRE", "systemd-user")
    appel = Mock(side_effect=[NS(stdout=b"chiffre"), NS(stdout=b"sentinelle"), OSError()])
    monkeypatch.setattr(stockage.subprocess, "run", appel)
    stockage.coffre(base, "camera", "sentinelle")
    fichier = base / "camera.cred"
    assert fichier.read_bytes() == b"chiffre" and stat.S_IMODE(fichier.stat().st_mode) == 0o600
    assert stockage.coffre(base, "camera") == "sentinelle"
    with pytest.raises(c.ToolError):
        stockage.coffre(base, "camera", "autre")
    assert fichier.read_bytes() == b"chiffre"
    for args, _ in appel.call_args_list:
        assert args[0][:2] == ["systemd-creds", "--user"]
        assert "sentinelle" not in str(args)


def test_presence_fraicheur_et_destination(monkeypatch):
    shutil.copyfile(RACINE / "examples/maison.example.toml", c.repertoire() / "maison.toml")
    etat = dict(
        source_presence="registre", presents=["Alice"],
        residents={"Alice": dict(present=True, niveau="haute", piece="Laverie")},
    )
    donnees = dict(lecture_s=100, validite_s=30, etat=etat, mouvements={"Laverie": {"age_s": 15}})
    with pytest.raises(c.ToolError):
        contact.estimer("Alice")
    monkeypatch.setenv("DREAME_PRESENCE", "/opt/factice")
    monkeypatch.setattr(contact.subprocess, "run", lambda *a, **kw: NS(stdout=json.dumps(donnees)))
    monkeypatch.setattr(contact.time, "time", lambda: 110)
    assert contact.estimer("Alice")["piece"] == "Buanderie"
    donnees["lecture_s"] = 90
    assert not contact.estimer("Alice")["depart_possible"]
    for date in (50, 115):
        donnees["lecture_s"] = date
        with pytest.raises(c.ToolError):
            contact.estimer("Alice")


def test_analyse_externe_vraie_sans_modele(monkeypatch):
    monkeypatch.setenv("DREAME_ANALYSE", str(RACINE / "examples/analyse-lumiere"))
    vues = []
    for v in (40, 150):
        f = io.BytesIO()
        Image.new("L", (32, 16), v).save(f, format="JPEG")
        vues.append(f.getvalue())
    r = medias.modele(vues)
    assert [x["luminance_moyenne"] for x in r["vues"]] == [40, 150]
    with pytest.raises(c.ToolError):
        medias.modele(vues, mouvement=True)
    monkeypatch.delenv("DREAME_ANALYSE")
    with pytest.raises(c.ToolError):
        medias.modele(vues)


@pytest.mark.parametrize("url", ["", "file:///test", "http://exemple.invalid", "http://user@localhost/x"])
def test_pas_de_sortie_audio_sans_service_local(monkeypatch, url):
    monkeypatch.setenv("DREAME_TTS", url)
    appel = Mock()
    monkeypatch.setattr(vision.requests, "Session", appel)
    with pytest.raises(c.ToolError):
        vision.preparer_voix(c.repertoire(), c.repertoire(), "Bonjour")
    appel.assert_not_called()


def test_pont_absent_aucune_ouverture():
    d = Mock()
    with pytest.raises(c.ToolError, match="Pont caméra absent"):
        with vision.direct(d, c.repertoire(), "factice"):
            pytest.fail("ouverture")
    assert not d.mock_calls


def test_ffmpeg_hors_des_repertoires_systeme(monkeypatch, tmp_path):
    local = tmp_path / "ffmpeg"
    local.touch(mode=0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    appel = Mock()
    monkeypatch.setattr(flux.subprocess, "Popen", appel)
    flux.demarrer("http://127.0.0.1:9000/live", tmp_path)
    assert appel.call_args.args[0][0] == str(local)
    assert appel.call_args.kwargs["env"] == {"PATH": os.defpath}


def test_client_stdio_et_catalogue():
    assert asyncio.run(verifier.verifier_stdio()) == (34, 27)
