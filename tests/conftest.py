"""Les tests ne lisent jamais la configuration de l'utilisateur ni le robot."""

import os
import tempfile

import pytest

_maison = tempfile.TemporaryDirectory(prefix="test-aqua10-")
for _nom in list(os.environ):
    if _nom.startswith("DREAME_"):
        os.environ.pop(_nom)
os.environ["DREAME_HOME"] = _maison.name
os.environ["DREAME_COFFRE"] = "interdit-pendant-les-tests"
os.environ["DREAME_ASR"] = "http://127.0.0.1:5090"
os.environ["DREAME_ANALYSE"] = "/opt/exemple/analyser"

import configuration as c  # noqa: E402


def factice():
    def sol(piece_id, piece, materiau, haut=False):
        return c.Sol(
            carte_id=4 if haut else 2, carte="Etage B" if haut else "Niveau A",
            piece_id=piece_id, piece=piece, sol=materiau,
        )

    configurations = [
        sol(2, "Living Room", "parquet"), sol(3, "Bibliothèque", "parquet"),
        sol(4, "Bathroom", "carrelage"), sol(5, "Kitchen", "parquet"),
        sol(6, "Atelier", "carrelage"), sol(1, "Study", "parquet", True),
        sol(2, "Salle de bain d'en haut", "carrelage", True), sol(4, "Entrée", "parquet", True),
    ]
    return c.Maison(
        sols=configurations,
        destinations={
            "Salon": c.Destination(carte="Niveau A", piece="Salon", camera=True, zones={"zone B": "Cuisine"}),
            "Cuisine": c.Destination(carte="Niveau A", piece="Cuisine", camera=True),
            "Bibliothèque": c.Destination(carte="Niveau A", piece="Bibliothèque", enceinte="Enceinte test"),
            "Bibliothèque d'en haut": c.Destination(carte="Etage B", piece="Bureau"),
        },
        plans=[
            c.Plan(carte_id=2, origine_mm=[500, 0], niveau_mm=0, portes=[
                c.Porte(nom="C", segment_mm=[100, 0, 900, 0], plan_mm=[0, 0]),
                c.Porte(nom="D", segment_mm=[500, 500, 500, 1500], plan_mm=[100, 1000]),
                c.Porte(nom="E", segment_mm=[0, 500, 1000, 500], plan_mm=[0, 450]),
            ], zones={"Atelier": [[0, 0], [2000, 0], [2000, 3000], [0, 3000]]}),
            c.Plan(carte_id=4, origine_mm=[0, 500], niveau_mm=3000, portes=[
                c.Porte(nom="F", segment_mm=[0, 100, 0, 900], plan_mm=[0, 0])
            ], zones={}),
        ],
    )


@pytest.fixture(autouse=True)
def environnement(monkeypatch, request):
    if request.node.get_closest_marker("configuration_locale") is None:
        exemple = factice()
        monkeypatch.setattr(c, "maison", lambda: exemple)
