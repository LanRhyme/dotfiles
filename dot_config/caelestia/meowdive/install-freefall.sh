#!/usr/bin/env bash
# Reinstall the reviewed freefall-bin 0.20.0-1 payload without system-wide changes
set -euo pipefail
[[ $(uname -m) == x86_64 ]] || exit 1
version=0.20.0
sha256=2b180753d37e1a44f1b29a411d7fca15a6da9f38cf4e62f2c9f7db74ce68431d
name=freefall-v$version-linux-x86_64
dest="$HOME/.local/opt/freefall/$version"
mkdir -p "$HOME/tmp" "$(dirname "$dest")"
work=$(mktemp -d "$HOME/tmp/freefall.XXXXXXXX")
trap 'rm -r -- "$work"' EXIT
if (( $# == 1 )); then
    cp -- "$1" "$work/release.tar.gz"
else
    curl -qfsSL --proto '=https' --retry 2 --max-time 180 \
        "https://github.com/colonelpanic8/freefall/releases/download/v$version/$name.tar.gz" \
        -o "$work/release.tar.gz"
fi
cd "$work"
printf '%s  release.tar.gz\n' "$sha256" | sha256sum -c -
tar -xzf release.tar.gz --no-same-owner
cd "$name"
mkdir "$work/bundle"
install -m755 freefall freefall-rtc freefall-wayland "$work/bundle/"
install -m644 README.md LICENSE Inter-LICENSE.txt KaTeX-fonts-LICENSE.txt "$work/bundle/"
if [[ -e $dest ]]; then
    diff -qr "$work/bundle" "$dest"
else
    mv -T "$work/bundle" "$dest"
fi
