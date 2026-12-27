# Dreame Aqua10 MCP

A community-maintained local stdio server for the Dreame Aqua10 Ultra Roller Complete. It provides **61 MCP tools** covering status, cleaning, schedules, room profiles, map editing, navigation, maintenance, historical sensor data, optional video and intercom.

The reference device was `dreame.vacuum.r9547a`, firmware `4.3.9_3955`, EU region. The server uses Dreamehome cloud services. No Home Assistant installation or firmware modification is required. This is an independent project.

**[Download the Linux ZIP](https://github.com/MarcoPambianchi/dreame-aqua10-mcp/releases/latest/download/Dreame-Aqua10-MCP.zip)** · [Release files](https://github.com/MarcoPambianchi/dreame-aqua10-mcp/releases/latest) · [Permission to use](../LICENSE)

## Try it without a robot

On Linux x86-64 install Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and a C build toolchain. Internet access is required for installation. If you downloaded the ZIP, extract it, enter the extracted folder and skip the first two commands. Git is still needed for dependencies.

```bash
git clone https://github.com/MarcoPambianchi/dreame-aqua10-mcp.git
cd dreame-aqua10-mcp
./installer.sh
./dreame-mcp verifier
./dreame-mcp outils
./dreame-mcp appel regarder
```

The offline check connects a real MCP client, checks the tool schemas, simulates two operations and receives a synthetic PNG. To explore a sample floor plan, download [atlas/index.html](../atlas/index.html) and open it locally. The entire demo is synthetic.

## Connect your own device

Test the credential store with `./dreame-mcp verifier --coffre`. It writes, reads and removes a separate temporary entry. Run `./dreame-mcp compte eu` in a private terminal. Use the Linux Secret Service keyring or set `DREAME_COFFRE=systemd-user` on systems supporting `systemd-creds --user`. Your password is used for sign-in only. Session data is stored in the selected credential store. The device selector requires exactly one matching robot.

You can operate all tools without an AI assistant. The built-in terminal client speaks to the same server. Run these read-only commands after signing in.

```bash
./dreame-mcp appel get_etat
./dreame-mcp appel get_coordination
./dreame-mcp appel get_pieces '{"profils":true}'
./dreame-mcp appel get_programmes
./dreame-mcp outils nettoyer
```

In terminal mode, preview a command by default. After reviewing the preview, use the separate flag `--appliquer` to issue a real command. Never put `"appliquer":true` in a terminal JSON argument. To avoid placing private values on the command line, pass `-` instead of JSON and supply the JSON on standard input.

Configure the MCP client with the absolute path to the **repository launcher** `dreame-mcp` and no arguments. Example with MCPorter from the project root.

```bash
mcporter config add dreame --command "$PWD/dreame-mcp" --scope project
mcporter call dreame.get_coordination --output json
mcporter call dreame.get_pieces --args '{"profils":true}' --output json
```

## Optional CPU models, camera and intercom

On Linux x86-64 with FFmpeg, `./installer.sh --ia` also downloads French Piper speech synthesis, Vosk transcription and a NanoDet object detector. See the [third-party terms](DEPENDANCES.md). Run `./dreame-mcp --ia verifier` and pass `["--ia"]` as the MCP launch arguments. The models run on the CPU. No GPU, private home automation system or external inference service is required. The camera and intercom still need a separate build.

After reviewing the [camera prerequisites](MEDIAS.md), install Docker, FFmpeg and ffprobe. Run `./preparer-xp2p.sh` then `./dreame-mcp camera` to store your own four-digit PIN. Run `./dreame-mcp --ia appel dialoguer '{"texte":"Bonjour"}'` to simulate an intercom request. A successful simulation does not establish a real call or test the PIN. Only use the camera and microphone with consent.

## Limitations

The tool names and parameter values are in French. See the [full reference](OUTILS.md) or run `.venv/bin/python scripts/reference.py --json` to obtain the schemas.

- Commands default to preview. Require explicit approval before passing `appliquer=true`. Reuse the returned `version` for protected edits and verify the outcome. Never blindly repeat an unconfirmed action.
- Share the same private `DREAME_HOME` between local clients. The phone app and physical controls are independent. A local reservation cannot block them.
- Explicitly configure confirmed tile floors in your private `maison.toml`. Never use the [sample](../examples/maison.example.toml) as actual floor data.
- Native schedule edits have been tested with simulated transport. Verify the first real change in the app. Some controls depend on firmware and current mode.
- Map exports are processed 2D data. No raw LiDAR ray stream, measured 3D heights or reliable human positioning have been established.
- Optional camera and intercom require [third-party components](DEPENDANCES.md), FFmpeg, Docker for the build and a valid camera PIN. Review their terms and get consent before capturing audio or video. The repo includes integration adapters. It excludes credentials, private recordings, face galleries, model weights, third-party binaries and proprietary SDKs.

[Installation](INSTALLATION.md) · [Usage](USAGES.md) · [Media integration](MEDIAS.md) · [Validation](VALIDATION.md) · [Privacy](../SECURITY.md) · [Licensing and dependencies](DEPENDANCES.md#droits)
