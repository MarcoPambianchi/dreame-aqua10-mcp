import pytest

from perception import choisir, groupes


def test_cadencement_sans_doublons():
    assert choisir(1, 11) == [5]
    assert choisir(3, 31) == [0, 15, 30]
    assert len(set(choisir(16, 45))) == 16
    with pytest.raises(ValueError):
        choisir(16, 12)


def test_propositions_seuil_et_surface_par_classe():
    src = [[0, 0, 10, 30, 0.7, 0], [1, 2, 9, 20, 0.1, 2], [3, 4, 4, 6, 0.92, 1]]
    obs = groupes(src, lambda x: x, {0: "personne"}, 0.35, 5)
    assert obs == [{"classe": "personne", "cadre": [0, 0, 10, 30], "score": 0.7}]


def test_profondeur_relative_axes_et_valeurs():
    from perception import echantillon_profondeur

    a = echantillon_profondeur([[0, 0.20, 0.5, 1], [0.8, 0.4, 0.6, 0.2], [1, 0.9, 0, 0.8]], 2)
    assert a["metrique"] is False and a["laser"] is False
    assert a["proximite"] == [[0, 128], [255, 0]] and a["taille_image"] == [4, 3]
    for x in (None, [], [[0, 0]], [[0.1, float("nan")]]):
        with pytest.raises(ValueError):
            echantillon_profondeur(x)


def test_pose_en_pixels_sans_apprentissage_ni_distance(monkeypatch):
    import sys
    from types import SimpleNamespace as NS

    import perception

    def personnes(moteur, vue):
        assert moteur.pose == ("modele", False)
        moteur.squelettes = (
            [{"boite": [1, 2, 3, 4], "score": 0.86, "kp": [[k, 3, 0.01] for k in range(17)]}] if vue else []
        )

    remplacement = NS(
        NOMS_MODELES=["modele"], _session=lambda nom, carte: (nom, carte), Gestuelle=NS(personnes=personnes)
    )
    monkeypatch.setattr(sys, "path", sys.path[:])
    monkeypatch.setitem(sys.modules, "gestuelle", remplacement)
    vues = perception.squelettes([True, False])["vues"]
    p = vues[0]["propositions"][0]["points"]
    assert len(p) == 17 and p["epaule_d"][0] == 6 and p["cheville_d"] == [16, 3, 0.01]
    assert vues[1] == {"index": 1, "propositions": []}
