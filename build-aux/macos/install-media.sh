#!/bin/bash
# Run in the logged-in user's launchd domain, with no GUI and no stored passwords.
set -euo pipefail
umask 077
id=io.github.euvinicios.PodFlow.media
domain="gui/$(id -u)"
dir="$HOME/Library/Application Support/PodFlow/current/src/core"
plist="$HOME/Library/LaunchAgents/$id.plist"
mkdir -p "$HOME/Library/LaunchAgents"
test -f "$dir/media_sync.py"
/opt/homebrew/opt/python@3.14/bin/python3.14 -I "$dir/peer.py" --refresh-triggers
cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>Label</key><string>$id</string>
<key>ProgramArguments</key><array>
<string>/opt/homebrew/opt/python@3.14/bin/python3.14</string>
<string>-I</string>
<string>$dir/media_sync.py</string>
</array>
<key>StartInterval</key><integer>120</integer>
<key>RunAtLoad</key><true/>
<key>ProcessType</key><string>Background</string>
<key>StandardErrorPath</key><string>$HOME/Library/Logs/PodFlow-media.log</string>
</dict></plist>
PLIST
plutil -lint "$plist"
if launchctl print "$domain/$id" >/dev/null 2>&1; then launchctl bootout "$domain/$id"; fi
launchctl bootstrap "$domain" "$plist"
