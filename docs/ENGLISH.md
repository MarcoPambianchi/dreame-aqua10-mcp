# Dreame Aqua10 MCP

A community-maintained local stdio server for the Dreame Aqua10 Ultra Roller Complete. It provides **61 MCP tools** covering status, cleaning, schedules, room profiles, map editing, navigation, maintenance, historical sensor data, optional video and intercom.

The reference device was `dreame.vacuum.r9547a`, firmware `4.3.9_3955`, EU region. The server uses Dreamehome cloud services. No Home Assistant installation or firmware modification is required. This is an independent project.

## Try it without a robot

On Linux x86-64 install Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and a C build toolchain. Internet access is required for installation.

```bash
git clone https://github.com/MarcoPambianchi/dreame-aqua10-mcp.git
cd dreame-aqua10-mcp
./installer.sh
./dreame-mcp verifier
```

The offline check connects a real MCP client, checks the tool schemas, simulates two operations and receives a synthetic PNG. To explore a sample floor plan, download [atlas/index.html](../atlas/index.html) and open it locally. The entire demo is synthetic.

## Connect your own device

Run `./dreame-mcp compte eu` in a private terminal. Use the Linux Secret Service keyring or set `DREAME_COFFRE=systemd-user` on systems supporting `systemd-creds --user`. Your password is used for sign-in only. Session data is stored in the selected credential store. The device selector requires exactly one matching robot.

Configure the MCP client with the absolute path to the **repository launcher** `dreame-mcp` and no arguments. Example with MCPorter from the project root.

```bash
mcporter config add dreame --command "$PWD/dreame-mcp" --scope project
mcporter call dreame.get_coordination --output json
mcporter call dreame.get_pieces --args '{"profils":true}' --output json
```

The tool names and parameter values are in French. See the [full reference](OUTILS.md) or run `.venv/bin/python scripts/reference.py --json` to obtain the schemas.

- Commands default to preview. Require explicit approval before passing `appliquer=true`. Reuse the returned `version` for protected edits and verify the outcome. Never blindly repeat an unconfirmed action.
- Share the same private `DREAME_HOME` between local clients. The phone app and physical controls are independent. A local reservation cannot block them.
- Explicitly configure confirmed tile floors in your private `maison.toml`. Never use the [sample](../examples/maison.example.toml) as actual floor data.
- Native schedule edits have been tested with simulated transport. Verify the first real change in the app. Some controls depend on firmware and current mode.
- Map exports are processed 2D data. No raw LiDAR ray stream, measured 3D heights or reliable human positioning have been established.
- Optional camera and intercom require [third-party components](DEPENDANCES.md), FFmpeg, Docker for the build and a valid camera PIN. Review their terms and get consent before capturing audio or video. The repo includes integration adapters. It excludes credentials, private recordings, face galleries, model weights, third-party binaries and proprietary SDKs.

[Installation](INSTALLATION.md) · [Usage](USAGES.md) · [Media integration](MEDIAS.md) · [Validation](VALIDATION.md) · [Privacy](../SECURITY.md) · [Licensing and dependencies](DEPENDANCES.md#droits)
