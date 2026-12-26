"""Rejeu hors ligne du catalogue Aqua10 avec le vrai pilote et un transport simulé."""

from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from dreame.types import DreameVacuumCleaningMode as Mode
from dreame.types import DreameVacuumDetergentStatus as Detergent
from dreame_cli import settings
from dreame_cli.cloud import PropKey

import reglages as r


@pytest.fixture(scope="module")
def definitions():
    noms = set(r.SOURCES) | {
        "auto_drying",
        "camera_light_brightness",
        "dnd",
        "off_peak_charging",
    }
    return [v for v in settings.discover() if v.name in noms]


@pytest.fixture
def hd(monkeypatch, definitions):
    # Propriétés et options observées, sans session, carte ni identifiant.
    h = NS(
        info=NS(model="dreame.vacuum.r9547a"),
        capability=NS(
            self_wash_base=True,
            mop_pad_lifting=True,
            mop_clean_frequency=False,
            long_drying_time=False,
            smart_mop_washing=True,
            auto_switch_settings=True,
            auto_recleaning=True,
            auto_rewashing=True,
            self_clean_frequency=True,
            intelligent_self_clean_frequency=False,
            obstacle_crossing=True,
            intelligent_obstacle_crossing=True,
            clearance_leg_obstacle_crossing=False,
            fluid_detection=True,
            stain_recognition=False,
            mop_pressure=True,
            mop_pad_swing=True,
            mop_extend=False,
            wider_corner_coverage=False,
            wider_corner_coverage_frequency=False,
            wetness=True,
            wetness_level=True,
            onboard_wetness_level=False,
            custom_cleaning_mode=True,
            mopping_after_sweeping=True,
            camera_streaming=True,
            fill_light=True,
            mop_pad_unmounting=False,
            auto_carpet_cleaning=True,
            off_peak_charging=True,
        ),
        status=NS(
            customized_cleaning=True,
            cleangenius_cleaning=False,
            fast_mapping=False,
            started=False,
            scheduled_clean=False,
            cruising=False,
            shortcut_task=False,
            draining=False,
            returning_to_wash=False,
            washing=False,
            washing_paused=False,
            current_map=None,
            max_suction_power=False,
            suction_unavailable=False,
            water_tank_or_mop_installed=True,
            has_saved_map=True,
            has_temporary_map=False,
            obstacle_crossing=2,
            obstacle_crossing_list={"hurdle": 0, "synchronized": 1, "intelligent": 2},
            ai_fluid_detection=True,
            stain_avoidance=False,
            self_clean=True,
            self_clean_by_time=False,
            self_clean_intelligent=False,
            self_clean_frequency=r.Frequence.BY_AREA,
            self_clean_frequency_list={"by_area": 1, "by_time": 2, "by_room": 3},
            previous_self_clean_area=20,
            previous_self_clean_time=25,
            self_clean_area_default=20,
            self_clean_time_default=25,
            self_clean_value=20,
            self_clean_area_min=10,
            self_clean_area_max=35,
            self_clean_time_min=10,
            self_clean_time_max=50,
            smart_drying=False,
            silent_drying=False,
            auto_drying=True,
            smart_mop_washing=False,
            ultra_clean_mode=False,
            carpet_recognition=True,
            cleaning_mode=Mode.MOPPING_AFTER_SWEEPING,
            mopping=False,
            sweeping=False,
            zone_cleaning=False,
            spot_cleaning=False,
            wetness_level=21,
            mop_pressure_list={"light": 0, "normal": 2},
            mop_pad_swing_list={"off": 0, "auto": 1, "daily": 2, "weekly": 7},
            wider_corner_coverage_list={
                "off": 0,
                "low_frequency": 7,
                "high_frequency": 1,
            },
            second_cleaning_list={"off": 0, "in_deep_mode": 1, "in_all_modes": 2},
            auto_recleaning_name="in_all_modes",
            auto_rewashing_name="in_all_modes",
            cleaning_mode_list={m.name.lower(): m for m in Mode if m.value >= 0},
            cleaning_mode_name="mopping_after_sweeping",
            carpet_cleaning_list={
                "avoidance": 1,
                "adaptation": 2,
                "ignore": 6,
                "cross": 7,
            },
            washing_mode_list={"light": 0, "standard": 1, "deep": 2},
            suction_level_list={"quiet": 0, "standard": 1, "strong": 2, "turbo": 3},
            drying_time_list={"4h": 4, "5h": 5, "6h": 6},
        ),
        data={
            r.P.VOLUME: 83,
            r.P.WETNESS_LEVEL: 21,
            r.P.CLEANING_MODE: 5123,
            r.P.SUCTION_LEVEL: 2,
            r.P.BATTERY_CHARGE_LEVEL: 100,
            r.P.DRYING_TIME: 4,
            r.P.MOP_WASH_LEVEL: 2,
            r.P.MOP_PRESSURE: 2,
            r.P.CARPET_CLEANING: 2,
            r.P.OBSTACLE_CROSSING: 2,
            r.P.CAMERA_LIGHT_BRIGHTNESS: "101",
            r.P.DND: False,
            r.P.OFF_PEAK_CHARGING: '{"enable":false,"startTime":"22:00","endTime":"08:00"}',
        },
        auto_switch_data={
            "AUTO_RECLEANING": 2,
            "AUTO_REWASHING": 2,
            "AUTO_DRYING": 1,
            "STAIN_AVOIDANCE": 1,
            "SELF_CLEAN_FREQUENCY": 1,
            "MOP_PAD_SWING": 7,
            "WIDER_CORNER_COVERAGE": 7,
        },
    )
    monkeypatch.setattr(settings, "headless", lambda d: h)
    monkeypatch.setattr(settings, "discover", lambda: definitions)
    return h


