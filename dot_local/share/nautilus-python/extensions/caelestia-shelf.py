"""Send local Nautilus selections to the existing Caelestia shelf."""
import json
import logging
from pathlib import Path

from gi.repository import Gio, GLib, GObject, Nautilus

HELPER = Path.home() / ".config/caelestia/desk-tools.py"


def finished(process, result):
    try:
        process.communicate_utf8_finish(result)
        process.wait_check(None)
    except GLib.Error as error:
        logging.warning(f"Caelestia shelf: {error}")


def send_selection(item, urls):
    try:
        process = Gio.Subprocess.new(
            ["/usr/bin/python", "-B", str(HELPER), "shelf", "--drop"],
            Gio.SubprocessFlags.STDIN_PIPE,
        )
        process.communicate_utf8_async(json.dumps(urls) + "\n", None, finished)
    except GLib.Error as error:
        logging.warning(f"Caelestia shelf: {error}")


class CaelestiaShelf(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        if not files or not HELPER.is_file():
            return []
        urls = []
        for info in files:
            location = info.get_location()
            if not location or not location.is_native() or not location.has_uri_scheme("file"):
                return []
            urls.append(location.get_uri())
        label = "加入文件暂存岛"
        if len(urls) > 1:
            label += f"（{len(urls)} 项）"
        item = Nautilus.MenuItem(name="Caelestia::Shelf", label=label,
                                 tip="暂存所选项目，保留原文件位置", icon="folder-new-symbolic")
        item.connect("activate", send_selection, urls)
        return [item]
