"""Options IA du R9547A, sans accès au compte ni au robot."""

from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from dreame.device import DreameVacuumDevice
from dreame.types import DreameVacuumAIProperty as IA
from dreame.types import DreameVacuumProperty as P
from dreame_cli.cloud import PropKey
from dreame_cli.mcp_server import ToolError

import detection
import reglages


@pytest.fixture
def hd():
    brut = 2319  # masque observé sans aucune modification
    return NS(
        info=NS(model="dreame.vacuum.r9547a"),
        status=NS(ai_obstacle_detection=True, ai_pet_detection=False),
        capability=NS(
            ai_detection=True,
            camera_streaming=True,
            fluid_detection=True,
            stain_recognition=False,
            large_particles_boost=True,
            large_particles_boost_v2=False,
            active_light_enhanced_detection=False,
            pet_detective=False,
            pet_furniture=True,
        ),
        ai_data={p.name: bool(brut & p.value) for p in IA},
        data={P.AI_OBSTACLE_DETECTION.value: brut},
    )


def liste(hd):
    return {v.name: v for v in reglages.completer(hd, [])}


def test_commandes_du_modele(hd):
    v = liste(hd)
    assert {k for k, r in v.items() if r.writable} == {
        "ai_obstacle_detection",
        "ai_furniture_detection",
        "ai_obstacle_picture",
        "ai_fluid_detection",
        "ai_pet_detection",
        "ai_obstacle_image_upload",
        "fuzzy_obstacle_detection",
        "large_particles_boost",
    }
    assert v["ai_furniture_detection"].value == "on"
    assert v["ai_obstacle_image_upload"].value == "off"
    assert "ai_image" not in v and "ai_human_detection" not in v
    assert not v["pet_picture"].writable
    assert "ai_pet_avoidance" not in v
    assert "active_light_enhanced_detection" not in v
    assert not v["pet_focused_detection"].writable
    hd.capability.pet_furniture = False
    assert "pet_focused_detection" not in liste(hd)


@pytest.mark.parametrize(
    "bit",
    [
        IA.AI_FURNITURE_DETECTION,
        IA.AI_OBSTACLE_DETECTION,
        IA.AI_OBSTACLE_PICTURE,
        IA.AI_OBSTACLE_IMAGE_UPLOAD,
        IA.AI_FLUID_DETECTION,
        IA.AI_PET_DETECTION,
        IA.FUZZY_OBSTACLE_DETECTION,
        IA.LARGE_PARTICLES_BOOST,
        IA.PET_PICTURE,
        IA.PET_FOCUSED_DETECTION,
    ],
)
def test_accord_avec_set_ai_property_et_conservation_des_autres_bits(hd, bit):
    debut = 2319 | (1 << 17)
    if bit in (IA.PET_PICTURE, IA.PET_FOCUSED_DETECTION):
        debut |= IA.AI_PET_DETECTION.value
        hd.ai_data["AI_PET_DETECTION"] = True
        hd.status.ai_pet_detection = True
    hd.data[P.AI_OBSTACLE_DETECTION.value] = debut
    option = liste(hd)[bit.name.lower()]
    voulu = not hd.ai_data[bit.name]
    texte = "on" if voulu else "off"
    attendu = debut ^ bit.value
    assert reglages.valeur(hd, option, texte) == attendu
    assert reglages.valeur(hd, option, option.value) == debut
    # Vrai décodeur du sous-module, protocole remplacé par une seule fonction témoin.
    copie = NS(
        capability=hd.capability,
        ai_data=hd.ai_data.copy(),
        _dirty_ai_data={},
        get_ai_property=lambda p: hd.ai_data[p.name],
        get_property=lambda p: hd.data[p.value],
        _property_changed=Mock(),
        set_ai_detection=Mock(return_value=[{"code": 0}]),
    )
    DreameVacuumDevice.set_ai_property(copie, bit, voulu)
    copie.set_ai_detection.assert_called_once_with(attendu)
    d = Mock()
    d.get_props.side_effect = [{"4.22": debut}, {"4.22": attendu}]
    d.set_props.return_value = [{"code": 0}]
    assert reglages.ecrire(d, hd, option, texte) == texte
    d.set_props.assert_called_once_with({PropKey(4, 22): attendu})
    assert d.get_props.call_count == 2