def liste(hd):
    _, opts = settings.read(None)
    return {v.name: v for v in r.completer(hd, opts)}


def test_catalogue_personnalise(hd):
    opts = liste(hd)
    assert {k for k, v in opts.items() if v.writable} == {
        "auto_drying",
        "auto_recleaning",
        "auto_rewashing",
        "volume",
        "battery_charge_level",
        "carpet_cleaning",
        "drying_time",
        "washing_mode",
        "self_clean_area",
        "mop_pad_swing",
        "obstacle_crossing",
        "stain_avoidance",
    }
    assert opts["battery_charge_level"].options == ["80%", "90%", "100%"]
    assert opts["carpet_cleaning"].options == ["avoidance", "adaptation", "cross"]
    assert opts["wetness_level"].value == 21
    assert opts["volume"].range == (0, 100)
    assert opts["self_clean_time"].value is None
    assert opts["auto_rewashing"].options == ["off", "in_deep_mode", "in_all_modes"]


@pytest.mark.parametrize(
    "nom,texte,cle,brut",
    [
        ("volume", "0", "7.1", 0),
        ("volume", "100", "7.1", 100),
        ("battery_charge_level", "90%", "28.47", 90),
        ("washing_mode", "light", "4.46", 0),
        ("drying_time", "5h", "4.40", 5),
        ("carpet_cleaning", "cross", "4.36", 7),
        ("suction_level", "turbo", "4.4", 3),
        ("wetness_level", "26", "28.1", 26),
        ("mop_pressure", "light", "28.86", 0),
        ("obstacle_crossing", "hurdle", "28.38", 0),
        ("obstacle_crossing", "synchronized", "28.38", 1),
    ],
)
def test_ecriture_unique_et_relecture(hd, nom, texte, cle, brut):
    hd.status.customized_cleaning = False
    v = liste(hd)[nom]
    d = Mock()
    d.set_props.return_value = [{"code": 0}]
    d.get_props.return_value = {cle: brut}
    assert r.ecrire(d, hd, v, texte) == brut
    identifiant = PropKey(*map(int, cle.split(".")))
    d.set_props.assert_called_once_with({identifiant: brut})
    d.get_props.assert_called_once_with([identifiant])
    d.action.assert_not_called()


