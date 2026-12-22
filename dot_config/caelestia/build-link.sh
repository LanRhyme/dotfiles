set -eu
umask 077
src="$HOME/.config/caelestia"
out="$HOME/.cache/caelestia/cliplink"
mkdir -p "$out"
if [ -x "$out/clip-watch" ] && [ -s "$out/ClipLink.jar" ] &&
   [ "$out/clip-watch" -nt "$src/clip-watch.c" ] && [ "$out/ClipLink.jar" -nt "$src/ClipLink.java" ] &&
   [ "$out/ClipLink.jar" -nt "$src/build-link.sh" ]; then exit 0; fi
mkdir -p "$HOME/tmp"
dir=$(mktemp -d "$HOME/tmp/clipbuild.XXXXXXXX")
cd "$dir"
cp "$src/ClipLink.java" "$src/clip-watch.c" .
xml=/usr/share/qt6/wayland/protocols/wlr-data-control/wlr-data-control-unstable-v1.xml
wayland-scanner client-header "$xml" control.h
wayland-scanner private-code "$xml" control.c
cc -O2 -Wall -D_GNU_SOURCE -o clip-watch clip-watch.c control.c -lwayland-client
sdk="$HOME/Android/Sdk"
jar="$sdk/platforms/android-37/android.jar"
javac -source 17 -target 17 -classpath "$jar" -d . ClipLink.java
"$sdk/build-tools/36.1.0/d8" --min-api 33 --lib "$jar" --output ClipLink.jar ClipLink*.class
install -m700 clip-watch "$out/clip-watch"
install -m600 ClipLink.jar "$out/ClipLink.jar"