@pytest.mark.parametrize("masque", [0, True, "2319", 2319.0, -1, None])
def test_version_ou_donnees_incoherentes(hd, masque):
    hd.data[P.AI_OBSTACLE_DETECTION.value] = masque
    assert not any(r.writable for r in liste(hd).values())


def test_quand_options_absentes_et_modele_different(hd):
    hd.capability.stain_recognition = True
    assert "ai_fluid_detection" not in liste(hd)
    hd.info.model = "autre"
    assert not liste(hd)


def test_comparaison_avant_envoi(hd):
    v = liste(hd)["ai_furniture_detection"]
    d = Mock()
    d.get_props.return_value = {"4.22": 2319 + 16}
    with pytest.raises(ToolError, match="Aucun envoi"):
        reglages.ecrire(d, hd, v, "off")
    d.set_props.assert_not_called()
    d.reset_mock()
    assert reglages.ecrire(d, hd, v, "on") == "on"
    with pytest.raises(ToolError):
        reglages.ecrire(d, hd, v, "1")
    assert not d.method_calls


@pytest.mark.parametrize("apres", [True, 2319, 2318, 2334, None])
def test_pas_de_double_ecriture_si_acquittement_perdu(hd, apres):
    v = liste(hd)["ai_furniture_detection"]
    d = Mock()
    d.get_props.side_effect = [{"4.22": 2319}, {"4.22": apres}]
    d.set_props.side_effect = TimeoutError()
    if apres == 2318:
        assert reglages.ecrire(d, hd, v, "off") == "off"
    else:
        with pytest.raises(ToolError, match="non confirmé"):
            reglages.ecrire(d, hd, v, "off")
    assert d.set_props.call_count == 1


def test_dependances_obstacles_et_animaux(hd):
    hd.data[P.AI_OBSTACLE_DETECTION.value] = 2317
    hd.ai_data[IA.AI_OBSTACLE_DETECTION.name] = False
    hd.status.ai_obstacle_detection = False
    v = liste(hd)
    assert not v["ai_fluid_detection"].writable
    assert not v["ai_pet_detection"].writable
    assert v["ai_obstacle_detection"].writable
    assert not v["pet_picture"].writable


def test_changement_cote_pilote(hd):
    hd.ai_data["AI_FLUID_DETECTION"] = False
    assert not any(r.writable for r in liste(hd).values())


def test_refus_explicite_meme_si_la_valeur_change(hd):
    v = liste(hd)["ai_furniture_detection"]
    d = Mock()
    d.get_props.side_effect = [{"4.22": 2319}, {"4.22": 2318}]
    d.set_props.return_value = [{"code": -1}]
    with pytest.raises(ToolError, match="non confirmé"):
        reglages.ecrire(d, hd, v, "off")
    d.set_props.assert_called_once_with({detection.PROPRIETE: 2318})


def test_simulation_version_proprete_de_l_envoi(hd, monkeypatch, tmp_path):
    from contextlib import nullcontext

    import serveur as s

    d = Mock()
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", Mock(return_value=nullcontext(d)))
    monkeypatch.setattr(s.settings, "read", Mock(return_value=(hd, [])))
    monkeypatch.setattr(s, "autoriser_edition", Mock())
    args = {"nom": "ai_obstacle_image_upload", "valeur": "on"}
    lu = s.get_reglages(nom=args["nom"])[args["nom"]]
    assert lu["value"] == "off" and "Envoi" in lu["effet"]
    assert "raw" not in lu
    essai = s.get_simulation("regler", args)
    assert "Envoi" in essai["effet"] and not essai["envoye"]
    with pytest.raises(ToolError, match="version"):
        s.regler(**args, appliquer=True)
    assert not d.method_calls
    hd.data[P.AI_OBSTACLE_DETECTION.value] |= 1 << 17
    with pytest.raises(ToolError, match="périmée"):
        s.regler(**args, appliquer=True, version=essai["version"])
    assert not d.method_calls
    hd.data[P.AI_OBSTACLE_DETECTION.value] = 2319
    d.set_props.return_value = [{"code": 0}]
    d.get_props.side_effect = [{"4.22": 2319}, {"4.22": 2351}]
    assert s.regler(**args, appliquer=True, version=essai["version"])["relu"] == "on"
    d.set_props.assert_called_once_with({detection.PROPRIETE: 2351})