@pytest.mark.parametrize(
    "nom,texte",
    [
        ("volume", "-1"),
        ("volume", "101"),
        ("volume", "82.5"),
        ("battery_charge_level", "85%"),
        ("battery_charge_level", "1"),
        ("carpet_cleaning", "ignore"),
        ("washing_mode", "ultra_washing"),
        ("drying_time", "7h"),
        ("self_clean_area", "36"),
        ("self_clean_time", "25"),
        ("auto_recleaning", "-2"),
        ("auto_rewashing", "1"),
        ("camera_light_brightness", "70"),
        ("off_peak_charging", "on"),
        ("dnd", "on"),
        ("wetness_level", "22"),
        ("suction_level", "quiet"),
        ("cleaning_mode", "mopping"),
        ("mop_pressure", "light"),
        ("self_clean_frequency", "by_room"),
        ("self_clean_frequency", "by_time"),
        ("mop_pad_swing", "7"),
        ("wider_corner_coverage", "off"),
    ],
)
def test_refus_sans_envoi(hd, nom, texte):
    d = Mock()
    with pytest.raises(r.ToolError):
        r.ecrire(d, hd, liste(hd)[nom], texte)
    assert not d.mock_calls


@pytest.mark.parametrize(
    "nom,cle",
    [("auto_recleaning", "SmartAutoMop"), ("auto_rewashing", "SmartAutoWash")],
)
def test_desactivation_conserve_intensite_et_ne_reemet_pas(hd, nom, cle):
    d = Mock()
    d.set_props.return_value = [{"code": 0}]
    trame = '{"k":"' + cle + '","v":-2}'
    d.get_props.side_effect = [
        {"4.50": "[" + trame.replace("-2", "2") + "]"},
        {"4.50": "[" + trame + "]"},
    ]
    assert r.ecrire(d, hd, liste(hd)[nom], "off") == -2
    d.set_props.assert_called_once_with({PropKey(4, 50): trame})
    hd.auto_switch_data[nom.upper()] = -2
    setattr(hd.status, nom + "_name", "off")
    option = liste(hd)[nom]
    assert r.ecrire(d, hd, option, "off") == "off"
    assert r.valeur(hd, option, "in_deep_mode") == 1
    assert d.set_props.call_count == 1


@pytest.mark.parametrize(
    "nom,cle,texte",
    [
        ("mop_pad_swing", "MopScalable", "weekly"),
        ("wider_corner_coverage", "MeticulousTwist", "low_frequency"),
    ],
)
def test_extension_signe_arret_et_reprise(hd, nom, cle, texte):
    if nom == "wider_corner_coverage":
        hd.capability.mop_pad_swing = False
        hd.capability.wider_corner_coverage = True
        hd.capability.wider_corner_coverage_frequency = True
    d = Mock()
    d.set_props.return_value = [{"code": 0}]
    trame = '{"k":"' + cle + '","v":7}'
    arret = trame.replace(":7", ":-7")
    avant, apres = {"4.50": "[" + trame + "]"}, {"4.50": "[" + arret + "]"}
    d.get_props.side_effect = [avant, apres, avant]
    v = liste(hd)[nom]
    pilote = Mock(capability=hd.capability)
    pilote.get_auto_switch_property.return_value = v.raw
    getattr(r.DreameVacuumDevice, "set_" + nom)(pilote, 0)
    pilote.set_auto_switch_property.assert_called_once_with(
        r.Automatique[nom.upper()], -7
    )
    assert r.ecrire(d, hd, v, "off") == -7
    d.set_props.assert_called_once_with({PropKey(4, 50): arret})
    hd.auto_switch_data[nom.upper()] = -7
    v = liste(hd)[nom]
    assert v.writable and v.value == "off"
    assert r.ecrire(d, hd, v, "off") == "off"
    assert r.ecrire(d, hd, v, texte) == 7
    d.set_props.assert_called_with({PropKey(4, 50): trame})
    assert d.set_props.call_count == 2 and d.get_props.call_count == 3


def test_arret_refuse_si_intensite_modifiee_ou_inconnue(hd):
    d = Mock()
    d.get_props.return_value = {"4.50": '[{"k":"MopScalable","v":1}]'}
    with pytest.raises(r.ToolError, match="Aucun envoi"):
        r.ecrire(d, hd, liste(hd)["mop_pad_swing"], "off")
    d.set_props.assert_not_called()
    hd.auto_switch_data["MOP_PAD_SWING"] = -3
    assert not liste(hd)["mop_pad_swing"].writable


