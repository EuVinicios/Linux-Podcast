#!/bin/bash
# Build inside a private staging directory on the target Mac.
set -euo pipefail
cd "$(dirname "$0")/../.."
prefix=$(brew --prefix)
py="$prefix/opt/python@3.14/bin/python3.14"
"$py" -c 'import src; from gi.repository import Adw, Gst; Gst.init(None); assert Adw.get_minor_version() >= 9 and Gst.ElementFactory.find("playbin3")'
app="$PWD/PodFlow.app"
res="$app/Contents/Resources"
mkdir -p "$app/Contents/MacOS" "$res/data"
cp -R src "$res/"
cp -R data/icons "$res/data/"
cp build-aux/macos/{host,updates}.py "$res/"
find "$res" -name __pycache__ -prune -exec rm -rf {} +
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' src/config.py)
cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>io.github.euvinicios.PodFlow</string>
<key>CFBundleExecutable</key><string>PodFlow</string>
<key>CFBundleName</key><string>PodFlow</string>
<key>CFBundleVersion</key><string>$version</string>
<key>CFBundleShortVersionString</key><string>$version</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleIconFile</key><string>PodFlow.icns</string>
<key>NSHighResolutionCapable</key><true/>
<key>LSApplicationCategoryType</key><string>public.app-category.entertainment</string>
</dict></plist>
PLIST
mkdir -p PodFlow.iconset
for size in 16 32 128 256 512; do
    for scale in 1 2; do
        suffix=""; if [[ $scale == 2 ]]; then suffix="@2x"; fi
        rsvg-convert -w $((size * scale)) -h $((size * scale)) \
            data/icons/hicolor/scalable/apps/io.github.euvinicios.PodFlow.svg \
            > "PodFlow.iconset/icon_${size}x${size}${suffix}.png"
    done
done
iconutil -c icns PodFlow.iconset -o "$res/PodFlow.icns"
clang -fobjc-arc -O2 -framework AppKit -framework UserNotifications -framework MediaPlayer -framework IOKit \
    -DBREW="\"$prefix\"" -DPYTHON_BIN="\"$py\"" $("$py-config" --includes) \
    build-aux/macos/PodFlow.m -L"$prefix/opt/python@3.14/Frameworks/Python.framework/Versions/3.14/lib" \
    -lpython3.14 -o "$app/Contents/MacOS/PodFlow"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
