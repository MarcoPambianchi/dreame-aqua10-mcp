"""Contrat CPU sans téléchargement, sans OpenCV et sans poids de modèle."""

import hashlib
import io
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from examples import objets


def test_telechargement_explicite_et_empreinte_a_chaque_lecture(tmp_path, monkeypatch):
    fichier = tmp_path / "modele"
    monkeypatch.setattr(objets, "MODELE", fichier)
    monkeypatch.setattr(objets, "SHA256", hashlib.sha256(b"attendu").hexdigest())
    requete = Mock(side_effect=[io.BytesIO(b"faux"), io.BytesIO(b"attendu")])
    monkeypatch.setattr("urllib.request.urlopen", requete)
    with pytest.raises(FileNotFoundError):
        objets.poids()
    requete.assert_not_called()
    with pytest.raises(ValueError, match="Empreinte"):
        objets.poids(installer=True)
    assert not fichier.exists()
    assert objets.poids(installer=True) == objets.poids() == b"attendu"
    assert objets.REVISION in requete.call_args.args[0]
    fichier.write_bytes(b"change")
    for installer in (False, True):
        with pytest.raises(ValueError, match="Empreinte"):
            objets.poids(installer=installer)
    assert requete.call_count == 2


def test_lanceur_sans_installation_ou_option_inconnue(tmp_path):
    exemple = tmp_path / "examples"
    exemple.mkdir()
    commande = shutil.copy2(Path(objets.__file__).with_name("objets"), exemple)
    for args in [[], ["--visages"], ["--mouvement"], ["--profondeur"], ["--corps"], ["--relief"], ["--installer"]]:
        r = subprocess.run([commande, *args], capture_output=True, input=b"", timeout=5)
        assert r.returncode == (2 if args else 1)
        assert r.stderr and not r.stdout
    assert not (tmp_path / ".deps").exists()


TRAME = b"\x00\x00\x00\x03\xff\xd8x"


@pytest.mark.parametrize("donnees", [b"", b"\x00", bytes(4), TRAME[:-1], TRAME + b"x", TRAME * 17,
                                    b"\x00\x00\x00\x03abc"])
def test_flux_invalide(monkeypatch, donnees):
    monkeypatch.setattr(objets, "detecter", lambda *args: [])
    cv = Mock()
    cv.imdecode.return_value = np.zeros((3, 4, 3))
    with pytest.raises(ValueError):
        objets.analyser(io.BytesIO(donnees), cv, None)


def test_sequence_et_image_illisible(monkeypatch):
    cv = Mock()
    cv.imdecode.return_value = np.zeros((3, 4, 3))
    monkeypatch.setattr(objets, "detecter", lambda *args: [])
    rapport = objets.analyser(io.BytesIO(TRAME * 16), cv, None)
    assert rapport["vues"] == [{"index": i, "taille": [4, 3], "propositions": []} for i in range(16)]
    assert "absence" in rapport["lecture"]
    cv.imdecode.return_value = None
    with pytest.raises(ValueError, match="illisible"):
        objets.analyser(io.BytesIO(TRAME), cv, None)


@pytest.mark.parametrize("h,w,cadre", [(104, 208, [88, 36, 116, 64]), (208, 104, [36, 88, 64, 116])])
def test_decodage_classes_marges_et_rejet_de_sortie_invalide(h, w, cadre):
    sorties = [np.zeros((1, n**2, taille), dtype=np.float32) for n in (52, 26, 13) for taille in (80, 32)]
    centre = 25 * 52 + 25
    sorties[0][0, centre, 0] = 0.82
    sorties[0][0, centre + 1, 5] = 0.71
    sorties[0][0, centre + 2, 5] = 0.1
    net = Mock()
    net.forward.return_value = sorties
    cv = SimpleNamespace(INTER_AREA=3, dnn=Mock(), resize=lambda image, taille, interpolation:
                         np.zeros((*taille[::-1], 3), dtype=np.uint8))
    cv.dnn.NMSBoxesBatched.return_value = [0, 1]
    image = np.zeros((h, w, 3))
    propositions = objets.detecter(cv, net, image)
    assert len(objets.CLASSES) == 80
    assert propositions[0] == {"classe": "personne", "score": 0.82, "cadre": cadre}
    assert propositions[1]["classe"] == "bus"
    assert cv.dnn.NMSBoxesBatched.call_args.args[2] == [0, 5]
    sorties[0][0, centre, 0] = np.nan
    with pytest.raises(ValueError, match="NanoDet"):
        objets.detecter(cv, net, image)
