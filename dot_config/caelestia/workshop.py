"""Caelestia 的 Wallpaper Engine 工坊桥接，只读公开目录，订阅由 Steam 处理"""
import hashlib
import json
from io import BytesIO
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

HOME = Path.home()
STATE = Path(os.getenv("XDG_STATE_HOME") or HOME / ".local/state") / "caelestia"
CACHE = Path(os.getenv("XDG_CACHE_HOME") or HOME / ".cache") / "caelestia/workshop"
BROWSE = "https://steamcommunity.com/workshop/browse/?"
TYPES = {"video": "视频", "scene": "场景", "web": "网页", "application": "应用"}
PICTURES = {".gif", ".jpeg", ".jpg", ".png", ".webp"}
VIDEOS = {".mp4", ".webm", ".mkv", ".mov", ".avi"}


class Problem(Exception):
    pass


def libraries():
    paths = {HOME / ".local/share/Steam", HOME / ".steam/steam",
             HOME / ".var/app/com.valvesoftware.Steam/.local/share/Steam"}
    for steam in list(paths):
        vdf = steam / "steamapps/libraryfolders.vdf"
        if vdf.is_file():
            for path in re.findall(r'^\s*"path"\s*"([^"]+)"', vdf.read_text(errors="replace"), re.M):
                if path.startswith("/"):
                    paths.add(Path(path))
    return sorted({(p / "steamapps").resolve() for p in paths if (p / "steamapps").is_dir()})


def engine():
    local = HOME / ".local/opt/linux-wallpaperengine/linux-wallpaperengine"
    return str(local) if os.access(local, os.X_OK) else shutil.which("linux-wallpaperengine")


def assets():
    for lib in libraries():
        for folder in ("wallpaper_engine", "Wallpaper Engine"):
            path = lib / "common" / folder / "assets"
            if path.is_dir():
                return path


def projects():
    for lib in libraries():
        base = lib / "workshop/content/431960"
        if base.is_dir():
            for folder in base.iterdir():
                if re.fullmatch("[0-9]{1,20}", folder.name) and not folder.is_symlink() and folder.is_dir():
                    yield folder


def media(folder, name, formats):
    if not isinstance(name, str) or not name or "\0" in name:
        return None
    path = (folder / name.replace("\\", "/")).resolve()
    if (path.is_relative_to(folder) and path.suffix.lower() in formats
            and path.is_file() and path.stat().st_size):
        return path


def project(folder):
    data = media(folder, "project.json", {".json"})
    if not data or data.stat().st_size > 8_388_608:
        raise ValueError
    meta = json.loads(data.read_text(encoding="utf-8-sig"))
    if not isinstance(meta, dict):
        raise ValueError
    kind = str(meta.get("type", "")).lower()
    preview = media(folder, meta.get("preview"), PICTURES)
    if not preview:
        preview = next((p for ext in sorted(PICTURES) if (p := media(folder, "preview"+ext, PICTURES))), None)
    source = None
    reason = ""
    if kind == "video":
        source = media(folder, meta.get("file"), VIDEOS)
        if not source:
            reason = "视频文件尚未就绪或格式不支持"
    elif kind == "scene":
        source = media(folder, "scene.pkg", {".pkg"}) or media(folder, meta.get("file", "scene.json"), {".json"})
        if not source:
            reason = "场景尚未下载完整"
        elif not preview:
            reason = "缺少场景预览图"
    else:
        reason = "仅支持视频和场景"
    tags = {str(t).lower() for t in (meta.get("tags") or []) if isinstance(t, str)}
    tags.add(str(meta.get("contentrating") or "").lower())
    if meta.get("approved"):
        tags.add("approved")
    general = meta.get("general")
    if isinstance(general, dict):
        if general.get("supportsaudioprocessing"):
            tags.add("audio responsive")
        if general.get("properties"):
            tags.add("customizable")
    return dict(tags=sorted(tags - {""}), size=source.stat().st_size if source else 0,
                id=folder.name, title=str(meta.get("title") or folder.name)[:240],
                kind=kind, preview=preview.as_uri() if preview else "", reason=reason,
                file=str(source or ""), poster=str(preview or ""), path=str(folder),
                updated=data.stat().st_mtime)


