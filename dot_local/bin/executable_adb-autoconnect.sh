#!/usr/bin/env bash
# ADB Auto-Connect daemon over Tailscale for K60 and OnePlus Pad

DEVICES=(
    "100.127.72.106:5555" # Redmi K60
)

# Keep the tablet on its own schedule. ADB may still say "device" on a stalled TCP stream.
PAD=100.107.36.2:5555
pad_failures=0
pad_transport=
pad_next_reset=0
pad_notice=

pad_log() {
    if [[ "$pad_notice" != "$1" ]]; then
        printf '平板远程 ADB · %s\n' "$1"
        pad_notice=$1
    fi
}

pad_inventory() {
    local rows
    rows=$(timeout -k 1 4 adb devices -l 2>/dev/null) || return 1
    [[ "$rows" == *'List of devices attached'* ]] || return 1
    awk -v t="$PAD" '$1==t {print; exit}' <<<"$rows"
}

pad_connect() {
    # Do not tear down USB or restart the shared ADB server.
    if timeout -k 1 10 adb connect "$PAD" >/dev/null 2>&1; then
        pad_log '已请求连接，等待指令验证'
    else
        pad_log '连接超时，等待网络恢复'
    fi
}

pad_check() {
    local row state token reply latest
    if ! row=$(pad_inventory); then
        pad_failures=0
        pad_log '无法读取设备列表，保留现有连接'
        return
    fi
    read -r _ state _ <<<"$row"
    token=${row##*transport_id:}
    if [[ "$token" != "$pad_transport" ]]; then
        pad_transport=$token
        pad_failures=0
    fi
    case "$state" in
        "")
            pad_failures=0
            # Keep the original reachability check when the endpoint is absent.
            if nc -z -w 2 "${PAD%:*}" "${PAD##*:}" >/dev/null 2>&1; then
                pad_connect
            else
                pad_log '等待组网或调试端口恢复'
            fi
            return ;;
        unauthorized)
            pad_failures=0
            pad_log '等待平板授权，不反复断开'
            return ;;
        device)
            if [[ " $row " != *" model:OPD2413 "* ]]; then
                pad_failures=0
                pad_log '型号不符，跳过'
                return
            fi
            if reply=$(timeout -k 1 5 adb -s "$PAD" shell getprop ro.serialno 2>/dev/null) && [[ -n "$reply" ]]; then
                pad_failures=0
                if [[ "${reply%$'\r'}" == c84b9192 ]]; then
                    pad_log '指令验证正常'
                else
                    pad_log '序列号不符，停止本轮操作'
                fi
                return
            fi ;;
        offline) ;;
        *) pad_failures=0; return ;;
    esac
    ((pad_failures+=1))
    if ((pad_failures<3)); then
        pad_log "指令无响应或离线 $pad_failures/3"
        return
    fi
    if ((SECONDS<pad_next_reset)); then
        pad_log '处于重连冷却期'
        return
    fi
    # ADB may have already replaced the transport during the timed-out probe.
    latest=$(pad_inventory) || return
    [[ "$latest" == "$row" ]] || return
    pad_failures=0
    pad_next_reset=$((SECONDS+90))
    pad_log '连续三次失败，仅重建平板远程连接'
    timeout -k 1 5 adb -s "$PAD" disconnect "$PAD" >/dev/null 2>&1 || return
    pad_connect
}

pad_loop() {
    while true; do
        pad_check
        sleep 15
    done
}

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
    pad_loop &
    local watcher=$!
    while kill -0 "$watcher" 2>/dev/null; do
        connect_15t
        for dev in "${DEVICES[@]}"; do
            connect_device "$dev"
        done
        sleep 10
    done
    return 1 # Let systemd restore both loops if the tablet worker exits.
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then main; fi
