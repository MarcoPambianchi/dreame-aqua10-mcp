"""Essais réels FFmpeg sur mires synthétiques sans réseau ni GPU."""

import subprocess
from unittest.mock import Mock

import pytest

import medias


def mire():
    return subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=192x108:rate=12",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono",
            "-t",
            "1.5",
            "-vcodec",
            "libx264",
            "-threads",
            "1",
            "-c:a",
            "aac",
            "-f",
            "flv",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
    ).stdout


def test_mp4_video_et_images_sans_son():
    flux = mire()
    assert medias.pistes(flux)["paquets_video"] >= 18
    mp4 = medias.clip(flux)
    sondage = subprocess.run(
        ["ffprobe", "-loglevel", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", "pipe:0"],
        input=mp4,
        capture_output=True,
        check=True,
    )
    assert sondage.stdout.strip() == b"video"
    for fmt, contenu in [("flv", flux), ("mp4", mp4)]:
        r, photos = medias.echantillons(contenu, 16, fmt=fmt)
        assert r["images_recues"] == 18
        assert [t for t, p in photos] == sorted(set(t for t, p in photos))
        assert len(photos) == 16 and all(
            p.startswith(b"\xff\xd8") and p.endswith(b"\xff\xd9") for t, p in photos
        )


def test_piste_nulle_ou_manquante_jamais_transcrite(monkeypatch):
    appel = Mock()
    monkeypatch.setattr(medias, "transcrire", appel)
    for f in (mire(), b""):
        res = medias.reponse(f, 3)
        assert res["texte_entendu"] is None and res["erreur_ecoute"]
    appel.assert_not_called()


def test_une_transcription_sans_ecriture(monkeypatch):
    session = Mock()
    client = session.return_value
    client.get.return_value.status_code = 200
    client.get.return_value.json.return_value = {"charge": True}
    client.post.return_value.status_code = 200
    client.post.return_value.json.return_value = {"text": " Bonjour "}
    from contextlib import nullcontext

    monkeypatch.setattr(medias.requests, "Session", lambda: nullcontext(client))
    import io
    import wave

    f = io.BytesIO()
    with wave.open(f, "wb") as wf:
        wf.setparams((1, 2, 16000, 0, "NONE", "PCM"))
        wf.writeframes(b"\0\1" * 16000)
    r = medias.transcrire(f.getvalue())
    assert r["texte_entendu"] == "Bonjour" and r["secondes_decodables"] == 1
    assert not client.trust_env and not client.post.call_args.kwargs["allow_redirects"]
    client.get.return_value.json.return_value = {"charge": False}
    with pytest.raises(medias.ToolError):
        medias.transcrire(f.getvalue())


def test_modele_corps_optionnel_meme_image_et_echec_isole(monkeypatch):
    def reponse():
        return Mock(stdout=b'{"vues":[]}')

    appel = Mock(side_effect=[reponse(), reponse(), reponse(), reponse(), OSError()])
    monkeypatch.setattr(medias.subprocess, "run", appel)
    assert "corps" not in medias.modele([b"abc"])
    assert medias.modele([b"abc"], corps=True)["corps"]["vues"] == []
    assert appel.call_args_list[1].kwargs["input"] == appel.call_args_list[2].kwargs["input"]
    assert "--corps" in appel.call_args.args[0]
    r = medias.modele([b"abc"], corps=True)
    assert r["vues"] == [] and r["corps"]["indisponible"]
