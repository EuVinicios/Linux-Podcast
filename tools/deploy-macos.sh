#!/bin/bash
# Install or update the same sources on Linux and a paired Apple Silicon Mac.
set -euo pipefail
cd "$(dirname "$0")/.."
mac=${1:?Informe usuario@IP-Tailscale-do-Mac}
linux="$(id -un)@$(tailscale ip -4)"
python3 -c 'import sys; from src.core.tailnet import ssh; [ssh(t) for t in sys.argv[1:]]' "$mac" "$linux"
remote=(ssh -oBatchMode=yes -oStrictHostKeyChecking=yes -oConnectTimeout=10 "$mac")
# An existing pair keeps its database and uses the same queue as automatic updates.
if "${remote[@]}" 'test -f ~/Applications/PodFlow.app/Contents/Resources/updates.py && test -s ~/.local/share/podflow/podflow.db'; then
    build-aux/macos/enable-updates.sh "$mac"
    make install PREFIX="$HOME/.local"
    exit 0
fi
stage=$("${remote[@]}" 'mktemp -d "$HOME/Library/Caches/PodFlow-install.XXXXXXXX"')
[[ $stage =~ ^/Users/[a-zA-Z0-9._-]+/Library/Caches/PodFlow-install\.[a-zA-Z0-9]+$ ]]
trap '"${remote[@]}" "rm -rf -- $stage"' EXIT
tar --exclude=__pycache__ -czf - src data/icons build-aux/macos | "${remote[@]}" "cd $stage && tar xzf -"
"${remote[@]}" "cd $stage; export PATH=/opt/homebrew/bin:\$PATH; bash -s" <<'BUILD'
set -euo pipefail
export HOMEBREW_NO_AUTO_UPDATE=1
while read -r formula; do
    if ! brew list --versions "$formula" >/dev/null; then brew install "$formula"; fi
done < build-aux/macos/formulae.txt
bash build-aux/macos/install-keychain.sh < build-aux/macos/Keychain.m
./build-aux/macos/build.sh
mkdir -p ~/Applications
app="$HOME/Applications/PodFlow.app"
if [[ -d $app ]]; then
    test "$(defaults read "$app/Contents/Info" CFBundleIdentifier)" = io.github.euvinicios.PodFlow
    backup="$HOME/Library/Caches/PodFlow-$(date +%s).app.previous"
    mv "$app" "$backup"
fi
mv PodFlow.app "$app" || { [[ ! -d ${backup:-} ]] || mv "$backup" "$app"; exit 1; }
BUILD
make install PREFIX="$HOME/.local"
python3 -I src/core/peer.py --refresh-triggers
if "${remote[@]}" 'test ! -e ~/.local/share/podflow/podflow.db'; then
    file="$HOME/.local/share/podflow/enroll.py"
    install -m600 build-aux/macos/enroll.py "$file"
    result=0
    "${remote[@]}" "open -nW ~/Applications/PodFlow.app --args --pair $linux && test -s ~/.local/share/podflow/podflow.db" || result=$?
    unlink "$file"
    if [[ $result != 0 ]]; then echo "Falha no pareamento. Consulte ~/Library/Logs/PodFlow.log no Mac."; exit 1; fi
fi
build-aux/macos/enable-updates.sh "$mac"
"${remote[@]}" 'set -eu
    for i in {1..180}; do
        test ! -L "$HOME/Library/Application Support/PodFlow/current" || exit 0
        sleep 2
    done
    echo "Consulte ~/Library/Logs/PodFlow-updates.log no Mac." >&2
    exit 1'
"${remote[@]}" "$stage/build-aux/macos/install-media.sh"
"${remote[@]}" 'if ! pgrep -x PodFlow >/dev/null; then open ~/Applications/PodFlow.app; fi'
