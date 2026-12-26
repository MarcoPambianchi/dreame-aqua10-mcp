#!/bin/bash
# Reproduit les deux clients à partir des projets amont déjà vérifiés et installés.
# Le conteneur de compilation ne voit ni les identifiants ni le réseau.
set -euo pipefail
umask 077
racine="${DREAME_HOME:-$HOME/.local/share/dreame-aqua10-mcp}"
image=dreame-aqua10-mcp:build
camera="$racine/ha-dreame-camera/dreame_camera_bridge/bridge"
voix="$racine/dreame-vacuum-unlocked/dreame_vacuum_unlocked/pc_client"
test "$(git -C "$camera" rev-parse HEAD)" = f7d276f94327b40ce8760c6225377eef88765a1a
test "$(git -C "$voix" rev-parse HEAD)" = e03b10bba4cecd4a8a1a7a62e7eb4a77d96afcb0
git -C "$camera" diff --quiet HEAD -- Makefile xp2p_bridge.c
git -C "$voix" diff --quiet HEAD -- src lib CMakeLists.txt ../dreame_lib/flv_audio.py
travail=$(mktemp -d "$racine/construction-XXXXXXXX")
cd "$travail"
cp -r "$voix/src" "$voix/lib" "$voix/CMakeLists.txt" .
cp "$camera/Makefile" "$camera/xp2p_bridge.c" .
# v2.4.50, mêmes empreintes que fetch_sdk.sh de giogandola98.
sha256sum -c - <<'EMPREINTES'
29c338196e22e25864e9d063f51b3067e8048717a75f656624b2653fca1f589b  lib/linux/x86/Release/libapp_interface.a
acb53ad3e5d7f5659610bf397a5d46262ed29b5308792fb1040441d7fd843056  lib/linux/x86/Release/libenet-core.a
7d0225b142d070c129fa3c4e22442d9426175e89387cf2695f4e0cac840b3771  src/appWrapper.h
EMPREINTES
mkdir vendor
ln -s ../src vendor/include
ln -s ../lib/linux/x86/Release vendor/lib
# AUTO a négocié un lien sans données sur notre Aqua10. UDP est un mode du SDK.
sed -i 's/XP2P_PROTOCOL_AUTO/XP2P_PROTOCOL_UDP/g' xp2p_bridge.c src/p2p_api.c
# Ne pas lancer les deux sondes bloquantes sur le canal de direct.
# Deux vues 1280 × 720 validées en qualité standard. Le SDK reçoit son URL normale.
sed -i '/Device capability probe/,/KEY: start/{ /KEY: start/!d; };s/STREAM_TYPE_HIGH/STREAM_TYPE_STANDARD/' src/p2p_intercom.c
docker run --rm --network=none --user "$(id -u):$(id -g)" \
  -v "$travail:/src" -w /src "$image" sh -ec \
  'make xp2p_bridge && cmake -S . -B build && cmake --build build --target p2p_intercom'
for client in xp2p_bridge build/p2p_intercom; do
  cible="$racine/$(basename "$client")_udp"
  if test -f "$cible"; then cp -p "$cible" "$travail/$(basename "$client").avant"; fi
  install -m 700 "$client" "$travail/pose"
  mv "$travail/pose" "$cible"
done
