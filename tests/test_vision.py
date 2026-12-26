import queue
import wave
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import vision


def test_capture_valide_sans_micro(monkeypatch):
    appel = Mock(return_value=SimpleNamespace(returncode=0, stdout=b"\xff\xd8test\xff\xd9"))
    monkeypatch.setattr(vision, "lire_flv", lambda *a, **kw: b"FLV")
    monkeypatch.setattr(vision.subprocess, "run", appel)
    assert vision.capture("http://127.0.0.1/essai").startswith(b"\xff\xd8")
    assert "-an" in appel.call_args.args[0]
    with pytest.raises(vision.ToolError):
        vision.capture("http://127.0.0.1/essai", audio=True)


def test_proteger_la_session_existante():
    d = Mock()
    for message in (
        '{"operType":"monitor","operation":"start"}',
        '{"operType":"start","operation":"intercom"}',
        "inconnu",
    ):
        d.cloud_props.return_value = [{"key": "10001.1", "value": message}]
        with pytest.raises(vision.ToolError):
            vision.verifier_libre(d)
    d.cloud_props.return_value = [
        {"key": "10001.1", "value": '{"operation":"monitor","operType":"end"}'},
        {"key": "10001.2", "value": '{"operation":"end","operType":"intercom","status":1}'},
    ]
    vision.verifier_libre(d)
    d.action.assert_not_called()


def test_lire_flux_camera_ne_presume_pas_une_piste_audio(monkeypatch):
    from contextlib import nullcontext

    def tag(t, corps):
        return bytes([t]) + len(corps).to_bytes(3) + bytes(7) + corps + (11 + len(corps)).to_bytes(4)

    entete = b"FLV\x01\x05" + (9).to_bytes(4) + bytes(4)
    debut = entete + tag(8, b"\xaf\x00") + tag(9, b"\x17\x00init")
    frame = tag(9, b"\x17\x01video")
    rep = Mock(status_code=200)
    rep.raw.read1.side_effect = [debut[:2], debut[2:], frame[:12], frame[12:]]
    session = Mock()
    session.get.return_value = nullcontext(rep)
    monkeypatch.setattr(vision.requests, "Session", lambda: nullcontext(session))
    assert vision.lire_flv("http://127.0.0.1/essai") == debut + frame
    assert session.trust_env is False
    assert session.get.call_args.kwargs["allow_redirects"] is False
    for echec in [(debut, b""), (entete + frame[:-1], b""), (b"x" * 18, b"")]:
        rep.raw.read1.side_effect = echec
        with pytest.raises(vision.ToolError):
            vision.lire_flv("http://127.0.0.1/essai")


def test_flux_refuse_une_adresse_distante():
    for url in ("http://distant.example/a", "https://localhost", "file:///etc/hosts"):
        with pytest.raises(vision.ToolError):
            vision.lire_flv(url)


def test_une_piste_nulle_ne_signifie_pas_piece_silencieuse(monkeypatch):
    monkeypatch.setattr(vision, "lire_flv", lambda *a, **kw: b"FLV")
    rep = Mock(returncode=0, stdout=bytes(96000))
    monkeypatch.setattr(vision.subprocess, "run", Mock(return_value=rep))
    with pytest.raises(vision.ToolError, match="muette"):
        vision.capture("http://127.0.0.1/essai", audio=True)


def test_accuse_interphone():
    from pathlib import Path
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as dossier:
        tmp_path = Path(dossier)
        flv = tmp_path / "voix.flv"
        with wave.open(str(flv.with_suffix(".wav")), "wb") as w:
            w.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            w.writeframes(bytes(48000))
        proc = Mock()
        q = queue.Queue()
        q.put(f"SENT {flv} rc=0")
        vision.parler(proc, q, flv)
        proc.stdin.write.assert_called_once_with(str(flv) + "\n")
        q.put(f"SENT {flv} rc=1")
        with pytest.raises(vision.ToolError):
            vision.parler(proc, q, flv)