def test_frequence_deux_ecritures_refusees_et_motif(hd):
    pilote = Mock(capability=hd.capability, status=hd.status)
    pilote.get_auto_switch_property.return_value = 1
    r.DreameVacuumDevice.set_self_clean_frequency(pilote, 3)
    pilote.set_auto_switch_property.assert_called_once_with(
        r.Automatique.SELF_CLEAN_FREQUENCY, 3, False
    )
    pilote.set_self_clean_value.assert_called_once_with(0)
    v = liste(hd)["self_clean_frequency"]
    assert not v.writable and "intervalle" in v.read_only_reason
    assert "personnalisé" in liste(hd)["mop_pressure"].read_only_reason


def test_frequence_changement_unite_si_intervalle_deja_exact(hd):
    hd.status.previous_self_clean_time = 20
    v = liste(hd)["self_clean_frequency"]
    assert v.writable and v.options == ["by_area", "by_time"]
    d = Mock()
    with pytest.raises(r.ToolError):
        r.ecrire(d, hd, v, "by_room")
    assert not d.mock_calls
    d.set_props.return_value = [{"code": 0}]
    trame = '{"k":"BackWashType","v":2}'
    apres = {"4.23": 5123, "4.50": "[" + trame + "]"}
    avant = {"4.23": 5123, "4.50": '[{"k":"BackWashType","v":1}]'}
    d.get_props.side_effect = [avant, apres, apres]
    assert r.ecrire(d, hd, v, "by_time") == 2
    d.set_props.assert_called_once_with({PropKey(4, 50): trame})
    d.get_props.assert_called_with([PropKey(4, 23), PropKey(4, 50)])
    d.reset_mock()
    d.get_props.side_effect = [apres]
    with pytest.raises(r.ToolError, match="Aucun envoi"):
        r.ecrire(d, hd, v, "by_time")
    d.set_props.assert_not_called()
    d.get_props.side_effect = [avant, apres, {**apres, "4.23": 6403}]
    with pytest.raises(r.ToolError, match="non confirmé"):
        r.ecrire(d, hd, v, "by_time")
    assert d.set_props.call_count == 1


def test_frequence_retour_depuis_minutes_et_lavage_desactive(hd):
    hd.auto_switch_data["SELF_CLEAN_FREQUENCY"] = 2
    hd.status.self_clean_frequency = r.Frequence.BY_TIME
    hd.status.self_clean_by_time = True
    hd.status.previous_self_clean_area = None
    v = liste(hd)["self_clean_frequency"]
    assert v.options == ["by_area", "by_time"]
    assert r.valeur(hd, v, "by_area") == 1
    hd.status.self_clean = False
    assert not liste(hd)["self_clean_frequency"].writable


def test_frequence_par_piece_ne_suffit_pas_pour_reprendre_un_intervalle(hd):
    hd.auto_switch_data["SELF_CLEAN_FREQUENCY"] = 3
    hd.status.self_clean_frequency = r.Frequence.BY_ROOM
    hd.status.self_clean_value = 0
    hd.data[r.P.CLEANING_MODE] = 3
    v = liste(hd)["self_clean_frequency"]
    assert v.value == "by_room" and not v.writable
    assert "intervalle" in v.read_only_reason


@pytest.mark.parametrize(
    "champ", ["started", "fast_mapping", "washing", "washing_paused"]
)
def test_coins_indisponibles_pendant_lavage_ou_mission(hd, champ):
    hd.capability.mop_pad_swing = False
    hd.capability.wider_corner_coverage = True
    hd.capability.wider_corner_coverage_frequency = True
    assert liste(hd)["wider_corner_coverage"].writable
    setattr(hd.status, champ, True)
    assert not liste(hd)["wider_corner_coverage"].writable


@pytest.mark.parametrize("champ", ["zone_cleaning", "spot_cleaning"])
def test_pression_disponible_en_zone_ou_localement(hd, champ):
    setattr(hd.status, champ, True)
    assert liste(hd)["mop_pressure"].writable