def library():
    result = {}
    have_engine, have_assets = bool(engine()), bool(assets())
    for folder in projects():
        try:
            item = project(folder)
        except (OSError, TypeError, ValueError, RecursionError, RuntimeError):
            continue
        if item["kind"] == "scene" and not item["reason"]:
            if not have_engine:
                item["reason"] = "缺少场景引擎"
            elif not have_assets:
                item["reason"] = "请在 Steam 安装 Wallpaper Engine 本体"
        result[folder.name] = item
    return dict(items=sorted(result.values(), key=lambda i: -i["updated"]),
                assets=have_assets, engine=have_engine)


CDN = {"images.steamusercontent.com", "steamuserimages-a.akamaihd.net"}
MEDIA_CACHE = CACHE / "covers"
QUERY_CACHE = CACHE / "queries"
SORTS = {"trend", "mostrecent", "totaluniquesubscribers", "toprated", "lastupdated"}


def source_url(url):
    u = urlsplit(url)
    if (u.scheme == "https" and u.netloc in CDN
            and re.fullmatch(r"/ugc/[0-9]+/[0-9A-Fa-f]+/?", u.path)):
        return "https://" + u.netloc + u.path
    return ""


def key(text):
    return hashlib.sha256(text.encode()).hexdigest()


def put(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".new-", delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def prune(folder, budget):
    # Only evict our own content-addressed files, never touch Steam downloads.
    files = []
    for entry in folder.iterdir():
        if re.fullmatch(r"[\da-f]{64}\.(?:jpg|gif|json)", entry.name):
            try:
                stat = entry.stat()
                files.append((stat.st_mtime, entry, stat.st_size))
            except FileNotFoundError:
                continue
    used = 0
    for _, path, size in sorted(files, reverse=True):
        used += size
        if used > budget:
            path.unlink(missing_ok=True)


def image_request(url, partial):
    import pycurl
    with pycurl.Curl() as handle:
        output = BytesIO()
        handle.setopt(pycurl.URL, url)
        handle.setopt(pycurl.FAILONERROR, True)
        handle.setopt(pycurl.HTTP_VERSION, pycurl.CURL_HTTP_VERSION_1_1)
        handle.setopt(pycurl.NOSIGNAL, True)
        handle.setopt(pycurl.CONNECTTIMEOUT, 4)
        handle.setopt(pycurl.TIMEOUT, 7 if partial else 12)
        handle.setopt(pycurl.MAXFILESIZE, 2_000_000 if partial else 10_000_000)
        handle.setopt(pycurl.WRITEDATA, output)
        if partial:
            handle.setopt(pycurl.RANGE, "0-65535")
        handle.perform()
        if handle.getinfo(pycurl.RESPONSE_CODE) not in (200, 206):
            raise ValueError("unexpected response")
        return output.getvalue()


def picture(raw, big):
    from PIL import Image
    url = source_url(raw)
    if not url:
        return ""
    target = MEDIA_CACHE / key(("detail:" if big else "tile:") + url)
    for suffix in (".jpg", ".gif"):
        hit = target.with_suffix(suffix)
        if hit.is_file() and hit.stat().st_size:
            return hit.as_uri()
    # Steam's resized GIFs still contain every frame. Most first frames fit in one range.
    thumb = url + "?imw=420&imh=300&ima=fit&impolicy=Letterbox"
    requests = [(url, False), (thumb, False)] if big else [(url, True), (thumb, True), (thumb, False)]
    for endpoint, partial in requests:
        try:
            payload = image_request(endpoint, partial)
            with Image.open(BytesIO(payload), formats=["JPEG", "GIF", "WEBP", "PNG"]) as im:
                if im.width * im.height > 16_000_000:
                    continue
                im.load()
                if big and im.format == "GIF" and im.is_animated and im.width * im.height <= 2_100_000:
                    path = target.with_suffix(".gif")
                    put(path, payload)
                else:
                    path = target.with_suffix(".jpg")
                    size = (1280, 960) if big else (480, 360)
                    im.thumbnail(size)
                    buff = BytesIO()
                    im.convert("RGB").save(buff, "JPEG", quality=89)
                    put(path, buff.getvalue())
                return path.as_uri()
        except Exception:
            # A truncated first frame or a transient CDN error can use a smaller rendition.
            continue
    return ""


def pictures(mode, payload):
    from concurrent.futures import ThreadPoolExecutor, as_completed
    urls = list(dict.fromkeys(json.loads(payload)))[:12]
    large = mode == "detail"
    with ThreadPoolExecutor(max_workers=4) as pool:
        queue = {pool.submit(picture, u, large): u for u in urls}
        for task in as_completed(queue):
            try:
                uri = task.result()
            except Exception:
                uri = ""
            print(json.dumps({"source": queue[task], "file": uri}), flush=True)
    if MEDIA_CACHE.exists():
        prune(MEDIA_CACHE, 96 * 1024**2)


def result_url(query, kind, page, filters):
    opts = json.loads(filters)
    params = {"appid": "431960", "l": "schinese"}
    if query.strip():
        params["searchtext"] = query.strip()[:120]
    sort = opts.get("order", "trend")
    if sort in SORTS and sort != "trend":
        params["browsesort"] = sort
    days = int(opts.get("days", 7))
    if sort == "trend" and days in (1, 3, 30, 90, 180, 365, -1):
        params["days"] = days
    include = [kind] if kind.lower() in TYPES else []
    for field, tags in (("requiredtags[]", include + opts.get("include", [])),
                        ("excludedtags[]", opts.get("exclude", []))):
        valid = [s for s in tags if isinstance(s, str) and re.fullmatch(r"[\w .-]{1,60}", s)]
        if valid:
            params[field] = list(dict.fromkeys(valid))[:55]
    if 1 < int(page) <= 1000:
        params["p"] = int(page)
    return BROWSE + urlencode(params, doseq=True)


def parse_catalog(html):
    marker = re.search(r'<script[^>]*\bid="valve-ssr-data"[^>]*>(.*?)</script>', html, re.S)
    if not marker:
        raise Problem("Steam 页面格式已变化，先用右上角的工坊入口")
    state = json.loads(marker[1])["renderContext"]["queryData"]
    queries = json.loads(state)["queries"] if isinstance(state, str) else state["queries"]
    data = next(q["state"]["data"] for q in queries if q["queryKey"][0] == "workshop_browse")
    if not data or data.get("eresult", 1) != 1:
        raise Problem("Steam 没有返回工坊列表，请稍后重试")
    items = []
    for row in data.get("results", []):
        wid = str(row.get("publishedfileid", ""))
        if row.get("consumer_appid") != 431960 or not re.fullmatch("[0-9]{1,20}", wid) or row.get("banned"):
            continue
        tags = [t.get("tag", "").lower() for t in row.get("tags", [])]
        kind = next((t for t in tags if t in TYPES), "")
        preview = source_url(row.get("preview_url") or "")
        res = next((m[0].replace(" ", "").replace("x", "×") for t in tags
                    if (m := re.search(r"\d+ *x *\d+", t))), "")
        items.append(dict(id=wid, title=str(row.get("title") or wid)[:240], preview=preview,
                          kind=kind, resolution=res, size=int(row.get("file_size") or 0),
                          tags=tags, subscribers=int(row.get("subscriptions") or 0)))
    return dict(items=items, pages=max(1, min(1000, int(data.get("total_pages", 1)))),
                total=int(data.get("total_count", len(items))))


def catalog(query, kind, page, refresh, filters="{}"):
    url = result_url(query, kind, page, filters)
    record = QUERY_CACHE / (key(url) + ".json")
    cached = None
    try:
        cached = json.loads(record.read_text())
        if cached["url"] != url:
            cached = None
        elif refresh == "0" and time.time() - cached["time"] < 300:
            return cached["data"]
    except (OSError, ValueError, KeyError, TypeError):
        cached = None
    try:
        data = subprocess.run(["curl", "-qfsSL", "--proto", "=https", "--http1.1", "--compressed",
                               "--max-filesize", "6000000", "--connect-timeout", "6", "--max-time", "14",
                               "--retry", "1", "--retry-delay", "1", "--retry-all-errors", url],
                              capture_output=True, timeout=30, check=True).stdout
        result = dict(parse_catalog(data.decode()), url=url)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, StopIteration, Problem) as err:
        if cached:
            return dict(cached["data"], notice="Steam 连接失败，显示上次的结果")
        if isinstance(err, Problem):
            raise
        raise Problem("暂时无法读取 Steam 工坊，请重试或在 Steam 打开") from err
    try:
        put(record, json.dumps(dict(time=time.time(), url=url, data=result)).encode())
        prune(QUERY_CACHE, 4 * 1024**2)
    except OSError:
        pass
    return result


