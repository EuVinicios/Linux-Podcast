#!/bin/bash
# Run on Linux after provisioning the native Mac host.
set -euo pipefail
cd "$(dirname "$0")/../.."
target=${1:?Informe usuario@IP-Tailscale-do-Mac}
python3 -c 'from src.core.tailnet import ssh; import sys; ssh(sys.argv[1])' "$target"
units="$HOME/.config/systemd/user"
lib="$HOME/.local/lib/podflow-mac"
mkdir -p "$units" "$lib"
remote=(ssh -T -oBatchMode=yes -oStrictHostKeyChecking=yes -oConnectTimeout=10 "$target")
"${remote[@]}" "bash -c '$(cat build-aux/macos/install-keychain.sh)'" < build-aux/macos/Keychain.m
"${remote[@]}" '
    set -eu
    umask 077
    mkdir -p "$HOME/.local/lib/podflow-mac"
    cd "$HOME/.local/lib/podflow-mac"
    test -f "$HOME/Applications/PodFlow.app/Contents/Resources/updates.py"
    cat > updates.py.new
    /usr/bin/python3 -I -m py_compile updates.py.new
    mv updates.py.new updates.py
    /usr/bin/python3 -IB updates.py agent
' < build-aux/macos/updates.py
install -m 600 build-aux/macos/updates.py "$lib/"
cat > "$units/podflow-mac-update.service" <<UNIT
[Unit]
Description=Enviar a instalação do PodFlow para o Mac via Tailscale
ConditionPathExists=%h/.local/share/podflow/podflow/config.py

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -IB %h/.local/lib/podflow-mac/updates.py send $target
TimeoutStartSec=3min
UMask=0077
UNIT
cat > "$units/podflow-mac-update.path" <<'UNIT'
[Unit]
Description=Detectar novas instalações do PodFlow

[Path]
PathChanged=%h/.local/share/podflow/.installed

[Install]
WantedBy=default.target
UNIT
cat > "$units/podflow-mac-update.timer" <<'UNIT'
[Unit]
Description=Repetir atualizações pendentes do PodFlow quando o Mac voltar

[Timer]
OnStartupSec=45s
OnUnitInactiveSec=3min
AccuracySec=10s

[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now podflow-mac-update.path podflow-mac-update.timer
systemctl --user start podflow-mac-update.service