@pytest.mark.parametrize(
    "nom,champ",
    [
        ("mop_pressure", k)
        for k in (
            "sweeping",
            "fast_mapping",
            "scheduled_clean",
            "cruising",
            "cleangenius_cleaning",
        )
    ]
    + [
        ("mop_pad_swing", k)
        for k in ("started", "fast_mapping", "washing", "washing_paused")
    ]
    + [
        ("self_clean_frequency", k)
        for k in ("started", "fast_mapping", "cleangenius_cleaning")
    ],
)
def test_indisponibilite_liee_au_mode(hd, nom, champ):
    hd.status.customized_cleaning = False
    hd.status.previous_self_clean_time = 20
    assert liste(hd)[nom].writable
    setattr(hd.status, champ, True)
    v = liste(hd)[nom]
    assert not v.writable and v.read_only_reason


def test_entree_generique_ou_perimee_refusee_avant_envoi(hd):
    d = Mock()
    _, opts = settings.read(None)
    for nom, texte in [("self_clean_frequency", "by_room"), ("mop_pressure", "light")]:
        v = settings.find(opts, nom)
        assert v.writable
        with pytest.raises(r.ToolError):
            r.ecrire(d, hd, v, texte)
    v = liste(hd)["mop_pad_swing"]
    hd.status.washing_paused = True
    with pytest.raises(r.ToolError):
        r.ecrire(d, hd, v, "off")
    assert not d.mock_calls


@pytest.mark.parametrize(
    "brut",
    [
        '[{"k":"MopScalable","v":7},{"k":"MopScalable","v":2}]',
        '[{"k":"MopScalable","v":7.0}]',
        "illisible",
        None,
    ],
)
def test_extension_ambigue_aucun_envoi(hd, brut):
    d = Mock()
    d.get_props.return_value = {"4.50": brut}
    with pytest.raises(r.ToolError, match="Aucun envoi"):
        r.ecrire(d, hd, liste(hd)["mop_pad_swing"], "off")
    d.set_props.assert_not_called()


def test_pression_sans_reservoir_et_relecture_non_numerique(hd):
    hd.status.customized_cleaning = False
    hd.status.water_tank_or_mop_installed = False
    assert not liste(hd)["mop_pressure"].writable
    hd.status.water_tank_or_mop_installed = True
    d = Mock()
    d.set_props.return_value = [{"code": 0}]
    d.get_props.return_value = {"28.86": False}
    with pytest.raises(r.ToolError, match="non confirmé"):
        r.ecrire(d, hd, liste(hd)["mop_pressure"], "light")
    d.set_props.assert_called_once_with({PropKey(28, 86): 0})


@pytest.mark.parametrize("intervalle,modifiable", [(20, False), (25, True)])
def test_catalogue_du_vrai_pilote_sans_connexion(intervalle, modifiable):
    # Le pilote déduit les capacités du modèle, du micrologiciel et des propriétés.
    d = Mock(did="0")
    d.device_info.return_value = {
        "model": "dreame.vacuum.r9547a",
        "fw_ver": "4.3.9_3955",
    }
    donnees = {
        r.P.TASK_STATUS: 0,
        r.P.STATUS: 6,
        r.P.SELF_CLEAN: 1,
        r.P.WATER_TANK: 2,
        r.P.CUSTOMIZED_CLEANING: 1,
        r.P.SELF_WASH_BASE_STATUS: 0,
        r.P.WETNESS_LEVEL: 21,
        r.P.CLEANING_MODE: r.DreameVacuumDevice.combine_group_value([3, intervalle, 0]),
        r.P.MOP_PRESSURE: 2,
        r.P.AUTO_SWITCH_SETTINGS: '[{"k":"BackWashType","v":1},{"k":"MopScalable","v":-2},{"k":"MeticulousTwist","v":1}]',
    }

    def lecture(methode, parametres):
        assert methode == "get_properties"
        return [
            {**p, "code": 0, "value": donnees[int(p["did"])]}
            for p in parametres
            if int(p["did"]) in donnees
        ]

    d.send.side_effect = lecture
    hd, opts = settings.read(d)
    assert hd._protocol.device is None and hd._protocol.device_cloud is None
    catalogue = {v.name: v for v in r.completer(hd, opts)}
    assert not catalogue["mop_pressure"].writable
    assert catalogue["wider_corner_coverage"].available is False
    assert catalogue["mop_pad_swing"].value == "off"
    assert r.valeur(hd, catalogue["mop_pad_swing"], "daily") == 2
    frequence = catalogue["self_clean_frequency"]
    assert frequence.writable is modifiable
    with pytest.raises(r.ToolError):
        r.ecrire(d, hd, frequence, "by_room")
    if modifiable:
        assert r.valeur(hd, frequence, "by_time") == 2
    d.set_props.assert_not_called()


