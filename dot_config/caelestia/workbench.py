"""Read known devices only. Never launch the ADB server just to open a tab."""
import concurrent.futures
import json
import re
import socket
import subprocess

# USB first, followed by the validated wireless endpoint
DEVICES = [
    ("PLZ110", "100.86.48.103", "3B162B005PT00000", "127.0.0.1:15555"),
    ("OPD2413", "100.107.36.2", "c84b9192", "100.107.36.2:5555"),
    ("mondrian", "100.127.72.106", "ed3fdd92", "100.127.72.106:5555"),
]


def read(*args, timeout=2):
    try:
        return subprocess.run(args, timeout=timeout, check=True, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def inventory():
    try:
        with socket.create_connection(("127.0.0.1", 5037), timeout=.25):
            pass
    except OSError:
        return {}
    return {row[0]: row[1:] for line in read("adb", "devices", "-l").splitlines()[1:]
            if len(row := line.split()) >= 2}


def peers():
    try:
        data = json.loads(read("tailscale", "status", "--json"))
        if data.get("BackendState") != "Running" or not (data.get("Self") or {}).get("Online"):
            return {}
        return {ip: p.get("Online") for p in (data.get("Peer") or {}).values()
                for ip in p.get("TailscaleIPs") or []}
    except (ValueError, AttributeError, TypeError):
        return {}


def battery(serial):
    # Check focus before reading device state, avoid collecting window titles.
    output = read("adb", "-s", serial, "shell",
                  "dumpsys window | grep mCurrentFocus >/dev/null && dumpsys battery",
                  timeout=4)
    match = re.search(r"(?m)^\s*level:\s*(\d+)\s*$", output)
    if not match or int(match[1]) > 100:
        return {}
    return {"level": int(match[1]), "charging": bool(re.search(r"(?m)^\s*status:\s*[25]\s*$", output))}


def snapshot(rows, online, pool):
    cards, jobs = [], {}
    for i, (model, ip, usb, remote) in enumerate(DEVICES):
        links, pending = [], []
        for serial in (usb, remote):
            fields = rows.get(serial)
            if not fields:
                continue
            if fields[0] != "device":
                pending.append(fields[0])
            elif "model:" + model in fields or "device:" + model in fields:
                links.append(serial)
        desc = " + ".join("USB" if s == usb else "远程 ADB" for s in links)
        if links:
            jobs[pool.submit(battery, links[0])] = i
        elif "unauthorized" in pending:
            desc = "ADB 等待授权"
        elif pending:
            desc = "ADB 暂不可用"
        elif online.get(ip):
            desc = "Tailscale 在线"
        elif online.get(ip) is False:
            desc = "离线"
        else:
            desc = "未连接"
        cards.append(dict(link=desc, connected=bool(links), online=bool(links or online.get(ip)),
                          level=-1, loading=bool(links)))
    yield cards
    for job in concurrent.futures.as_completed(jobs):
        cards[jobs[job]].update(job.result(), loading=False)
        yield cards


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        remote = pool.submit(peers)
        for cards in snapshot(inventory(), remote.result(), pool):
            print(json.dumps(cards, ensure_ascii=False), flush=True)
