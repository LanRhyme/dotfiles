#!/usr/bin/env python3
"""
Captive Portal Monitor for NetworkManager
- Event-driven via libnm (PyGObject / NM.Client) - zero CPU polling
- Accurately detects NM_CONNECTIVITY_PORTAL and misclassified LIMITED states
- Probes HTTP 302/307 redirect Location or standard generate_204 endpoint
- Automatically opens browser via xdg-open (debounced per connection)
- Displays desktop notifications via notify-send (Noctalia)
- Temporary periodic check only while in PORTAL state to detect login success, stops once FULL
"""

import json
import re
import html
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, quote, parse_qs
import sys
import time
import signal
import subprocess
import threading
import urllib.request
import urllib.error
import gi

gi.require_version("NM", "1.0")
from gi.repository import NM, GLib, GLibUnix

PROBE_URLS = [
    "http://connectivitycheck.gstatic.com/generate_204",
    "http://detectportal.firefox.com/canonical.html",
    "http://captive.apple.com/hotspot-detect.html",
    "http://ping.archlinux.org/nm-check.txt",
]


def probe_portal_url():
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def http_error_302(self, req, fp, code, msg, headers):
            return fp

        http_error_301 = http_error_302
        http_error_303 = http_error_302
        http_error_307 = http_error_302
        http_error_308 = http_error_302

    opener = urllib.request.build_opener(NoRedirect)
    for url in PROBE_URLS:
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"},
            )
            with opener.open(req, timeout=2.5) as resp:
                if resp.status in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("Location")
                    if loc and (loc.startswith("http://") or loc.startswith("https://")):
                        return loc
                if "generate_204" in url and resp.status == 200:
                    return url
        except Exception:
            continue
    return "http://connectivitycheck.gstatic.com/generate_204"


def send_notification(title, message, urgency="normal"):
    try:
        subprocess.run(
            [
                "notify-send",
                "-u",
                urgency,
                "-i",
                "network-wireless",
                "-a",
                "Captive Portal",
                title,
                message,
            ],
            timeout=5,
            check=False,
        )
    except Exception as e:
        print(f"Error sending notification: {e}", file=sys.stderr)


def open_browser(url):
    try:
        subprocess.Popen(["xdg-open", url])
    except Exception as e:
        print(f"Error opening browser: {e}", file=sys.stderr)


CAMPUS = "ZJBTI-QSKD"
ROOT = "http://10.3.0.3/"
SECRET = ["application", "campus-portal", "network", CAMPUS]
CHECK = "http://www.msftconnecttest.com/connecttest.txt"


def command(args, data=None, timeout=8):
    return subprocess.run(args, input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, timeout=timeout, check=True).stdout


def connection():
    values = command(["nmcli", "-g", "GENERAL.CONNECTION,GENERAL.CON-UUID,GENERAL.CON-PATH,IP4.GATEWAY",
                      "device", "show", "wlan0"]).decode().splitlines()
    if len(values) != 4 or values[0] != CAMPUS or values[3] in ("", "--"):
        return None
    return values


def gateway_mac(gateway):
    with open("/proc/net/arp") as entries:
        for line in entries:
            fields = line.split()
            if fields[0] == gateway and fields[-1] == "wlan0" and fields[2] == "0x2":
                return fields[3]
    raise ValueError("gateway unavailable")


def setup():
    net = connection()
    if not net:
        send_notification("校园网设置", "请先连接 " + CAMPUS)
        return
    request(ROOT)
    mac = gateway_mac(net[3])
    result = subprocess.run([
        "zenity", "--forms", "--title=校园网自动登录", "--separator=|",
        "--text=仅用于 ZJBTI-QSKD 的 10.3.0.3，保存在本机密钥环\n学校使用 HTTP，无法验证服务器身份，页面未启用加密时密码会明文传输\n确认接受后保存，取消则继续手动登录",
        "--add-entry=手机号", "--add-password=校园网密码", "--ok-label=保存并启用"
    ], stdout=subprocess.PIPE)
    if result.returncode:
        return
    phone, _, password = result.stdout.decode().removesuffix("\n").partition("|")
    if not re.fullmatch(r"1[0-9]{10}", phone.strip()) or not password:
        send_notification("未保存", "请输入 11 位手机号和校园网密码")
        return
    record = dict(phone=phone.strip(), password=password, uuid=net[1], gateway=net[3], mac=mac)
    command(["secret-tool", "store", "--label=校园网自动登录", *SECRET],
            json.dumps(record).encode(), timeout=90)
    send_notification("校园网自动登录已启用", "下次切回校园网时生效")