@pytest.mark.parametrize(
    "nom,texte,attendu",
    [
        ("cleaning_mode", "sweeping", 5122),
        ("cleaning_mode", "mopping", 5121),
        ("cleaning_mode", "sweeping_and_mopping", 5120),
        ("self_clean_area", "25", 6403),
    ],
)
def test_mode_et_intervalle_preservent_les_autres_champs(hd, nom, texte, attendu):
    hd.status.customized_cleaning = False
    d = Mock()
    d.set_props.return_value = [{"code": 0}]
    d.get_props.side_effect = [
        {"4.23": 5123, "4.50": '[{"k":"BackWashType","v":1}]'},
        {"4.23": attendu},
        {"4.23": attendu, "4.50": '[{"k":"BackWashType","v":1}]'},
    ]
    r.ecrire(d, hd, liste(hd)[nom], texte)
    d.set_props.assert_called_once_with({PropKey(4, 23): attendu})
    assert d.get_props.call_count == (3 if nom in r.INTERVALLES else 2)


def test_intervalle_temps_seul_et_controle_derniere_seconde(hd):
    hd.status.self_clean_frequency = r.Frequence.BY_TIME
    hd.status.self_clean_by_time = True
    opts = liste(hd)
    assert not opts["self_clean_area"].writable
    v = opts["self_clean_time"]
    assert r.valeur(hd, v, "25") == 25
    d = Mock()
    d.get_props.return_value = {"4.23": 5122}
    with pytest.raises(r.ToolError, match="cinq minutes"):
        r.ecrire(d, hd, v, "24")
    with pytest.raises(r.ToolError, match="modifié"):
        r.ecrire(d, hd, v, "25")
    d.get_props.return_value = {"4.23": 5123, "4.50": '[{"k":"BackWashType","v":1}]'}
    with pytest.raises(r.ToolError, match="Unité"):
        r.ecrire(d, hd, v, "25")
    d.set_props.assert_not_called()
    d.get_props.side_effect = [
        {"4.23": 5123, "4.50": '[{"k":"BackWashType","v":2}]'},
        {"4.23": 6403},
        {"4.23": 6403, "4.50": '[{"k":"BackWashType","v":2}]'},
    ]
    d.set_props.return_value = [{"code": 0}]
    assert r.ecrire(d, hd, v, "25") == 25
    d.set_props.assert_called_once_with({PropKey(4, 23): 6403})


@pytest.mark.parametrize(
    "champ,etat,nom",
    [
        ("smart_drying", True, "drying_time"),
        ("silent_drying", True, "drying_time"),
        ("auto_drying", False, "drying_time"),
        ("smart_mop_washing", True, "washing_mode"),
        ("ultra_clean_mode", True, "washing_mode"),
        ("max_suction_power", True, "suction_level"),
        ("carpet_recognition", False, "carpet_cleaning"),
        ("draining", True, "cleaning_mode"),
        ("has_saved_map", False, "auto_recleaning"),
        ("has_temporary_map", True, "auto_rewashing"),
        ("started", True, "auto_recleaning"),
        ("cleangenius_cleaning", True, "self_clean_area"),
        ("fast_mapping", True, "wetness_level"),
        ("sweeping", True, "wetness_level"),
    ],
)
def test_disponibilite_dynamique(hd, champ, etat, nom):
    hd.status.customized_cleaning = False
    setattr(hd.status, champ, etat)
    assert not liste(hd)[nom].writable


