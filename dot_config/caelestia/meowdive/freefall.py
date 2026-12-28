"""One Freefall CLI session per drawer, with no persistent transcript."""
import contextlib
import ctypes
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import time

BUNDLE = Path.home() / ".local/opt/freefall/0.20.0"
CONFIG = Path(__file__).with_suffix(".toml")
CONFIRM = "Type /allow (or y) to allow, or /deny (or n) to deny."
stopping = False


def emit(event, **data):
    print(json.dumps({"event": event, **data}, ensure_ascii=False), flush=True)


def stop(*_):
    global stopping
    stopping = True


def client_args(mic):
    return [str(BUNDLE / "freefall"), "--mode", "linux", "--transport", "rust",
            "--interactive", "--mic" if mic else "--no-mic", "--no-wake-word",
            "--no-task-memory", "--timeout", "900", "--fps", "6",
            "--session-config", str(CONFIG)]


def error_hint(line):
    # Never forward diagnostics, account details or auth URLs to shell logs.
    line = line.lower()
    if any(s in line for s in ("403", "entitle", "not eligible", "not enabled", "forbidden")):
        return "此账号可能没有 Skydive 权限，请检查账号与可用地区"
    if any(s in line for s in ("429", "rate limit", "quota", "usage limit")):
        return "已达到使用限制，请稍后重试"
    if any(s in line for s in ("401", "auth", "sign in", "login", "token expired")):
        return "请先登录有 Skydive 权限的 ChatGPT 账号"
    if any(s in line for s in ("screen capture", "cannot capture", "niri_socket", "grim:")):
        return "无法读取屏幕，请检查 niri 和 grim"
    if "confirmation denied" in line:
        return "已拒绝操作，会话结束"
    if "confirmation timed out" in line:
        return "确认超时，会话结束"
    if "ice failed" in line or "network" in line or "timed out" in line:
        return "连接失败，请检查网络和 WebRTC 连通性"
    return ""


class Session:
    def __init__(self, client):
        self.client = client
        self.ready = False
        self.exited = False
        self.prompt = []
        self.serial = 0
        self.pending = 0
        self.deadline = time.monotonic() + 55
        self.hint = ""

    def write(self, text):
        data = (text + "\n").encode()
        if self.client.stdin.write(data) != len(data):
            raise BrokenPipeError("Freefall stopped reading input")

    def command(self, line):
        msg = json.loads(line)
        op = msg.get("op")
        if op == "stop":
            stop()
        elif not self.ready:
            return
        elif op in ("allow", "deny") and self.pending and msg.get("id") == self.pending:
            self.pending = 0
            self.write("/" + op)
        elif self.pending or self.prompt:
            return
        elif op == "clear":
            self.write("/clear")
        elif op == "say":
            text = msg["text"].strip()
            # Freefall also interprets bare y/yes/n/no as consent during a prompt.
            if (not text or len(text) > 2048 or text.startswith("/") or
                    len(text.splitlines()) != 1 or text.casefold() in {"y", "yes", "n", "no"}):
                emit("invalid")
                return
            self.write(text)
            emit("sent")

    def marker(self, line):
        if line.startswith("[READY]"):
            self.ready = True
            emit("ready")
        elif line.startswith("[SKYDIVE TEXT] "):
            emit("reply", text=line.removeprefix("[SKYDIVE TEXT] ")[:65536])
        elif line.startswith("[CONFIRM] "):
            detail = line.removeprefix("[CONFIRM] ")
            if not self.prompt and (detail.startswith("Allowed: ") or detail == "No pending confirmation."):
                return
            if detail != CONFIRM:
                self.prompt.append(detail)
                if sum(map(len, self.prompt)) > 16000 or len(self.prompt) > 256:
                    self.hint = "确认内容过长，已断开"
                    stop()
            elif self.prompt:
                self.serial += 1
                self.pending = self.serial
                emit("confirm", id=self.serial, text="\n".join(self.prompt))
                self.prompt.clear()
        elif line.startswith(("[DISCONNECTED]", "[TIMEOUT]")):
            self.hint = error_hint(line) or ("会话已到时" if line.startswith("[TIMEOUT]") else "连接已断开")
            stop()

    def run(self):
        # Non-blocking reads let the drawer cancel a stalled connection or partial line.
        with selectors.DefaultSelector() as poll:
            for stream in (sys.stdin.buffer, self.client.stdout, self.client.stderr):
                poll.register(stream, selectors.EVENT_READ, bytearray())
            while not stopping:
                if not self.ready and time.monotonic() > self.deadline:
                    self.hint = "连接超时，请检查网络与账号权限"
                    break
                for key, _ in poll.select(0.2):
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        poll.unregister(key.fileobj)
                        if key.fileobj is sys.stdin.buffer:
                            return
                        if len(poll.get_map()) == 1:
                            return
                    key.data.extend(chunk)
                    if len(key.data) > 1024 * 1024:
                        raise ValueError("oversized line")
                    while not stopping and (b"\n" in key.data or (not chunk and key.data)):
                        raw, _, tail = key.data.partition(b"\n")
                        key.data[:] = tail
                        line = raw.decode(errors="replace").rstrip("\r")
                        if key.fileobj is sys.stdin.buffer:
                            self.command(line)
                        elif key.fileobj is self.client.stdout:
                            self.marker(line)
                        else:
                            self.hint = error_hint(line) or self.hint
                # A surviving RTC helper can inherit an output pipe. Drain final
                # diagnostics for one more poll, then reap the entire group.
                if self.exited:
                    return
                self.exited = self.client.poll() is not None


