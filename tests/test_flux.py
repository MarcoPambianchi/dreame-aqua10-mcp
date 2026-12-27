"""Le seul émetteur du test est une mire FLV sur l'interface de bouclage."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Event, Thread
from time import monotonic
from unittest.mock import Mock

import pytest

import flux
import serveur as s
from test_medias import mire


@contextmanager
def boucle(video):
    fini = Event()

    class Vue(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "video/x-flv")
            self.end_headers()
            self.wfile.write(video)
            self.wfile.flush()
            fini.wait(9)

    with HTTPServer(("127.0.0.1", 0), Vue) as local:
        t = Thread(target=local.handle_request, daemon=True)
        local.timeout = 9
        t.start()
        try:
            yield "http://127.0.0.1:" + str(local.server_port) + "/ipc.flv"
        finally:
            fini.set()
            t.join(10)


def lire_trame(base, video):
    with ThreadPoolExecutor(max_workers=1) as t, boucle(video) as url:
        keep = Mock()
        f = t.submit(flux.diffuser, base, url, 10, keep)
        debut = monotonic()
        while monotonic() - debut < 6 and not f.done():
            try:
                img, ms = flux.lire(base)
                break
            except s.ToolError:
                Event().wait(0.05)
        else:
            raise AssertionError("trame en direct absente")
        assert s.get_image("direct").data.startswith(b"\xff\xd8")
        copie = s.get_vue()
        assert s.get_image(copie["jpeg"]).data.endswith(b"\xff\xd9")
        assert copie["recue_ms"] >= ms
        assert s.arreter_flux(True)["arret_demande"]
        fin = f.result(timeout=8)
        keep.assert_not_called()
        assert fin["fin"] == "arrêt demandé" and fin["image_decodee"]
    return fin, img


def test_direct_partage_et_fin_sans_relecture_perimee(monkeypatch, tmp_path):
    monkeypatch.setattr(s, "BASE", tmp_path)
    with pytest.raises(s.ToolError):
        s.get_image("direct")
    fin, img = lire_trame(tmp_path, mire())
    assert fin["micro"] is False and img.startswith(b"\xff\xd8")
    with pytest.raises(s.ToolError):
        s.get_image("direct")
    with pytest.raises(s.ToolError):
        s.arreter_flux(True)
    assert not list(tmp_path.glob("actif-*"))


@pytest.mark.parametrize("externe", [False, True])
def test_led_restitution_et_intervention_humaine(monkeypatch, externe):
    val = ["101"]
    d = Mock()
    d.get_props.side_effect = lambda *args: {"10001.9": val[0]}

    def action(*args, value):
        val[0] = value

    monkeypatch.setattr(s.vision, "action", action)
    with pytest.raises(ValueError):
        with s.eclairage(d, "session", 100):
            assert val[0] == "100"
            if externe:
                val[0] = "40"
            raise ValueError
    assert val[0] == ("40" if externe else "101")


def test_flux_et_led_simulation_sans_robot(monkeypatch):
    robot = Mock()
    monkeypatch.setattr(s, "robot", robot)
    assert s.flux_video(20, 100)["simulation"]
    assert s.arreter_flux()["simulation"]
    for args in [(0, 50), (123, 80), (60, 20)]:
        with pytest.raises(s.ToolError):
            s.flux_video(*args, appliquer=True)
    robot.assert_not_called()


def test_arret_avant_pont_et_cle(monkeypatch, tmp_path):
    import queue

    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", Mock(side_effect=AssertionError))
    with flux.canal(tmp_path, "visite") as etat:
        assert s.get_coordination()["flux_local"]
        with pytest.raises(s.ToolError):
            s.arreter_flux(True)
        with pytest.raises(s.ToolError):
            s.arreter_flux(True, visite="tiers")
        s.arreter_flux(True, visite="visite")
        with pytest.raises(s.vision.ArretFlux):
            s.vision.attendre_pont(queue.Queue(), etat[1])
        with pytest.raises(s.vision.ArretFlux):
            with s.vision.direct(Mock(), tmp_path, "", arret=etat[1]):
                pytest.fail("caméra ouverte")
        assert not flux.diffuser(tmp_path, None, 10, None, ouvert=etat)["image_decodee"]


def test_trame_perimee(tmp_path):
    import os

    with flux.canal(tmp_path) as (dossier, _):
        fichier = dossier / "vue.jpg"
        fichier.write_bytes(b"\xff\xd8test\xff\xd9")
        os.utime(fichier, (1, 1))
        with pytest.raises(s.ToolError, match="figée"):
            flux.lire(tmp_path)


@pytest.mark.parametrize("erreur", [s.CloudError, s.ToolError])
def test_phrase_deja_transmise_ne_pas_repeter(tmp_path, monkeypatch, erreur):
    from contextlib import nullcontext

    @contextmanager
    def pont(*args, **kwargs):
        yield {"LIVE_URL": "http://127.0.0.1/ipc.flv"}, None, None, None, "sid"
        raise erreur("détail à ne pas relayer")

    monkeypatch.setattr(s.medias, "verifier_ecoute", Mock())
    monkeypatch.setattr(s, "BASE", tmp_path)
    monkeypatch.setattr(s, "robot", lambda **kwargs: nullcontext(Mock()))
    monkeypatch.setattr(s, "coffre", Mock(return_value=""))
    monkeypatch.setattr(s, "acces_direct", Mock())
    monkeypatch.setattr(s.vision, "direct", pont)
    monkeypatch.setattr(s.vision, "preparer_voix", Mock())
    monkeypatch.setattr(s.vision, "parler", Mock())
    monkeypatch.setattr(s.vision, "lire_flv", Mock(return_value=b""))
    for r in [s.dialoguer("Bonjour", appliquer=True), s.parler("Bonjour", True)]:
        assert r["transmis"] and "Ne pas répéter" in str(r) and "détail" not in str(r)
    assert s.vision.parler.call_count == 2


def test_pas_de_camera_sur_statut_manuel_malgre_lavage(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(s, "BASE", tmp_path)
    v = {
        "state": "washing",
        "status": "remote_control",
        "task": "completed",
        "charging": "charging",
        "error": "no_error",
    }
    monkeypatch.setattr(s.status, "read", lambda *a: SimpleNamespace(values=v))
    with pytest.raises(s.ToolError):
        s.acces_direct(Mock(), None)
