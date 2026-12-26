"""Essais hors réseau, aucune commande sur le robot."""

import unittest
from contextlib import nullcontext
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import serveur as s


class TestDreame(unittest.TestCase):
    def setUp(self):
        self.d = Mock()
        dossier = s.tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        base = patch.object(s, "BASE", s.Path(dossier.name))
        base.start()
        self.addCleanup(base.stop)
        self.d.cloud_props.return_value = [{"key": "10001.1", "value": '{"operType":"end"}'}]
        self.active = s.maps.SavedMap(
            2, "Niveau A", True, [s.maps.Room(1, "Balcon", 7, hidden=True), s.maps.Room(5, "Kitchen", 4)]
        )
        for target, replacement in [
            ("robot", Mock(return_value=nullcontext(self.d))),
            ("maps.fetch", Mock(return_value=[self.active])),
            (
                "status.read",
                Mock(
                    return_value=NS(
                        values={
                            "task": "completed",
                            "state": "charging",
                            "error": "no_error",
                            "charging": "charging",
                            "status": "charging",
                        }
                    )
                ),
            ),
            (
                "settings.headless",
                Mock(
                    return_value=Mock(
                        status=NS(
                            cleaning_mode=s.lavage.Mode.SWEEPING,
                            cleangenius_cleaning=False,
                            customized_cleaning=False,
                        )
                    )
                ),
            ),
            (
                "preparer",
                Mock(
                    return_value=(
                        s.Action.START_CUSTOM,
                        [{"piid": 1, "value": 18}, {"piid": 10, "value": '{"selects":[[5,1,1,2,1]]}'}],
                    )
                ),
            ),
            ("exporter", Mock(return_value="test.json")),
            ("control.run", Mock(return_value={"sent": True})),
        ]:
            patcher = patch("serveur." + target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_pas_de_fuite_si_cloud_indisponible(self):
        with patch.object(s, "charger", side_effect=s.ToolError("indisponible")):
            with self.assertRaises(s.ToolError):
                s.get_parcours()
        self.d.action.assert_not_called()

    def test_piece(self):
        self.assertFalse(s.nettoyer("Niveau A", ["Kitchen"])["envoye"])
        self.d.action.assert_not_called()
        self.assertEqual(s.preparer.call_args.args[-1], [5])

    def test_etage_masque_inconnu_vide_doublon(self):
        for carte, noms in [
            ("Etage B", ["Kitchen"]),
            ("Niveau A", ["Balcon"]),
            ("Niveau A", ["Absent"]),
            ("Niveau A", []),
            ("Niveau A", ["Kitchen", "5"]),
        ]:
            with self.assertRaises((s.ToolError, ValueError)):
                s.nettoyer(carte, noms)
        self.d.action.assert_not_called()

    def test_preserver_tache(self):
        s.status.read.return_value = NS(values={"task": "segment_cleaning"})
        with self.assertRaises(s.ToolError):
            s.nettoyer("Niveau A", ["Kitchen"])
        self.d.action.assert_not_called()

    def test_quatre_ordres(self):
        self.d.action.return_value = {"code": 0}
        for action in ("start", "pause", "dock", "stop"):
            if action != "start":
                s.status.read.return_value = NS(
                    values={"task": "segment_cleaning", "state": "cleaning", "charging": "not_charging"}
                )
            self.assertTrue(s.piloter(action, True, ordre_direct=True)["envoye"])
            cmd = s.control.COMMANDS[action]
            self.d.action.assert_called_with(cmd.siid, cmd.aiid)

    def test_pas_de_couche_pas_de_conclusion(self):
        m = NS(
            saved_map_id=2,
            map_id=91,
            path=[NS(x=0, y=0), NS(x=1, y=2)],
            cleaning_map_data=None,
            obstacles=None,
        )
        with (
            patch.object(s, "charger", return_value=({"passage": 42}, m)),
            patch.object(s, "rendu", return_value="image"),
        ):
            v = s.get_parcours(42)
            self.assertIsNone(v["salete"])
            self.assertEqual(v["carte_id"], 2)
            self.assertEqual(v["points_trajet"], 2)
        self.d.action.assert_not_called()

    def test_photo_absente(self):
        with patch.object(s, "charger", return_value=({}, NS(obstacles={}))):
            with self.assertRaises(s.ToolError):
                s.get_photo(42, 1)
        self.d.action.assert_not_called()

    def test_obstacle_sans_secrets(self):
        ob = NS(
            type=NS(name="TOY"),
            segment="Entrée",
            segment_id=3,
            x=2,
            y=1,
            possibility=82,
            key="privé",
            file_name="privé",
        )
        self.assertNotIn("privé", str(s.observations(NS(obstacles={"1": ob}))))

    def test_nom_numerique(self):
        self.active.rooms[1].name = "1"
        self.active.rooms[1].aliases = ["Cuisine"]
        self.d.action.return_value = {"code": 0}
        s.nettoyer("Niveau A", ["Cuisine"], True)
        self.assertEqual(s.preparer.call_args.args[-1], [5])
        self.assertEqual(s.json.loads(self.d.action.call_args.args[2][1]["value"])["selects"][0][0], 5)

    def test_refus_de_retarget(self):
        s.preparer.return_value[1][1]["value"] = '{"selects":[[1,1,1,2,1]]}'
        with self.assertRaises(s.ToolError):
            s.nettoyer("Niveau A", ["5"], True)
        self.d.action.assert_not_called()

    def test_carte_modifiee(self):
        s.maps.fetch.side_effect = [[self.active], [s.maps.SavedMap(9, "Niveau A", True, self.active.rooms)]]
        with self.assertRaises(s.ToolError):
            s.nettoyer("Niveau A", ["Kitchen"], True)
        self.d.action.assert_not_called()

    def test_visite_jamais_menage(self):
        for ok in (False, True):
            s.settings.headless.return_value.capability.cruising = ok
            with self.assertRaises(s.ToolError):
                s.aller_voir("Niveau A", 1, 1, True)
            self.d.action.assert_not_called()

    def test_visite(self):
        s.preparer.return_value = (
            s.Action.START_CUSTOM,
            [{"piid": 1, "value": 23}, {"piid": 10, "value": '{"tpoint":[[1,1,0,0]]}'}],
        )
        m = NS(
            dimensions=NS(width=2, height=2, grid_size=50, left=0, top=0),
            pixel_type=s.np.array([[5, 1], [0, 255]]),
            no_go_areas=[],
        )
        with patch.object(s.maps, "map_data", return_value=m):
            for x, y in [(-1, 0), (100, 10), (55, 55), (55, 1), (1, 55)]:
                with self.assertRaises(s.ToolError):
                    s.destination(m, self.active, x, y)
        m = NS(
            map_id=2,
            dimensions=NS(width=16, height=16, grid_size=50, left=-400, top=-400),
            pixel_type=s.np.full((16, 16), 5),
            no_go_areas=[],
        )
        direct = NS(saved_map_id=2, laser_obstacles={1: NS(x=1, y=1)})
        with (
            patch.object(s.maps, "map_data", return_value=m),
            patch.object(s.maps, "live_map", return_value=direct),
        ):
            with self.assertRaises(s.ToolError):
                s.aller_voir("Niveau A", 1, 1, True)
            self.d.action.assert_not_called()
            direct.laser_obstacles = {}
            self.assertEqual(s.aller_voir("Niveau A", 1, 1)["piece"], "Kitchen")
            self.d.action.assert_not_called()
            self.d.action.return_value = {"code": -1}
            self.d.cloud_props.return_value = [{"key": "10001.1", "value": '{"operType":"end"}'}]
            self.d.get_props.return_value = {"4.20": 0}
            with self.assertRaises(s.ToolError):
                s.aller_voir("Niveau A", 1, 1, True)
            self.d.action.assert_called_once()
            self.assertEqual(s.coordination.Main(s.BASE)._lire(), {})

    def test_refus_expressement_confirme_ne_bloque_pas_la_suite(self):
        self.d.action.return_value = {"code": -1}
        for envoyer in [lambda: s.piloter("start", True), lambda: s.nettoyer("Niveau A", ["Kitchen"], True)]:
            with self.assertRaises(s.ToolError):
                envoyer()
            self.assertEqual(s.coordination.Main(s.BASE)._lire(), {})
        self.assertEqual(self.d.action.call_count, 2)

    def test_plan_superieur_alors_que_la_station_est_au_rez(self):
        self.active.current = False
        self.active.dock_room = 5
        haut = s.maps.SavedMap(4, "Etage B", True, [s.maps.Room(2, "Salle de bain d'en haut", 2)])
        s.maps.fetch.return_value = [self.active, haut]
        for f in [
            lambda: s.verifier(self.d, haut, haut.rooms),
            lambda: s.piloter("start", True),
            lambda: s.piloter("start", True, ordre_direct=True),
        ]:
            with self.assertRaisesRegex(s.ToolError, "station"):
                f()
        self.d.action.assert_not_called()
        self.assertEqual(s.coordination.Main(s.BASE)._lire(), {})
        self.assertIn("Niveau A", s.get_pieces()["conflit_station"])
        self.assertFalse(s.get_coordination()["disponible"])
        s.status.read.return_value.values.update(charging="not_charging", state="idle", status="standby")
        self.assertIsNone(s.get_pieces()["conflit_station"])
        self.assertEqual(s.verifier(self.d, haut, haut.rooms)["state"], "idle")

    def test_changement_de_carte_pendant_la_lecture_des_reglages(self):
        self.active.dock_room = 5
        rez_inactif = s.maps.SavedMap(2, "Niveau A", False, self.active.rooms, dock_room=5)
        haut = s.maps.SavedMap(4, "Etage B", True, [s.maps.Room(1, "Study", 1)])
        s.maps.fetch.side_effect = [[self.active], [rez_inactif, haut]]
        s.status.read.side_effect = [
            NS(
                values=dict(
                    state="idle",
                    status="standby",
                    task="completed",
                    error="no_error",
                    charging="not_charging",
                )
            ),
            NS(
                values=dict(
                    state="charging",
                    status="charging",
                    task="completed",
                    error="no_error",
                    charging="charging",
                )
            ),
        ]
        with self.assertRaisesRegex(s.ToolError, "station"):
            s.piloter("start", True)
        self.d.action.assert_not_called()
        self.assertEqual(s.coordination.Main(s.BASE)._lire(), {})

    def test_depart_global_avec_eau_haute_preserve_le_parquet(self):
        h = s.settings.headless.return_value.status
        h.cleaning_mode = s.lavage.Mode.SWEEPING_AND_MOPPING
        h.water_volume = NS(value=3)
        h.wetness_level = 32
        with self.assertRaises(s.ToolError):
            s.piloter("start", True)
        self.d.action.assert_not_called()
        self.assertEqual(s.coordination.Main(s.BASE)._lire(), {})
        self.d.action.return_value = {"code": 0}
        self.assertTrue(s.piloter("start", True, ordre_direct=True)["envoye"])
        self.d.action.assert_called_once()

    def test_refus_dock_ne_libere_pas_une_visite_existante(self):
        main = s.coordination.Main(s.BASE)
        cle = "b" * 32
        main.reserver(s.status.read().values, "visite", cle)
        s.status.read.return_value.values["task"] = "cruising_point"
        self.d.action.return_value = {"code": -1}
        with self.assertRaises(s.ToolError):
            s.piloter("dock", True, visite=cle)
        self.assertEqual(main._lire()["cle"], cle)

    def test_reponse_perdue_conserve_visite_et_rend_sa_cle(self):
        main = s.coordination.Main(s.BASE)
        self.d.action.side_effect = [s.CloudError("privé"), {}, {"code": False}]
        self.d.get_props.return_value = {"4.20": 0}
        for _ in range(3):
            with self.assertRaises(s.ToolError) as e:
                s.depart(self.d, self.active, self.active.rooms[1], 0, 0, s.preparer.return_value, True)
            cle = main._lire()["cle"]
            self.assertIn(cle, str(e.exception))
            self.assertNotIn("privé", str(e.exception))
            main.liberer(cle)
        self.assertEqual(self.d.action.call_count, 3)

    def test_dock_durant_depart(self):
        s.status.read.return_value = NS(values={"task": "cruising_point", "charging": "charging"})
        self.d.action.return_value = {"code": 0}
        s.piloter("dock", True, ordre_direct=True)
        self.d.action.assert_called_once_with(3, 1)

    def test_reglage_verrouille(self):
        with patch.object(
            s.settings, "read", return_value=(None, [NS(name="cle", writable=True, available=False)])
        ):
            with self.assertRaises(s.ToolError):
                s.regler("cle", "1", True)
            self.d.set_props.assert_not_called()

    def test_panne_video_fermeture(self):
        v = s.vision
        (s.BASE / "xp2p_bridge_udp").touch(mode=0o700)
        self.d.cloud_props.return_value = [{"key": "10001.1", "value": '{"operType":"end"}'}]
        with (
            patch.object(
                v, "video", side_effect=[{"productId": "p", "deviceName": "n"}, s.ToolError("hors ligne")]
            ),
            patch.object(v, "action") as a,
            patch.object(v.time, "sleep"),
        ):
            with self.assertRaises(s.ToolError):
                with v.direct(self.d, s.BASE, "xxxx", audio=True):
                    self.fail("indisponible")
            self.assertEqual(
                [(c.args[2], c.kwargs.get("operation")) for c in a.call_args_list[-2:]],
                [(2, "end"), (1, "end")],
            )

    def test_refus_pin(self):
        (s.BASE / "xp2p_bridge_udp").touch(mode=0o700)
        self.d.cloud_props.return_value = [{"key": "10001.1", "value": '{"operType":"end"}'}]
        with patch.object(s.vision, "video", return_value={"productId": "p", "deviceName": "n"}):
            self.d.action.side_effect = [{"code": 0}, {"code": -1}]
            with self.assertRaises(s.ToolError):
                with s.vision.direct(self.d, s.BASE, "xxxx"):
                    self.fail("PIN refusé")
            self.assertEqual(self.d.action.call_count, 2)

    def test_une_seule_emission(self):
        proto = Mock()
        proto._conns = {"ancienne": True}
        proto.send.return_value = None
        d = s.Aqua10(proto, {"_did": "exemple"})
        for f in [lambda: d.action(4, 1), lambda: d.set_props({s.PropKey(4, 4): 2})]:
            proto.reset_mock()
            with self.assertRaises(s.CloudError):
                f()
            self.assertEqual(proto.send.call_count, 1)
            self.assertEqual(proto.send.call_args.kwargs, {"retry_count": 0})
        self.assertFalse(s.CONTROL.idempotent_hint)

    def test_simulation_sans_ouverture(self):
        for func in [s.regarder, s.ecouter, lambda: s.piloter("start", False)]:
            self.assertTrue(func()["simulation"])
        s.robot.assert_not_called()

    def test_images_mcp_locaux_pas_de_lecture_libre(self):
        with s.tempfile.TemporaryDirectory() as rep, patch.object(s, "BASE", s.Path(rep)):
            valide = "direct-" + "a" * 32 + ".jpg"
            (s.BASE / valide).write_bytes(b"\xff\xd8photo\xff\xd9")
            (s.BASE / "camera.cred").write_bytes(b"prive")
            (s.BASE / "plan-2.png").symlink_to(s.BASE / "camera.cred")
            self.assertEqual(s.get_image(valide).to_image_content().mime_type, "image/jpeg")
            self.assertEqual(s.get_image(str(s.BASE / valide)).data, b"\xff\xd8photo\xff\xd9")
            for nom in (
                "plan-2.png",
                "camera.cred",
                "geometrie-2.json",
                "../" + valide,
                "/etc/passwd",
                "plan-3.png",
            ):
                with self.assertRaises(s.ToolError):
                    s.get_image(nom)
        s.robot.assert_not_called()

    def test_pas_de_lecture_de_chemin_par_la_visite(self):
        for nom in ("signature", "../secret", "/", "1" * 31, "f" * 32 + ".json"):
            with self.assertRaises(s.ToolError):
                s.get_arrivee(nom)
        s.robot.assert_not_called()

    def test_destination_localisation_incertaine(self):
        self.d.cloud_props.return_value = [{"key": "10001.1", "value": '{"operation":"end"}'}]
        for loc in (1, 10, -1, None, False, 0.0, 11.0):
            self.d.get_props.return_value = {"4.20": loc}
            with self.assertRaises(s.ToolError):
                s.depart(self.d, self.active, self.active.rooms[1], 1, 1, (s.Action.START_CUSTOM, []), True)
        self.d.action.assert_not_called()

    def test_luminosite_illisible(self):
        self.d.get_props.return_value = {"10001.9": {"error": -1}}
        with (
            patch.object(s, "coffre", return_value="test"),
            patch.object(s.vision, "direct", return_value=nullcontext(({}, None, None, None, "id"))),
        ):
            with self.assertRaises(s.ToolError):
                s.regarder(100, True)
            self.d.action.assert_not_called()


def test_analyse_directe_corps_sans_nouvel_appel(monkeypatch):
    monkeypatch.setattr(s.diffusion, "lire", lambda _: (b"jpg", 12))
    faux = Mock(return_value={"corps": {"vues": []}})
    monkeypatch.setattr(s.medias, "modele", faux)
    assert s.get_analyse("direct", corps=True)["recue_ms"] == 12
    faux.assert_called_once_with([b"jpg"], False, False, False, corps=True)