def find(wid):
    item = next((i for i in library()["items"] if i["id"] == wid), None)
    if not item:
        raise Problem("未找到该壁纸，请等待 Steam 下载完成后刷新")
    if item["reason"]:
        raise Problem(item["reason"])
    return item


def prepare(wid):
    item = find(wid)
    if item["kind"] == "video":
        return {"wall": item["file"]}
    # This still is also the lock screen, palette source and fallback if the renderer exits.
    from PIL import Image
    target = STATE / "workshop" / ("scene-" + wid + ".png")
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(item["poster"]) as im:
        if im.width * im.height > 48_000_000:
            raise Problem("预览图过大")
        im.thumbnail((1920, 1080))
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            im.convert("RGB").save(tmp, "PNG")
    os.replace(tmp.name, target)
    return {"wall": str(target)}


def play(wid, output, profile="integrated"):
    item = find(wid)
    if (item["kind"] != "scene" or not re.fullmatch(r"[\w.:-]+", output)
            or profile not in ("nvidia", "integrated")):
        raise Problem("场景、显示器或渲染模式无效")
    binary = engine()
    offload = profile == "nvidia"
    args = [binary, "--assets-dir", str(assets()), "--fps", "30" if offload else "10",
            "--silent", "--layer", "bottom",
            "--fullscreen-pause-only-active", "--screen-root", output, "--scaling", "fill", "--bg", item["path"]]
    env = os.environ.copy()
    for key in ("__NV_PRIME_RENDER_OFFLOAD", "__NV_PRIME_RENDER_OFFLOAD_PROVIDER",
                "__GLX_VENDOR_LIBRARY_NAME", "__VK_LAYER_NV_optimus", "DRI_PRIME",
                "__EGL_VENDOR_LIBRARY_FILENAMES", "__EGL_VENDOR_LIBRARY_DIRS"):
        env.pop(key, None)
    # Pin only this Wayland EGL client. A failed offload must not run on Intel at 30 FPS.
    vendor = Path("/usr/share/glvnd/egl_vendor.d") / ("10_nvidia.json" if offload else "50_mesa.json")
    if offload:
        if not vendor.is_file() or not os.access("/dev/nvidia0", os.R_OK | os.W_OK):
            raise Problem("独显不可用，改用核显")
        env.update(__NV_PRIME_RENDER_OFFLOAD="1", __GLX_VENDOR_LIBRARY_NAME="nvidia")
    if vendor.is_file():
        env["__EGL_VENDOR_LIBRARY_FILENAMES"] = str(vendor)
    os.chdir(Path(binary).parent)
    os.execve(binary, args, env)


if __name__ == "__main__":
    try:
        action, *params = sys.argv[1:]
        if action == "pictures":
            pictures(*params)
            sys.exit(0)
        data = {"library": library, "catalog": catalog, "prepare": prepare, "play": play}[action](*params)
    except Problem as exc:
        data = {"error": str(exc)}
    except Exception as exc:
        print(type(exc).__name__, str(exc)[:150], file=sys.stderr)
        data = {"error": "读取工坊文件失败，请刷新后重试"}
    print(json.dumps(data, ensure_ascii=False))
    sys.exit(int("error" in data))
