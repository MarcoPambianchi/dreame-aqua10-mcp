"""Exécute le script dans une maison jetable, avec les seuls programmes autorisés au test."""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "construire-xp2p.sh"


def executable(chemin, contenu):
    chemin.write_text("#!/bin/bash\nset -eu\n" + contenu)
    chemin.chmod(0o700)


@pytest.fixture
def atelier(tmp_path):
    binaires = tmp_path / "bin"
    binaires.mkdir()
    for commande in (
        "basename",
        "cp",
        "grep",
        "id",
        "install",
        "ln",
        "mkdir",
        "mktemp",
        "mv",
        "sed",
    ):
        (binaires / commande).symlink_to(Path("/usr/bin") / commande)
    executable(
        binaires / "git",
        """
case "$3" in
  rev-parse)
    case "$2" in
      */bridge) echo f7d276f94327b40ce8760c6225377eef88765a1a ;;
      */pc_client) echo e03b10bba4cecd4a8a1a7a62e7eb4a77d96afcb0 ;;
      *) exit 2 ;;
    esac ;;
  diff) test "$4" = --quiet ;;
  *) exit 3 ;;
esac
""",
    )
    racine = tmp_path / ".local/share/dreame-aqua10-mcp"
    cam = racine / "ha-dreame-camera/dreame_camera_bridge/bridge"
    son = racine / "dreame-vacuum-unlocked/dreame_vacuum_unlocked/pc_client"
    cam.mkdir(parents=True)
    (son / "src").mkdir(parents=True)
    lib = son / "lib/linux/x86/Release"
    lib.mkdir(parents=True)
    for nom in ("libapp_interface.a", "libenet-core.a"):
        (lib / nom).write_text("factice")
    (son / "src/appWrapper.h").write_text("factice")
    (son / "CMakeLists.txt").touch()
    (cam / "Makefile").touch()
    for code in (cam / "xp2p_bridge.c", son / "src/p2p_api.c"):
        code.write_text("XP2P_PROTOCOL_AUTO\n")
    (son / "src/p2p_intercom.c").write_text(
        "// Device capability probe\nsonde_bloquante();\n// KEY: start\nSTREAM_TYPE_HIGH\n"
    )
    for nom in ("xp2p_bridge_udp", "p2p_intercom_udp"):
        (racine / nom).write_text("avant")
    env = {"HOME": str(tmp_path), "PATH": str(binaires), "LC_ALL": "C"}
    return racine, binaires, env


def test_sdk_non_conforme_arret_avant_compilation(atelier):
    racine, binaires, env = atelier
    (binaires / "sha256sum").symlink_to("/usr/bin/sha256sum")
    executable(binaires / "docker", 'echo erreur > "$HOME/docker-appele"')
    r = subprocess.run(
        ["/bin/bash", SCRIPT],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert r.returncode != 0 and "FAILED" in r.stdout
    assert not (binaires.parent / "docker-appele").exists()
    for nom in ("xp2p_bridge_udp", "p2p_intercom_udp"):
        assert (racine / nom).read_text() == "avant"


def test_deux_clients_udp_qualite_et_sauvegarde(atelier):
    racine, binaires, env = atelier
    # Uniquement pour ce jeu factice. Aucun accès au SDK installé ou à Docker.
    executable(
        binaires / "sha256sum",
        'test "$1" = "-c"\ntest "$(grep -c -E "^[a-f0-9]{64}  " )" = 3',
    )
    executable(
        binaires / "docker",
        """
test "$1 $2 $3" = 'run --rm --network=none'
test "$4" = --user
test "$5" = "$(id -u):$(id -g)"
test "$6" = -v
test "$7" = "$PWD:/src"
test "$8 $9" = '-w /src'
test "${10}" = dreame-aqua10-mcp:build
test -f vendor/include/appWrapper.h
test -f vendor/lib/libapp_interface.a
grep -qx XP2P_PROTOCOL_UDP xp2p_bridge.c
grep -qx XP2P_PROTOCOL_UDP src/p2p_api.c
grep -qx STREAM_TYPE_STANDARD src/p2p_intercom.c
grep -q 'KEY: start' src/p2p_intercom.c
if grep -q sonde_bloquante src/p2p_intercom.c; then exit 8; fi
mkdir build
echo camera > xp2p_bridge
echo interphone > build/p2p_intercom
""",
    )
    subprocess.run(["/bin/bash", SCRIPT], env=env, timeout=10, check=True)
    (travail,) = racine.glob("construction-*")
    for nom, contenu in (("xp2p_bridge", "camera"), ("p2p_intercom", "interphone")):
        client = racine / (nom + "_udp")
        assert client.read_text().strip() == contenu
        assert client.stat().st_mode & 0o777 == 0o700
        assert (travail / (nom + ".avant")).read_text() == "avant"
    assert not (travail / "pose").exists()
