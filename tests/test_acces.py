"""Toutes les entrées sont factices, aucun accès au coffre réel."""

import os
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import serveur


@pytest.mark.parametrize(
    "valeurs, accepte", [(["0123", "0123"], True), (["1234", "5678"], False), (["abc"], False)]
)
def test_saisie_camera(valeurs, accepte, capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["acces.py", "camera"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    with (
        patch("getpass.getpass", side_effect=valeurs),
        patch.object(serveur, "coffre") as ecrire,
        patch.object(os, "umask"),
    ):

        def lancer():
            runpy.run_path(str(Path(__file__).resolve().parents[1] / "acces.py"), run_name="__main__")

        if accepte:
            lancer()
            ecrire.assert_called_once_with("camera", valeurs[0])
        else:
            with pytest.raises(SystemExit):
                lancer()
            ecrire.assert_not_called()
    assert valeurs[0] not in capsys.readouterr().out
