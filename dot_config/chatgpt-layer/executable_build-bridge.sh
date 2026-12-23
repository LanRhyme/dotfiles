#!/bin/bash
# Local rebuild for the ChatGPT-only XWayland bridge
set -euo pipefail
mkdir -p "$HOME/tmp"
work=$(mktemp -d "$HOME/tmp/chatgpt-layer-build.XXXXXXXX")
export TMPDIR="$work" CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_DEV_OPT_LEVEL=1
git clone --depth=1 --branch v0.8.3 https://github.com/Supreeeme/xwayland-satellite.git "$work/src"
cd "$work/src"
test "$(git rev-parse HEAD)" = b83eab900644e4c7c77982ce3d44cb490f0c5e1d
git apply "$HOME/.config/chatgpt-layer/satellite.patch"
cargo build --locked --features systemd -j 5
mkdir -m700 "$work/test-runtime"
XDG_RUNTIME_DIR="$work/test-runtime" cargo test --locked -j 5 --lib server::tests
dest="$HOME/.local/opt/chatgpt-layer"
install -d "$dest"
install -m644 LICENSE "$dest/"
install -m755 target/debug/xwayland-satellite "$dest/xwayland-satellite.new"
mv "$dest/xwayland-satellite.new" "$dest/xwayland-satellite"
