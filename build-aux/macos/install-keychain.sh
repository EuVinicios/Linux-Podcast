#!/bin/bash
set -euo pipefail
umask 077
dir="$HOME/.local/lib/podflow-mac"
mkdir -p "$dir"
helper="$dir/PodFlowKeychain"
if [[ ! -e $helper ]]; then
    clang -fobjc-arc -O2 -framework Foundation -framework Security -x objective-c - -o "$helper.new"
    codesign --force --sign - --identifier io.github.euvinicios.PodFlow.keychain "$helper.new"
    mv "$helper.new" "$helper"
fi
codesign --verify --strict "$helper"