def shutdown(client):
    # Only signal this session's new process group, including its RTC worker.
    with contextlib.suppress(OSError):
        client.stdin.write(b"/quit\n")
        client.stdin.close()
    with contextlib.suppress(subprocess.TimeoutExpired):
        client.wait(timeout=0.45)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(client.pid, sig)
        except ProcessLookupError:
            break
        with contextlib.suppress(subprocess.TimeoutExpired):
            client.wait(timeout=0.35)
    client.wait()


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("text", "mic"):
        return 2
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop)
    parent = os.getppid()
    libc = ctypes.CDLL(None)
    if libc.prctl(1, signal.SIGTERM, 0, 0, 0) or parent == 1 or os.getppid() != parent:
        return 1
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("FREEFALL_", "OPENCODE_", "OPENAI_")) and k != "LD_LIBRARY_PATH"}
    env["PATH"] = f"{BUNDLE}:/usr/bin:" + env.get("PATH", "")
    if not all(os.access(BUNDLE / name, os.X_OK) for name in ("freefall", "freefall-rtc", "freefall-wayland")):
        emit("end", text="缺少 Freefall 0.20.0，请用 bash 运行 meowdive/install-freefall.sh")
        return 1
    if not CONFIG.is_file():
        emit("end", text="缺少 MeowDive 的 freefall.toml，已取消连接")
        return 1
    if not env.get("NIRI_SOCKET") or not env.get("WAYLAND_DISPLAY"):
        emit("end", text="当前无法连接 niri 桌面")
        return 1
    output = json.loads(subprocess.check_output(
        ["/usr/bin/niri", "msg", "-j", "focused-output"], env=env,
        stderr=subprocess.DEVNULL, timeout=2))
    if not output or output["name"] != sys.argv[2]:
        emit("end", text="当前焦点屏幕已变化，请在要共享的屏幕上重新连接")
        return 1
    pid = os.getpid()

    def bind_client():
        # This bridge is single-threaded. Stop the client even if the bridge is killed.
        if libc.prctl(1, signal.SIGTERM, 0, 0, 0) or os.getppid() != pid:
            os._exit(1)

    if stopping:
        return 0
    client = subprocess.Popen(client_args(sys.argv[1] == "mic"), env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              start_new_session=True, preexec_fn=bind_client, bufsize=0)
    try:
        os.set_blocking(client.stdin.fileno(), False)
        session = Session(client)
        session.run()
    finally:
        shutdown(client)
    emit("end", text=session.hint or ("会话已结束" if session.ready else "连接失败，请检查登录、Skydive 权限和网络"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        with contextlib.suppress(OSError):
            emit("end", text="Freefall 通信中断，请重新连接")
        sys.exit(1)