def test_humidite_reelle_et_pas_de_hausse_globale_sur_parquet(hd):
    hd.status.customized_cleaning = False
    with pytest.raises(r.ToolError):
        r.valeur(hd, liste(hd)["wetness_level"], "27")
    hd.data.pop(r.P.WETNESS_LEVEL)
    hd.status.wetness_level = 16
    assert "wetness_level" not in liste(hd)


def test_refus_source_inconnue_et_reglage_absent(hd):
    v = liste(hd)["volume"]
    for invalide in (
        replace(v, available=False),
        replace(v, available=None),
        replace(v, source="7.2"),
        replace(v, raw=True),
        replace(v, raw=101),
        replace(v, read_only_reason="nouveau verrou"),
    ):
        resultat = r.completer(hd, [invalide])[0]
        assert not (resultat.available is True and resultat.writable)
    hd.data[r.P.CLEANING_MODE] |= 16
    assert not liste(hd)["self_clean_area"].writable


def test_reglage_natif_inchange(hd):
    _, opts = settings.read(None)
    entree = settings.find(opts, "auto_drying")
    sortie = settings.find(r.completer(hd, opts), "auto_drying")
    assert sortie is entree
    assert r.valeur(hd, sortie, "off") == 0
    hd.info.model = "autre"
    assert r.completer(hd, opts) is opts


@pytest.mark.parametrize("nom,texte", [("wetness_level", "12"), ("volume", "12")])
def test_rejet_ne_reemet_pas_et_ne_montre_pas_la_reponse_brute(hd, nom, texte):
    hd.status.customized_cleaning = False
    d = Mock()
    d.set_props.return_value = [{"code": -1, "did": "confidentiel"}]
    with pytest.raises(r.ToolError) as erreur:
        r.ecrire(d, hd, liste(hd)[nom], texte)
    assert "confidentiel" not in str(erreur.value)
    assert d.set_props.call_count == 1
    d.get_props.assert_not_called()


@pytest.mark.parametrize(
    "nom,texte,cle,brut",
    [
        ("volume", "0", "7.1", False),
        ("wetness_level", "1", "28.1", True),
        ("washing_mode", "light", "4.46", False),
    ],
)
def test_nombre_remplace_par_un_booleen_en_relecture(hd, nom, texte, cle, brut):
    hd.status.customized_cleaning = False
    d = Mock()
    d.set_props.return_value = [{"code": 0}]
    d.get_props.return_value = {cle: brut}
    with pytest.raises(r.ToolError, match="non confirmé"):
        r.ecrire(d, hd, liste(hd)[nom], texte)
    assert d.set_props.call_count == 1


@pytest.mark.parametrize(
    "retour",
    [
        {"4.23": 6403, "4.50": '[{"k":"BackWashType","v":2}]'},
        {"4.23": 5123, "4.50": '[{"k":"BackWashType","v":1}]'},
        {"4.23": 6403},
    ],
)
def test_intervalle_non_confirme_si_valeur_ou_unite_change_apres_envoi(hd, retour):
    d = Mock()
    d.set_props.return_value = [{"code": 0}]
    d.get_props.side_effect = [
        {"4.23": 5123, "4.50": '[{"k":"BackWashType","v":1}]'},
        {"4.23": 6403},
        retour,
    ]
    with pytest.raises(r.ToolError, match="non confirmé"):
        r.ecrire(d, hd, liste(hd)["self_clean_area"], "25")
    d.set_props.assert_called_once_with({PropKey(4, 23): 6403})
    d.get_props.assert_called_with([PropKey(4, 23), PropKey(4, 50)])


@pytest.mark.parametrize("ancien,nouveau,texte", [(1, 2, "on"), (2, 1, "off")])
def test_evitement_taches_n_utilise_pas_les_codes_binaires(hd, ancien, nouveau, texte):
    hd.auto_switch_data["STAIN_AVOIDANCE"] = ancien
    hd.status.stain_avoidance = ancien == 2
    v = liste(hd)["stain_avoidance"]
    assert v.writable and v.options == ["off", "on"]
    d = Mock()
    d.set_props.return_value = [{"code": 0}]
    charge = '{"k":"StainIdentify","v":' + str(nouveau) + "}"
    d.get_props.return_value = {"4.50": "[" + charge + "]"}
    assert r.ecrire(d, hd, v, texte) == nouveau
    d.set_props.assert_called_once_with({PropKey(4, 50): charge})
    d.get_props.assert_called_once_with([PropKey(4, 50)])
    with pytest.raises(r.ToolError):
        r.ecrire(d, hd, v, "1")