def request(url, body=None, cookie=None):
    # Never follow redirects or pass the form through shell arguments / proxy settings.
    args = ["curl", "-q", "-si", "--noproxy", "*", "--interface", "if!wlan0",
            "--max-time", "4", "--max-filesize", "2097152"]
    if body is not None:
        args += ["--data-binary", "@-"]
    if cookie:
        args += ["-H", "Cookie: JSESSIONID=" + cookie]
    headers, _, content = command([*args, url], body).partition(b"\r\n\r\n")
    lines = headers.decode("latin1").splitlines()
    fields = {k.lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
    return int(lines[0].split()[1]), fields, content.decode("utf8", "replace")


def discover():
    for url in (ROOT, ROOT + "eportal/redirectortosuccess.jsp", CHECK, "http://1.1.1.1/"):
        try:
            status, headers, content = request(url)
        except subprocess.SubprocessError:
            continue
        if url == CHECK and status == 200 and content.strip() == "Microsoft Connect Test":
            return "online"
        target = headers.get("location", "")
        if not target:
            match = re.search(r"""(?:location(?:\.href)?\s*=\s*|url\s*=\s*)["']?([^"'<>\s]+)""",
                              content, re.I)
            target = html.unescape(match[1]) if match else ""
        link = urlsplit(urljoin(url, target))
        if link.scheme != "http" or link.netloc not in ("10.3.0.3", "10.3.0.3:8080"):
            continue
        if link.path == "/eportal/success.jsp" and "userIndex=" in link.query:
            return "online"
        if link.path == "/eportal/index.jsp" and link.query:
            return link.geturl()
    return None


class Fields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input":
            self.values[a.get("id") or a.get("name")] = a.get("value", "")


def form(record, query, fields):
    password = record["password"]
    encrypted = fields["passwordEncrypt"].lower()
    if encrypted == "true":
        # Same byte order and four-hex-digit words as the portal's RSAUtils.
        mac = parse_qs(query).get("mac", ["111111111"])[0]
        message = (password + ">" + mac).encode("ascii")
        modulus = int(fields["publicKeyModulus"], 16)
        exponent = int(fields["publicKeyExponent"], 16)
        if not 1024 <= modulus.bit_length() <= 4096 or exponent != 65537 or len(message) > (modulus.bit_length()-1)//16*2:
            raise ValueError("unsupported login key")
        cipher = format(pow(int.from_bytes(message, "big"), exponent, modulus), "x")
        password = cipher.zfill((len(cipher)+3)//4*4)
    elif encrypted != "false":
        raise ValueError("unknown password mode")
    params = dict(userId=record["phone"], password=password, service="", queryString=query,
                  operatorPwd="", operatorUserId="", validcode="", passwordEncrypt=encrypted)
    def encode(value):
        return quote(value, safe="~()*!.'-")
    return "&".join(k+"="+encode(encode(v)) for k, v in params.items()).encode()


def login(url, net):
    status, headers, page = request(url)
    if status != 200:
        return False
    parser = Fields()
    parser.feed(page)
    if "passwordEncrypt" not in parser.values:
        return False
    record = json.loads(command(["secret-tool", "lookup", *SECRET], timeout=20))
    link = urlsplit(url)
    body = form(record, link.query, parser.values)
    session = re.search(r"JSESSIONID=([a-zA-Z0-9._-]+)", headers.get("set-cookie", ""))
    if (connection() != net or record["uuid"] != net[1] or record["gateway"] != net[3]
            or record["mac"] != gateway_mac(net[3])):
        return False
    status, _, result = request(urljoin(url, "InterFace.do?method=login"), body,
                                session[1] if session else None)
    return status == 200 and json.loads(result).get("result") == "success"


class CaptivePortalMonitor:
    def __init__(self):
        self.client = NM.Client.new(None)
        self.loop = GLib.MainLoop()
        self.was_in_portal = False
        self.portal_handled = False
        self.poll_timer_id = None
        self.settle_timer_id = None
        self.last_active_id = None
        self.campus_path = None
        self.campus_busy = False
        self.campus_attempted = False
        self.campus_last = 0

    def campus_event(self, *_):
        device = self.client.get_device_by_iface("wlan0")
        active = device.get_active_connection() if device else None
        if not active or active.get_id() != CAMPUS:
            self.campus_path = None
            return False
        path = active.get_path()
        if path != self.campus_path:
            self.campus_path = path
            self.campus_attempted = False
            self.campus_busy = False
            self.campus_last = 0
            self.stop_periodic_check()
            self.was_in_portal = False
        if (active.get_state() == NM.ActiveConnectionState.ACTIVATED
                and not self.campus_busy and not self.campus_attempted
                and time.monotonic() - self.campus_last > 10):
            self.campus_busy = True
            threading.Thread(target=self.campus_check, args=(path,), daemon=True).start()
        return True

    def campus_check(self, path):
        attempted = False
        try:
            time.sleep(1.5)
            net = connection()
            if not net or net[2] != path:
                return
            url = discover()
            if url == "online":
                print("Campus already online", flush=True)
                return
            if not url:
                time.sleep(3)
                if connection() != net:
                    return
                url = discover()
                if url == "online":
                    return
            if connection() != net:
                return
            if not url:
                send_notification("校园网暂不可用", "未找到认证页面，未发送账号密码")
                return
            attempted = True
            try:
                success = login(url, net)
            except Exception as exc:
                print("Campus login unavailable:", type(exc).__name__, flush=True)
                success = False
            if connection() != net:
                return
            if success:
                send_notification("校园网认证成功", "已登录 " + CAMPUS)
            else:
                send_notification("校园网需要手动认证", "请在浏览器登录，修改凭据可运行 captive-portal-monitor.sh --setup")
                open_browser(url)
        except Exception as exc:
            print("Campus check failed:", type(exc).__name__, flush=True)
        finally:
            GLib.idle_add(self.campus_done, path, attempted)

    def campus_done(self, path, attempted):
        if path == self.campus_path:
            self.campus_busy = False
            self.campus_attempted = attempted
            self.campus_last = time.monotonic()
        return False

    def handle_portal_detection(self, force_open=False):
        if self.portal_handled and not force_open:
            return

        self.portal_handled = True
        self.was_in_portal = True

        def _worker():
            url = probe_portal_url()
            send_notification(
                "需要网络认证",
                "检测到当前网络需要网页登录认证，正在打开登录页面...",
                urgency="critical",
            )
            open_browser(url)

        threading.Thread(target=_worker, daemon=True).start()
        self.start_periodic_check()

    def handle_limited_detection(self):
        def _worker():
            url = probe_portal_url()
            # If a distinct redirect URL is found, it's actually a portal
            if url != "http://connectivitycheck.gstatic.com/generate_204":
                self.handle_portal_detection()
                return

            if not self.portal_handled:
                self.portal_handled = True
                send_notification(
                    "网络受限",
                    "已连接到网络，但无法访问互联网",
                    urgency="normal",
                )

        threading.Thread(target=_worker, daemon=True).start()

    def start_periodic_check(self):
        if self.poll_timer_id is not None:
            return

        def _poll():
            if not self.was_in_portal:
                self.poll_timer_id = None
                return False
            self.client.check_connectivity_async(None, self._on_connectivity_check_done, None)
            return True

        self.poll_timer_id = GLib.timeout_add_seconds(5, _poll)

    def stop_periodic_check(self):
        if self.poll_timer_id is not None:
            GLib.source_remove(self.poll_timer_id)
            self.poll_timer_id = None

    def _on_connectivity_check_done(self, client, res, user_data=None):
        try:
            client.check_connectivity_finish(res)
        except Exception:
            pass

    def on_connectivity_changed(self, client, param=None):
        if self.campus_event():
            return
        conn = client.get_connectivity()
        if conn == NM.ConnectivityState.PORTAL:
            self.handle_portal_detection()
        elif conn == NM.ConnectivityState.FULL:
            if self.was_in_portal:
                send_notification(
                    "网络已连接",
                    "网络认证成功，已正常访问互联网",
                    urgency="normal",
                )
                self.was_in_portal = False
            self.portal_handled = False
            self.stop_periodic_check()
        elif conn == NM.ConnectivityState.LIMITED:
            self.handle_limited_detection()
        elif conn in (NM.ConnectivityState.NONE, NM.ConnectivityState.UNKNOWN):
            self.stop_periodic_check()
            self.portal_handled = False

    def on_primary_connection_changed(self, client, param=None):
        primary = client.get_primary_connection()
        conn_id = primary.get_id() if primary else None
        if conn_id != self.last_active_id:
            self.last_active_id = conn_id
            self.portal_handled = False
            self.was_in_portal = False
            self.stop_periodic_check()
            if self.settle_timer_id is not None:
                GLib.source_remove(self.settle_timer_id)
            self.settle_timer_id = GLib.timeout_add(1500, self._delayed_check)

    def _delayed_check(self):
        self.settle_timer_id = None
        self.client.check_connectivity_async(None, self._on_connectivity_check_done, None)
        return False

    def run(self):
        self.client.connect("notify::connectivity", self.on_connectivity_changed)
        self.client.connect("notify::primary-connection", self.on_primary_connection_changed)

        primary = self.client.get_primary_connection()
        if primary:
            self.last_active_id = primary.get_id()

        self.client.connect("notify::active-connections", self.campus_event)
        device = self.client.get_device_by_iface("wlan0")
        if device:
            device.connect("notify::state", self.campus_event)
            device.connect("notify::ip4-connectivity", self.campus_event)
        if self.campus_event():
            initial_conn = None
        else:
            initial_conn = self.client.get_connectivity()
        if initial_conn == NM.ConnectivityState.PORTAL:
            self.handle_portal_detection()
        elif initial_conn == NM.ConnectivityState.LIMITED:
            self.handle_limited_detection()

        def _sig_handler():
            self.stop_periodic_check()
            self.loop.quit()
            return False

        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, _sig_handler)
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, _sig_handler)

        self.loop.run()


def main():
    if sys.argv[1:] == ["--setup"]:
        try:
            setup()
        except Exception as exc:
            send_notification("校园网设置失败", "请检查校园网连接和密钥环")
            sys.exit(type(exc).__name__)
        return
    if len(sys.argv) > 1 and sys.argv[1] in ("--open", "-o", "open"):
        url = probe_portal_url()
        print(f"Opening portal URL: {url}")
        open_browser(url)
        return

    monitor = CaptivePortalMonitor()
    monitor.run()


if __name__ == "__main__":
    main()
