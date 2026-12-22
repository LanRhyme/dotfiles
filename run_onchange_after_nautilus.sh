#!/usr/bin/env bash
set -eu
command -v gsettings >/dev/null || exit 0
schema=org.gnome.nautilus.preferences
gsettings list-schemas | grep -Fxq "$schema" || exit 0
gsettings set "$schema" show-directory-item-counts never
gsettings set "$schema" thumbnail-limit 'uint64 20'