def test_franchissement_et_taches_sont_conditionnels(hd):
    hd.capability.clearance_leg_obstacle_crossing = True
    hd.status.ai_fluid_detection = False
    assert not liste(hd)["obstacle_crossing"].writable
    assert not liste(hd)["stain_avoidance"].writable
    hd.status.ai_fluid_detection = True
    hd.auto_switch_data["STAIN_AVOIDANCE"] = 0
    assert not liste(hd)["stain_avoidance"].writable
    hd.auto_switch_data["STAIN_AVOIDANCE"] = 1
    hd.capability.stain_recognition = True
    assert not liste(hd)["stain_avoidance"].writable


@pytest.mark.parametrize(
    "nom",
    [
        "max_suction_power",
        "carpet_boost",
        "clean_carpets_first",
        "dnd_disable_resume_cleaning",
        "dnd_disable_auto_empty",
        "dnd_reduce_volume",
        "silent_drying",
        "voice_assistant_language",
    ],
)
def test_reglage_generique_depend_de_l_etat_actuel(hd, nom):
    hd.capability.max_suction_power_extended = False
    hd.capability.carpet_recognition = True
    hd.status.carpet_recognition = False
    hd.status.carpet_avoidance = False
    hd.status.dnd = False
    hd.status.drying = True
    hd.get_property = lambda p: 0
    v = settings.Setting(nom, "switch", "off", 0, ["off", "on"], "test", True)
    d = Mock()
    inactif = r.completer(hd, [v])[0]
    assert not inactif.writable and inactif.read_only_reason
    with pytest.raises(r.ToolError):
        r.ecrire(d, hd, v, "on")
    assert not d.method_calls
    hd.status.drying = False
    hd.status.dnd = True
    hd.status.carpet_recognition = True
    hd.status.customized_cleaning = False
    hd.status.sweeping = True
    hd.get_property = lambda p: 1
    assert r.completer(hd, [v])[0].writable


@pytest.mark.parametrize(
    "lavage,detergent,permis",
    [
        (False, Detergent.INSTALLED, True),
        (True, Detergent.INSTALLED, False),
        (False, Detergent.DISABLED, False),
    ],
)
def test_detergent_interdit_pendant_lavage_ou_si_desactive(
    hd, lavage, detergent, permis
):
    hd.status.washing = lavage
    hd.status.detergent_status = detergent
    v = settings.Setting(
        "mopping_with_detergent", "switch", "off", 0, ["off", "on"], "28.52", True
    )
    assert r.completer(hd, [v])[0].writable is permis
    if not permis:
        with pytest.raises(r.ToolError):
            r.valeur(hd, v, "on")


def test_orientation_avec_et_sans_carte(hd):
    hd.capability.floor_direction_cleaning = True
    hd.status.floor_direction_cleaning_available = False
    v = settings.Setting(
        "floor_direction_cleaning", "switch", "off", 0, ["off", "on"], "test", True
    )
    piece = NS(floor_material=1, floor_direction=90, hidden=False)
    assert not r.completer(hd, [v])[0].writable
    assert r.completer(hd, [v], pieces=[piece])[0].writable
    hd.status.started = True
    assert not r.completer(hd, [v], pieces=[piece])[0].writable
    hd.status.started = False
    piece.floor_direction = None
    assert not r.completer(hd, [v], pieces=[piece])[0].writable


def test_valeur_non_confirmee_ne_reemet_pas(hd, monkeypatch):
    d = Mock()
    d.set_props.return_value = [{"code": 0}]
    d.get_props.return_value = {"7.1": 83}
    monkeypatch.setattr(settings._confirm.retry, "sleep", lambda duree: None)
    with pytest.raises(r.ToolError, match="non confirmé"):
        r.ecrire(d, hd, liste(hd)["volume"], "12")
    assert d.set_props.call_count == 1
    assert d.get_props.call_count == 5
