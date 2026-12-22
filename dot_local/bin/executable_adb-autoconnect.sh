#!/usr/bin/env bash
# ADB Auto-Connect daemon over Tailscale for K60 and OnePlus Pad

DEVICES=(
    "100.127.72.106:5555" # Redmi K60
    "100.107.36.2:5555"   # OnePlus Pad 2 Pro
)

connect_device() {
    local target="$1"
    local host="${target%:*}"
    local port="${target#*:}"

    # Handle and recover from stale/offline states
    if adb devices 2>/dev/null | grep -E -q "^${target}[[:space:]]+(offline|unauthorized)"; then
        adb disconnect "$target" >/dev/null 2>&1
        sleep 1
    fi

    # Check if device is already connected and recognized normally
    if adb devices 2>/dev/null | grep -E -q "^${target}[[:space:]]+device"; then
        return 0
    fi

    # Probe port accessibility before running adb connect to avoid blocking
    if nc -z -w 2 "$host" "$port" >/dev/null 2>&1; then
        adb connect "$target" >/dev/null 2>&1
    fi
}

# The reverse bridge accepts exactly one connection, so never probe it with nc.
connect_15t() {
    local pid target=127.0.0.1:15555
    pid=$(ss -Hltnp 'sport = :15555' | sed -nE 's/.*127[.]0[.]0[.]1:15555 .*pid=([0-9]+),.*/\1/p')
    [[ $pid =~ ^[0-9]+$ && -r /proc/$pid/cmdline ]] || return 0
    grep -Fxzq "$HOME/.local/bin/oneplus-adb-bridge" "/proc/$pid/cmdline" || return 0
    if adb devices | awk -v t="$target" '$1 == t && $2 == "offline" {found=1} END {exit !found}'; then
        timeout 5 adb disconnect "$target" >/dev/null 2>&1
    fi
    timeout 20 adb connect "$target" >/dev/null 2>&1
}

main() {
    while true; do
        connect_15t
        for dev in "${DEVICES[@]}"; do
            connect_device "$dev"
        done
        sleep 10
    done
}

main
