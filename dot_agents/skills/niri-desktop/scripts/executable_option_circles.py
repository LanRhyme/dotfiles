#!/usr/bin/env python3
"""option_circles.py — 从截图里找单选圈/多选方框的位置与选中态（无 OCR 依赖）

用法
  option_circles.py IMAGE [--x0 N] [--x1 N] [--y0 N] [--y1 N] [--json]

默认扫描 1920x1080 全屏截图里内容列 x=600..720, y=130..1060 的区域（主卷与预览页选项圈都在此列），
输出按垂直间距分组的 y 坐标和选中标记 0/1，用于把截图里的选项映射成点击坐标

依赖
  python3 + Pillow + numpy

注意
  1. 选中态按蓝色填充面积判断（空心圈只有边框，面积小）
  2. 分组按相邻圆心垂直间距 > 65px 断开，题目排版变化时用 --y0/--y1 缩小范围
  3. 坐标是截图原像素，多输出/缩放截图先换算回逻辑坐标再用 desk.py 点击
"""
import json
import sys

try:
    from PIL import Image
    import numpy as np
except ImportError as exc:
    sys.exit("需要 Pillow 和 numpy: %s" % exc)


def parse_args(argv):
    opts = {"x0": 600, "x1": 720, "y0": 130, "y1": 1060, "json": False}
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--json":
            opts["json"] = True
        elif a in ("--x0", "--x1", "--y0", "--y1") and i + 1 < len(argv):
            opts[a[2:]] = int(argv[i + 1])
            i += 1
        else:
            pos.append(a)
        i += 1
    if not pos:
        sys.exit(__doc__)
    return pos[0], opts


def main():
    path, o = parse_args(sys.argv[1:])
    im = np.array(Image.open(path).convert("RGB")).astype(int)
    reg = im[o["y0"]:o["y1"], o["x0"]:o["x1"]]
    mask = (reg[:, :, 2] - reg[:, :, 0] > 10) & (reg[:, :, 2] > 150)
    pts = set(zip(*np.nonzero(mask)))
    comps = []
    while pts:
        stack = [pts.pop()]
        comp = []
        while stack:
            y, x = stack.pop()
            comp.append((y, x))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (y + dy, x + dx)
                    if q in pts:
                        pts.remove(q)
                        stack.append(q)
        if len(comp) >= 20:
            ys = [p[0] for p in comp]
            xs = [p[1] for p in comp]
            h = max(ys) - min(ys)
            w = max(xs) - min(xs)
            if 20 <= w <= 40 and 20 <= h <= 40:
                cy = (min(ys) + max(ys)) / 2 + o["y0"]
                cx = (min(xs) + max(xs)) / 2 + o["x0"]
                comps.append({"x": round(cx), "y": round(cy), "filled": len(comp) > 250})
    comps.sort(key=lambda c: (c["y"], c["x"]))
    groups = []
    cur = []
    for c in comps:
        if cur and c["y"] - cur[-1]["y"] > 65:
            groups.append(cur)
            cur = []
        cur.append(c)
    if cur:
        groups.append(cur)
    out = [{"n": len(g), "y": [c["y"] for c in g],
            "x": [c["x"] for c in g],
            "filled": "".join("1" if c["filled"] else "0" for c in g)} for g in groups]
    if o["json"]:
        print(json.dumps(out, ensure_ascii=False))
    else:
        for g in out:
            print("group n=%d y=%s x=%s filled=%s" % (g["n"], g["y"], g["x"], g["filled"]))


if __name__ == "__main__":
    main()
