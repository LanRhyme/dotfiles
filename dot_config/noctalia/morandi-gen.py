#!/usr/bin/env python3
"""Generate Morandi-style color palette from Noctalia's Material You colors and apply to system."""

import json
import colorsys
import os
import re
import sys
import subprocess
import argparse
from pathlib import Path

NOCTALIA_COLORS = Path.home() / ".config/noctalia/colors.json"
NIRI_COLORS_KDL = Path.home() / ".config/niri/cfg/colors.kdl"
MANGO_CONFIG = Path.home() / ".config/mango/config.conf"
STARSHIP_TOML = Path.home() / ".config/starship.toml"
FCITX5_THEME = Path.home() / ".local/share/fcitx5/themes/bamboo-dark/theme.conf"
FASTFETCH_CONFIG = Path.home() / ".config/fastfetch/config.jsonc"
ALACRITTY_TOML = Path.home() / ".config/alacritty/alacritty.toml"
KDE_OUTPUT = Path.home() / ".local/share/color-schemes/Morandi-dark.colors"

def hex_to_hsl(hex_color):
    r = int(hex_color[1:3], 16) / 255
    g = int(hex_color[3:5], 16) / 255
    b = int(hex_color[5:7], 16) / 255
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return h * 360, s * 100, l * 100

def hsl_to_hex(h, s, l):
    h = h % 360
    s = max(0, min(100, s)) / 100
    l = max(0, min(100, l)) / 100
    r, g, b = colorsys.hls_to_rgb(h / 360, l, s)
    return f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}"

def morandi(hex_color, sat_reduction=0.3, light_adjust=0, warm_shift=0, sat_cap=45):
    h, s, l = hex_to_hsl(hex_color)
    s = s * (1 - sat_reduction)
    h = (h + warm_shift) % 360
    l = max(0, min(100, l + light_adjust))
    s = min(s, sat_cap)
    return hsl_to_hex(h, s, l)

def blend(c1, c2, ratio=0.5):
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = int(r1 + (r2 - r1) * ratio)
    g = int(g1 + (g2 - g1) * ratio)
    b = int(b1 + (b2 - b1) * ratio)
    return f"#{r:02x}{g:02x}{b:02x}"

def generate_palette(c):
    p = {}
    primary = c.get("mPrimary", c.get("primary"))
    secondary = c.get("mSecondary", c.get("secondary"))
    tertiary = c.get("mTertiary", c.get("tertiary"))
    error = c.get("mError", c.get("error"))
    surface = c.get("mSurface", c.get("surface"))
    on_surface = c.get("mOnSurface", c.get("on_surface"))
    surface_var = c.get("mSurfaceVariant", c.get("surface_variant"))
    outline = c.get("mOutline", c.get("outline"))

    p["base"] = morandi(surface, 0.5, -2)
    p["mantle"] = morandi(surface, 0.6, -5)
    p["surface0"] = morandi(surface_var, 0.4, 2)
    p["surface1"] = morandi(surface_var, 0.3, 5)
    p["surface2"] = morandi(surface_var, 0.2, 8)
    p["overlay0"] = morandi(outline, 0.3, -2)
    p["overlay1"] = morandi(outline, 0.2, 2)
    p["overlay2"] = morandi(outline, 0.1, 5)
    p["subtext0"] = morandi(on_surface, 0.4, -8)
    p["subtext1"] = morandi(on_surface, 0.3, -4)
    p["text"] = morandi(on_surface, 0.2, 0)
    p["love"] = morandi(error, 0.25, -15)
    p["rose"] = morandi(blend(primary, error, 0.6), 0.3, -15, 5)
    p["gold"] = morandi(blend(primary, "#d4a574", 0.3), 0.35, -10, 15)
    p["peach"] = morandi(blend(error, "#d4a574", 0.4), 0.3, -10, 10)
    p["pine"] = morandi(tertiary, 0.3, -18, -5)
    p["foam"] = morandi(secondary, 0.35, -18, -5)
    p["iris"] = morandi(primary, 0.25, -18)
    p["sky"] = morandi(tertiary, 0.35, -18, -10)

    h, s, l = hex_to_hsl(p["surface1"])
    p["fcitx5_bg"] = hsl_to_hex(h, s * 0.6, min(l, 20))
    p["fcitx5_candidate"] = hsl_to_hex(h, s * 0.6, min(l, 16))
    p["fcitx5_bg_alt"] = hsl_to_hex(h, s * 0.5, min(l + 3, 22))
    ih, is_, il = hex_to_hsl(p["iris"])
    p["fcitx5_hl_bg"] = hsl_to_hex(ih, is_, min(il, 38))
    p["fcitx5_text"] = p["text"]
    p["fcitx5_hl_text"] = p["base"]
    # Normal terminal colors
    p["term_red"] = morandi(blend(primary, "#ff757f", 0.4), 0.5, -15)
    p["term_green"] = morandi(blend(primary, "#c3e88d", 0.4), 0.5, -15)
    p["term_yellow"] = morandi(blend(primary, "#ffc777", 0.4), 0.5, -15)
    p["term_blue"] = morandi(blend(primary, "#82aaff", 0.4), 0.5, -15)
    p["term_magenta"] = morandi(blend(primary, "#c099ff", 0.4), 0.5, -15)
    p["term_cyan"] = morandi(blend(primary, "#86e1fc", 0.4), 0.5, -15)

    # Bright terminal colors (slightly higher lightness, slightly higher saturation)
    p["term_bright_red"] = morandi(blend(primary, "#ff757f", 0.4), 0.45, -12)
    p["term_bright_green"] = morandi(blend(primary, "#c3e88d", 0.4), 0.45, -12)
    p["term_bright_yellow"] = morandi(blend(primary, "#ffc777", 0.4), 0.45, -12)
    p["term_bright_blue"] = morandi(blend(primary, "#82aaff", 0.4), 0.45, -12)
    p["term_bright_magenta"] = morandi(blend(primary, "#c099ff", 0.4), 0.45, -12)
    p["term_bright_cyan"] = morandi(blend(primary, "#86e1fc", 0.4), 0.45, -12)

    # Dim terminal colors (lower lightness, lower saturation)
    p["term_dim_red"] = morandi(blend(primary, "#ff757f", 0.4), 0.55, -18)
    p["term_dim_green"] = morandi(blend(primary, "#c3e88d", 0.4), 0.55, -18)
    p["term_dim_yellow"] = morandi(blend(primary, "#ffc777", 0.4), 0.55, -18)
    p["term_dim_blue"] = morandi(blend(primary, "#82aaff", 0.4), 0.55, -18)
    p["term_dim_magenta"] = morandi(blend(primary, "#c099ff", 0.4), 0.55, -18)
    p["term_dim_cyan"] = morandi(blend(primary, "#86e1fc", 0.4), 0.55, -18)

    # Terminal background: tinted with primary theme color, slightly lighter than base
    h_p, s_p, _ = hex_to_hsl(primary)
    h_b, s_b, l_b = hex_to_hsl(p["base"])
    p["term_bg"] = hsl_to_hex(h_p, min(s_b + 4, 18), max(l_b + 0, 4))

    return p

def write_ly(palette):
    config_path = Path("/etc/ly/config.ini")
    startup_path = Path("/etc/ly/startup.sh")
    
    if config_path.exists():
        try:
            content = config_path.read_text()
            replacements = {
                "bg": "0x00000000",
                "fg": "0x0008",
                "border_fg": "0x0005",
                "error_bg": "0x00000000",
                "error_fg": "0x0002",
                "full_color": "false"
            }
            for k, v in replacements.items():
                content = re.sub(rf"^{k}\s*=.*", f"{k} = {v}", content, flags=re.MULTILINE)
            content = re.sub(r"^animation\s*=.*", "animation = none", content, flags=re.MULTILINE)
            config_path.write_text(content)
        except Exception as e:
            print(f"Failed to write ly config: {e}")
            
    if startup_path.exists():
        try:
            def c(hex_val): return hex_val.lstrip("#").lower()
            
            script = f'''#!/bin/sh
# Auto-generated by morandi-gen.py
if [ "$TERM" = "linux" ]; then
    printf "\\033]P0%s" "{c(palette['base'])}"
    printf "\\033]P1%s" "{c(palette['term_red'])}"
    printf "\\033]P2%s" "{c(palette['term_green'])}"
    printf "\\033]P3%s" "{c(palette['term_yellow'])}"
    printf "\\033]P4%s" "{c(palette['term_blue'])}"
    printf "\\033]P5%s" "{c(palette['term_magenta'])}"
    printf "\\033]P6%s" "{c(palette['term_cyan'])}"
    printf "\\033]P7%s" "{c(palette['text'])}"
    printf "\\033]P8%s" "{c(palette['surface2'])}"
    printf "\\033]P9%s" "{c(palette['term_bright_red'])}"
    printf "\\033]Pa%s" "{c(palette['term_bright_green'])}"
    printf "\\033]Pb%s" "{c(palette['term_bright_yellow'])}"
    printf "\\033]Pc%s" "{c(palette['term_bright_blue'])}"
    printf "\\033]Pd%s" "{c(palette['term_bright_magenta'])}"
    printf "\\033]Pe%s" "{c(palette['term_bright_cyan'])}"
    printf "\\033]Pf%s" "{c(palette['subtext0'])}"
    clear
fi
'''
            startup_path.write_text(script)
        except Exception as e:
            print(f"Failed to write ly startup.sh: {e}")

def write_antigravity(palette):
    agy_conf = Path.home() / ".gemini/antigravity-cli/settings.json"
    if not agy_conf.exists(): return
    try:
        import json
        content = json.loads(agy_conf.read_text())
        content["tuiStyle"] = "opencode"
        content["theme"] = {
            "primary": palette["primary"],
            "secondary": palette["term_magenta"],
            "accent": palette["term_yellow"],
            "error": palette["term_red"],
            "warning": palette["term_yellow"],
            "success": palette["term_green"],
            "info": palette["term_blue"],
            "text": palette["text"],
            "textMuted": palette["subtext0"],
            "background": "none",
            "backgroundPanel": palette["base"],
            "backgroundElement": "none",
            "border": palette["surface2"],
            "borderActive": palette["primary"],
            "borderSubtle": palette["surface"],
            "diffAdded": palette["term_green"],
            "diffRemoved": palette["term_red"],
            "diffContext": palette["subtext0"],
            "diffHunkHeader": palette["subtext0"],
            "diffHighlightAdded": palette["term_bright_green"],
            "diffHighlightRemoved": palette["term_bright_red"],
            "diffAddedBg": "none",
            "diffRemovedBg": "none",
            "diffContextBg": "none",
            "diffLineNumber": palette["surface2"],
            "diffAddedLineNumberBg": "none",
            "diffRemovedLineNumberBg": "none",
            "markdownText": palette["text"],
            "markdownHeading": palette["primary"],
            "markdownLink": palette["term_blue"],
            "markdownLinkText": palette["term_cyan"],
            "markdownCode": palette["term_green"],
            "markdownBlockQuote": palette["subtext0"],
            "markdownEmph": palette["term_yellow"],
            "markdownStrong": palette["primary"],
            "markdownHorizontalRule": palette["surface2"],
            "markdownListItem": palette["primary"],
            "markdownListEnumeration": palette["term_yellow"],
            "markdownImage": palette["term_blue"],
            "markdownImageText": palette["term_yellow"],
            "markdownCodeBlock": palette["text"],
            "syntaxComment": palette["subtext0"],
            "syntaxKeyword": palette["term_magenta"],
            "syntaxFunction": palette["term_blue"],
            "syntaxVariable": palette["text"],
            "syntaxString": palette["term_green"],
            "syntaxNumber": palette["term_yellow"],
            "syntaxType": palette["term_cyan"],
            "syntaxOperator": palette["term_cyan"],
            "syntaxPunctuation": palette["subtext0"]
        }
        agy_conf.write_text(json.dumps(content, indent=2))
    except Exception:
        pass

def write_antigravity_ide(palette):
    """Antigravity IDE（Web 渲染器）配色，供 star-pet 插件通过 CDP 注入
    变量名对齐宿主用的 Tailwind v4 主题（--background、--card、--color-* 别名）
    底色按壁纸主色相着色，强调色取调色板的 gold，避免与 IDE 自带的暖灰撞成一片
    """
    out = Path.home() / ".config/noctalia/antigravity-ide.json"
    fg = palette["text"]
    accent = palette["gold"]
    link = palette["term_blue"]
    hue, sat, _ = hex_to_hsl(palette["gold"])

    def surface(light, sat_cap=13):
        return hsl_to_hex(hue, min(max(sat * 0.95, 9), sat_cap), light)

    try:
        deep = surface(10)
        shell = surface(13)
        card = surface(17)
        raised = surface(22)
        line = surface(38)
        data = {
            "source": "morandi-gen.py",
            "scheme": "dark",
            "vars": {
                # 宿主把整套变量写在 <html> 的 inline style 上，注入层必须 !important 才盖得住
                "--background": deep,
                "--content": deep,
                "--foreground": fg,
                "--card": card,
                "--card-border": f"color-mix(in srgb, {accent} 22%, transparent)",
                "--sidebar": shell,
                "--sidebar-secondary": raised,
                "--sidebar-muted": shell,
                "--muted": shell,
                "--muted-foreground": f"color-mix(in srgb, {fg} 58%, {deep})",
                "--placeholder": f"color-mix(in srgb, {fg} 36%, {deep})",
                "--secondary": raised,
                "--secondary-foreground": f"color-mix(in srgb, {fg} 82%, {deep})",
                "--border": f"color-mix(in srgb, {accent} 34%, transparent)",
                "--primary": accent,
                "--primary-foreground": deep,
                "--link": link,
                "--code-foreground": palette["term_yellow"],
                "--error": palette["term_red"],
                "--warning": palette["term_yellow"],
                "--success": palette["term_green"],
                "--color-background": deep,
                "--color-foreground": fg,
                "--color-card": card,
                "--color-border": f"color-mix(in srgb, {accent} 28%, transparent)",
                "--color-sidebar": shell,
                "--color-muted": shell,
                "--color-primary": accent,
                "--color-primary-foreground": deep,
                "--color-link": link,
                "--color-error": palette["term_red"],
                "--color-warning": palette["term_yellow"],
                "--color-success": palette["term_green"],
            },
            "accents": {"wash": accent, "glow": link, "line": line},
        }
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    except Exception:
        pass

def write_opencode(palette):
    oc_theme = Path.home() / ".config/opencode/themes/transparent.json"
    if not oc_theme.exists(): return
    try:
        import json
        content = json.loads(oc_theme.read_text())
        content["theme"] = {
            "primary": palette["primary"],
            "secondary": palette["term_magenta"],
            "accent": palette["term_yellow"],
            "error": palette["term_red"],
            "warning": palette["term_yellow"],
            "success": palette["term_green"],
            "info": palette["term_blue"],
            "text": palette["text"],
            "textMuted": palette["subtext0"],
            "background": "none",
            "backgroundPanel": palette["base"],
            "backgroundElement": "none",
            "border": palette["surface2"],
            "borderActive": palette["primary"],
            "borderSubtle": palette["surface"],
            "diffAdded": palette["term_green"],
            "diffRemoved": palette["term_red"],
            "diffContext": palette["subtext0"],
            "diffHunkHeader": palette["subtext0"],
            "diffHighlightAdded": palette["term_bright_green"],
            "diffHighlightRemoved": palette["term_bright_red"],
            "diffAddedBg": "none",
            "diffRemovedBg": "none",
            "diffContextBg": "none",
            "diffLineNumber": palette["surface2"],
            "diffAddedLineNumberBg": "none",
            "diffRemovedLineNumberBg": "none",
            "markdownText": palette["text"],
            "markdownHeading": palette["primary"],
            "markdownLink": palette["term_blue"],
            "markdownLinkText": palette["term_cyan"],
            "markdownCode": palette["term_green"],
            "markdownBlockQuote": palette["subtext0"],
            "markdownEmph": palette["term_yellow"],
            "markdownStrong": palette["primary"],
            "markdownHorizontalRule": palette["surface2"],
            "markdownListItem": palette["primary"],
            "markdownListEnumeration": palette["term_yellow"],
            "markdownImage": palette["term_blue"],
            "markdownImageText": palette["term_yellow"],
            "markdownCodeBlock": palette["text"],
            "syntaxComment": palette["subtext0"],
            "syntaxKeyword": palette["term_magenta"],
            "syntaxFunction": palette["term_blue"],
            "syntaxVariable": palette["text"],
            "syntaxString": palette["term_green"],
            "syntaxNumber": palette["term_yellow"],
            "syntaxType": palette["term_cyan"],
            "syntaxOperator": palette["term_cyan"],
            "syntaxPunctuation": palette["subtext0"]
        }
        oc_theme.write_text(json.dumps(content, indent=2))
    except Exception:
        pass

def write_pi(palette):
    pi_themes_dir = Path.home() / ".pi/agent/themes"
    pi_themes_dir.mkdir(parents=True, exist_ok=True)
    pi_theme_path = pi_themes_dir / "morandi.json"
    
    theme_data = {
        "$schema": "https://raw.githubusercontent.com/earendil-works/pi/main/packages/coding-agent/src/modes/interactive/theme/theme-schema.json",
        "name": "morandi",
        "vars": {
            "primary": palette.get("iris", "#8b94a0"),
            "secondary": palette.get("foam", "#acac9f"),
            "accent": palette.get("pine", "#a8aba0"),
            "bg": palette.get("base", "#1d2021"),
            "panelBg": palette.get("mantle", "#181a1b"),
            "surface0": palette.get("surface0", "#282828"),
            "surface1": palette.get("surface1", "#3c3836"),
            "surface2": palette.get("surface2", "#504945"),
            "text": palette.get("text", "#ebdbb2"),
            "subtext0": palette.get("subtext0", "#a89984"),
            "red": palette.get("term_red", "#cc241d"),
            "green": palette.get("term_green", "#98971a"),
            "yellow": palette.get("term_yellow", "#d79921"),
            "blue": palette.get("term_blue", "#458588"),
            "magenta": palette.get("term_magenta", "#b162ac"),
            "cyan": palette.get("term_cyan", "#689d6a"),
            "rose": palette.get("rose", "#d3869b"),
            "gold": palette.get("gold", "#fabd2f"),
            "thinking": morandi(palette.get("subtext0", "#a89984"), 0.1, -24, 6)
        },
        "colors": {
            "accent": "primary",
            "border": "surface2",
            "borderAccent": "primary",
            "borderMuted": "surface0",
            "success": "green",
            "error": "red",
            "warning": "yellow",
            "muted": "subtext0",
            "dim": "subtext0",
            "text": "text",
            "thinkingText": "thinking",
            "selectedBg": "surface0",
            "userMessageBg": "surface0",
            "userMessageText": "text",
            "customMessageBg": "panelBg",
            "customMessageText": "text",
            "customMessageLabel": "secondary",
            "toolPendingBg": "panelBg",
            "toolSuccessBg": "panelBg",
            "toolErrorBg": "panelBg",
            "toolTitle": "text",
            "toolOutput": "subtext0",
            "mdHeading": "primary",
            "mdLink": "blue",
            "mdLinkUrl": "subtext0",
            "mdCode": "green",
            "mdCodeBlock": "text",
            "mdCodeBlockBorder": "surface1",
            "mdQuote": "subtext0",
            "mdQuoteBorder": "surface1",
            "mdHr": "surface2",
            "mdListBullet": "primary",
            "toolDiffAdded": "green",
            "toolDiffRemoved": "red",
            "toolDiffContext": "subtext0",
            "syntaxComment": "subtext0",
            "syntaxKeyword": "magenta",
            "syntaxFunction": "blue",
            "syntaxVariable": "text",
            "syntaxString": "green",
            "syntaxNumber": "yellow",
            "syntaxType": "cyan",
            "syntaxOperator": "cyan",
            "syntaxPunctuation": "subtext0",
            "thinkingOff": "surface1",
            "thinkingMinimal": "subtext0",
            "thinkingLow": "blue",
            "thinkingMedium": "primary",
            "thinkingHigh": "rose",
            "thinkingXhigh": "red",
            "thinkingMax": "red",
            "bashMode": "green"
        },
        "export": {
            "pageBg": palette.get("base", "#1d2021"),
            "cardBg": palette.get("surface0", "#282828"),
            "infoBg": palette.get("mantle", "#181a1b")
        }
    }
    
    try:
        import json
        pi_theme_path.write_text(json.dumps(theme_data, indent=2))
        
        settings_path = Path.home() / ".pi/agent/settings.json"
        if settings_path.exists():
            settings = json.loads(settings_path.read_text())
            settings["theme"] = "morandi"
            settings_path.write_text(json.dumps(settings, indent=2))
    except Exception as e:
        print(f"Failed to write pi theme: {e}")


def write_niri(palette):
    kdl = f"""// Auto-generated by morandi-gen.py — do not edit manually
layout {{
    focus-ring {{
        width 1
        active-gradient from="{palette['iris']}" to="{palette['pine']}" angle=45 relative-to="workspace-view"
        inactive-gradient from="{palette['surface0']}" to="{palette['surface1']}" angle=45 relative-to="workspace-view"
    }}
    border {{
        off
    }}
    shadow {{
        color "{palette['surface0']}70"
    }}
    tab-indicator {{
        active-color "{palette['iris']}"
        inactive-color "{palette['surface1']}"
        urgent-color "{palette['love']}"
    }}
    insert-hint {{
        color "{palette['iris']}80"
    }}
}}
recent-windows {{
    open-delay-ms 85
    previews {{
        max-height 360
        max-scale 0.42
    }}
    highlight {{
        padding 14
        corner-radius 16
        active-color "{palette['iris']}"
        urgent-color "{palette['love']}"
    }}
}}
"""
    with open(NIRI_COLORS_KDL, "w") as f:
        f.write(kdl)

def write_mango(palette):
    if not MANGO_CONFIG.exists(): return
    content = MANGO_CONFIG.read_text()
    
    def c(hex_val, alpha="ff"):
        return "0x" + hex_val.lstrip("#").lower() + alpha
        
    replacements = {
        "focuscolor": c(palette["iris"]),
        "bordercolor": c(palette["surface1"]),
        "shadowscolor": c(palette["surface0"], "70"),
        "rootcolor": c(palette["base"]),
        "urgentcolor": c(palette["love"]),
        "overlaycolor": c(palette["iris"]),
        "scratchpadcolor": c(palette["foam"]),
    }
    
    for key, val in replacements.items():
        content = re.sub(fr"^{key}\s*=.*", f"{key}={val}", content, flags=re.MULTILINE)
        
    MANGO_CONFIG.write_text(content)

def write_starship(palette):
    if not STARSHIP_TOML.exists(): return
    with open(STARSHIP_TOML, "r") as f:
        content = f.read()
    keys = ["base", "mantle", "surface0", "surface1", "surface2", "overlay0", "overlay1", "overlay2", "subtext0", "subtext1", "text", "love", "gold", "peach", "rose", "pine", "foam", "iris", "sky"]
    new_palette = "[palettes.custom]\n" + "\n".join(f"{k} = '{palette[k]}'" for k in keys) + "\n"
    content, count = re.subn(r"\[palettes\.custom\][\s\S]*?(?=\n\[|\Z)", new_palette, content)
    if count == 0: content += "\n" + new_palette
    with open(STARSHIP_TOML, "w") as f:
        f.write(content)

def write_fcitx5(palette):
    theme_dir = FCITX5_THEME.parent
    theme_dir.mkdir(parents=True, exist_ok=True)
    tray_outline, tray_text = palette["surface0"], palette["text"]
    bg, hl = palette['fcitx5_bg'], palette['fcitx5_hl_bg']
    pine = palette.get('pine', '#a8aba0')
    bh, bs, bl = hex_to_hsl(bg)
    border = hsl_to_hex(bh, bs, min(bl + 5, 100))

    candidate = palette["fcitx5_candidate"]
    ch, cs, cl = hex_to_hsl(candidate)
    candidate_border = hsl_to_hex(ch, cs, min(cl + 5, 100))

    def background_svg(fill, outline):
        return f'''<svg width="40" height="40" viewBox="0 0 40 40" fill="none" xmlns="http://www.w3.org/2000/svg">
<rect width="40" height="40" rx="8" fill="{fill}"/>
<rect x="0.5" y="0.5" width="39" height="39" rx="8" stroke="{outline}" stroke-opacity="1.0"/>
</svg>'''

    highlight_svg = f'''<svg width="42" height="42" viewBox="0 0 42 42" fill="none" xmlns="http://www.w3.org/2000/svg">
<path d="M41 1V5.51948H36.5293V10.1667H41V31.8333H36.5293V36.8333H41V41H36.5293V36.8333H32.2V41H9.8V36.8333H5.21655V41H1V36.8333H5.21655V31.8333H1V10.1667H5.21655V5.51948H1V1H5.21655V5.51948H9.8V1H20.2H32.2V5.51948H36.5293V1H41Z" fill="{pine}" fill-opacity="0.2"/>
<path d="M5.21655 5.51948H1V1H5.21655V10.1667H1V31.8333H5.21655V41H1V36.8333H9.8V41H32.2V36.8333H41V41H36.5293V31.8333H41V10.1667H36.5293V1H41V5.51948H32.2V1H20.2H9.8V5.51948H5.21655Z" stroke="{pine}" stroke-width="2"/>
</svg>'''

    (theme_dir / "panel.svg").write_text(background_svg(bg, border))
    (theme_dir / "candidate.svg").write_text(background_svg(candidate, candidate_border))
    with open(theme_dir / "highlight.svg", "w") as f: f.write(highlight_svg)

    theme = f"""[Metadata]
Name=bamboo-dark
Version=0.0.1
Author=witt & morandi-gen
Description=古典竹简花纹 Morandi 主题

[InputPanel]
NormalColor={palette['fcitx5_text']}
HighlightColor={palette['fcitx5_hl_text']}
HighlightBackgroundColor={pine}
HighlightCandidateColor={pine}
EnableBlur=False
FullWidthHighlight=True
PageButtonAlignment=Bottom

[InputPanel/BlurMargin]
Left=2
Right=2
Top=2
Bottom=2

[InputPanel/Background]
Image=candidate.svg
Color={candidate}
BorderColor={candidate_border}
BorderWidth=0

[InputPanel/Background/Margin]
Left=12
Right=12
Top=12
Bottom=12

[InputPanel/Highlight]
Image=highlight.svg
Color={candidate}
BorderColor={candidate_border}00
BorderWidth=0
Gravity="Top Left"

[InputPanel/Highlight/Margin]
Left=12
Right=12
Top=1
Bottom=1

[InputPanel/ContentMargin]
Left=10
Right=10
Top=10
Bottom=10

[InputPanel/TextMargin]
Left=10
Right=10
Top=4
Bottom=4

[Menu]
NormalColor={palette['fcitx5_text']}
HighlightCandidateColor={palette['fcitx5_text']}
Spacing=0

[Menu/Background]
Image=panel.svg
Color={bg}
BorderColor={border}
BorderWidth=0

[Menu/Background/Margin]
Left=6
Right=6
Top=6
Bottom=6

[Menu/Highlight]
Image=highlight.svg
Color={bg}
BorderColor={border}00
BorderWidth=0

[Menu/Highlight/Margin]
Left=4
Right=4
Top=2
Bottom=2

[Menu/Separator]
Color={palette['fcitx5_bg_alt']}
BorderColor={palette['fcitx5_bg_alt']}00
BorderWidth=0
"""
    with open(FCITX5_THEME, "w") as f: f.write(theme)
    classicui = Path.home() / ".config/fcitx5/conf/classicui.conf"
    if classicui.exists():
        content = classicui.read_text()
        content = re.sub(r"^Theme=.*", "Theme=bamboo-dark", content, flags=re.MULTILINE)
        content = re.sub(r"^DarkTheme=.*", "DarkTheme=bamboo-dark", content, flags=re.MULTILINE)
        content = re.sub(r"^UseDarkTheme=.*", "UseDarkTheme=False", content, flags=re.MULTILINE)
        if "Vertical Candidate List=" in content:
            content = re.sub(r"^Vertical Candidate List=.*", "Vertical Candidate List=True", content, flags=re.MULTILINE)
        else:
            content += "\nVertical Candidate List=True\n"
        content = re.sub(r"^TrayOutlineColor=.*", f"TrayOutlineColor={tray_outline}", content, flags=re.MULTILINE)
        content = re.sub(r"^TrayTextColor=.*", f"TrayTextColor={tray_text}", content, flags=re.MULTILINE)
        classicui.write_text(content)

def write_fastfetch(palette):
    if not FASTFETCH_CONFIG.exists():
        return
    sep = palette['overlay0']
    config = f"""{{
    "$schema": "https://github.com/fastfetch-cli/fastfetch/raw/dev/doc/json_schema.json",
    "logo": {{
        "type": "chafa",
        "source": "/home/lanrhyme/.config/fastfetch/avatar.png",
        "width": 40,
        "height": 19,
        "padding": {{ "top": 2, "right": 2 }}
    }},
    "display": {{
        "separator": "  ",
        "disableLinewrap": true,
        "color": {{
            "keys": "{palette['iris']}",
            "title": "{palette['text']}"
        }}
    }},
    "modules": [
        {{ "type": "title", "color": {{ "user": "{palette['text']}", "at": "{palette['iris']}", "host": "{palette['pine']}" }} }},
        {{ "type": "separator", "string": "─", "times": 40, "outputColor": "{sep}" }},
        {{ "type": "os", "key": "  \uf30e OS" }},
        {{ "type": "kernel", "key": "  \uf331 Kernel" }},
        {{ "type": "uptime", "key": "  \uf017 Uptime" }},
        {{ "type": "packages", "key": "  \uf2dc Packages" }},
        {{ "type": "shell", "key": "  \uf489 Shell" }},
        {{ "type": "terminal", "key": "  \uf120 Terminal" }},
        {{ "type": "terminalfont", "key": "  \U000F0295 Font" }},
        {{ "type": "de", "key": "  \uf35e DE" }},
        {{ "type": "wm", "key": "  \uf2d2 WM" }},
        {{ "type": "separator", "string": "─", "times": 40, "outputColor": "{sep}" }},
        {{ "type": "host", "key": "  \U000F0A58 Host" }},
        {{ "type": "cpu", "key": "  \uf2db CPU" }},
        {{ "type": "gpu", "key": "  \uf26c GPU" }},
        {{ "type": "memory", "key": "  \uf0e4 Memory" }},
        {{ "type": "disk", "key": "  \uf0a0 Disk" }},
        {{ "type": "display", "key": "  \U000F0359 Display" }},
        {{ "type": "separator", "string": "─", "times": 40, "outputColor": "{sep}" }},
        {{ "type": "localip", "key": "  \U000F0A60 Local IP" }},
        {{ "type": "colors", "symbol": "circle", "paddingLeft": 2 }}
    ]
}}
"""
    FASTFETCH_CONFIG.write_text(config)

ALACRITTY_THEME = Path.home() / ".config/alacritty/themes/noctalia.toml"

def write_alacritty(palette):
    if not ALACRITTY_TOML.exists(): return

    ALACRITTY_THEME.parent.mkdir(parents=True, exist_ok=True)
    theme_content = f"""# Auto-generated Morandi theme by morandi-gen.py
[colors.primary]
background = '{palette["term_bg"]}'
foreground = '{palette["text"]}'

[colors.cursor]
text = '{palette["base"]}'
cursor = '{palette["iris"]}'

[colors.vi_mode_cursor]
text = '{palette["base"]}'
cursor = '{palette["foam"]}'

[colors.search.matches]
foreground = '{palette["base"]}'
background = '{palette["term_yellow"]}'

[colors.search.focused_match]
foreground = '{palette["base"]}'
background = '{palette["term_blue"]}'

[colors.footer_bar]
foreground = '{palette["text"]}'
background = '{palette["mantle"]}'

[colors.hints.start]
foreground = '{palette["base"]}'
background = '{palette["term_yellow"]}'

[colors.hints.end]
foreground = '{palette["base"]}'
background = '{palette["term_magenta"]}'

[colors.selection]
text = '{palette["text"]}'
background = '{palette["surface2"]}'

[colors.normal]
black = '{palette["surface1"]}'
red = '{palette["term_red"]}'
green = '{palette["term_green"]}'
yellow = '{palette["term_yellow"]}'
blue = '{palette["term_blue"]}'
magenta = '{palette["term_magenta"]}'
cyan = '{palette["term_cyan"]}'
white = '{palette["text"]}'

[colors.bright]
black = '{palette["surface2"]}'
red = '{palette["term_bright_red"]}'
green = '{palette["term_bright_green"]}'
yellow = '{palette["term_bright_yellow"]}'
blue = '{palette["term_bright_blue"]}'
magenta = '{palette["term_bright_magenta"]}'
cyan = '{palette["term_bright_cyan"]}'
white = '{palette["text"]}'

[colors.dim]
black = '{palette["surface0"]}'
red = '{palette["term_dim_red"]}'
green = '{palette["term_dim_green"]}'
yellow = '{palette["term_dim_yellow"]}'
blue = '{palette["term_dim_blue"]}'
magenta = '{palette["term_dim_magenta"]}'
cyan = '{palette["term_dim_cyan"]}'
white = '{palette["subtext0"]}'
"""
    ALACRITTY_THEME.write_text(theme_content)

    content = ALACRITTY_TOML.read_text()
    # Clean up redundant inline color blocks in alacritty.toml since themes/noctalia.toml is imported
    cleaned = re.sub(r"\[colors\.(?:primary|normal|bright|cursor|selection)\][\s\S]*?(?=\n\[|\Z)", "", content)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    if cleaned != content:
        ALACRITTY_TOML.write_text(cleaned)

GHOSTTY_THEME = Path.home() / ".config/ghostty/theme"

def write_ghostty(palette):
    GHOSTTY_THEME.parent.mkdir(parents=True, exist_ok=True)
    theme_content = f"""# Auto-generated Morandi theme by morandi-gen.py
palette = 0={palette["surface1"]}
palette = 1={palette["term_red"]}
palette = 2={palette["term_green"]}
palette = 3={palette["term_yellow"]}
palette = 4={palette["term_blue"]}
palette = 5={palette["term_magenta"]}
palette = 6={palette["term_cyan"]}
palette = 7={palette["text"]}
palette = 8={palette["surface2"]}
palette = 9={palette["term_bright_red"]}
palette = 10={palette["term_bright_green"]}
palette = 11={palette["term_bright_yellow"]}
palette = 12={palette["term_bright_blue"]}
palette = 13={palette["term_bright_magenta"]}
palette = 14={palette["term_bright_cyan"]}
palette = 15={palette["text"]}
background = {palette["term_bg"]}
foreground = {palette["text"]}
cursor-color = {palette["iris"]}
cursor-text = {palette["base"]}
selection-background = {palette["surface2"]}
selection-foreground = {palette["text"]}
"""
    GHOSTTY_THEME.write_text(theme_content)

def hex_to_rgb(hex_color):
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def write_kde(colors):
    def rgb_str(c): return f"{c[0]},{c[1]},{c[2]}"
    bg, surface, surface_var = hex_to_rgb(colors["background"]), hex_to_rgb(colors["surface_container"]), hex_to_rgb(colors["surface_variant"])
    primary, primary_cont = hex_to_rgb(colors["primary"]), hex_to_rgb(colors["primary_container"])
    on_surface, on_surface_var, on_primary = hex_to_rgb(colors["on_surface"]), hex_to_rgb(colors["on_surface_variant"]), hex_to_rgb(colors["on_primary"])
    error, window_bg = hex_to_rgb(colors["error"]), hex_to_rgb(colors["surface_container_low"])
    content = f"""[General]\nName=Morandi Dark\nshadeSortColumn=true\n
[Colors:Button]
BackgroundNormal={rgb_str(surface)}\nBackgroundAlternate={rgb_str(surface)}
ForegroundNormal={rgb_str(on_surface)}\nForegroundInactive={rgb_str(on_surface_var)}
ForegroundActive={rgb_str(primary)}\nForegroundLink={rgb_str(primary)}\nForegroundNegative={rgb_str(error)}
DecorationFocus={rgb_str(primary_cont)}\nDecorationHover={rgb_str(primary)}
[Colors:View]
BackgroundNormal={rgb_str(bg)}\nBackgroundAlternate={rgb_str(surface_var)}
ForegroundNormal={rgb_str(on_surface)}\nForegroundInactive={rgb_str(on_surface_var)}
ForegroundActive={rgb_str(primary)}\nForegroundLink={rgb_str(primary)}\nForegroundNegative={rgb_str(error)}
DecorationFocus={rgb_str(primary_cont)}\nDecorationHover={rgb_str(primary)}
[Colors:Window]
BackgroundNormal={rgb_str(window_bg)}\nBackgroundAlternate={rgb_str(window_bg)}
ForegroundNormal={rgb_str(on_surface)}\nForegroundInactive={rgb_str(on_surface_var)}
ForegroundActive={rgb_str(primary)}\nForegroundLink={rgb_str(primary)}\nForegroundNegative={rgb_str(error)}
DecorationFocus={rgb_str(primary_cont)}\nDecorationHover={rgb_str(primary)}
[Colors:Selection]
BackgroundNormal={rgb_str(primary_cont)}\nBackgroundAlternate={rgb_str(primary_cont)}
ForegroundNormal={rgb_str(on_primary)}\nForegroundInactive={rgb_str(on_primary)}\nForegroundActive={rgb_str(on_primary)}
ForegroundLink={rgb_str(on_primary)}\nForegroundNegative={rgb_str(error)}
DecorationFocus={rgb_str(primary_cont)}\nDecorationHover={rgb_str(primary)}
[WM]
activeBackground={rgb_str(surface)}\nactiveForeground={rgb_str(on_surface)}
inactiveBackground={rgb_str(bg)}\ninactiveForeground={rgb_str(on_surface_var)}
activeTitleBtnBg={rgb_str(primary_cont)}\ninactiveTitleBtnBg={rgb_str(surface)}\n"""
    KDE_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    KDE_OUTPUT.write_text(content)

def write_blender(palette):
    """Generate Morandi Blender theme via XML string replacement on Eclipse baseline."""
    THEME_DIR = Path.home() / ".config/blender/5.1/scripts/presets/interface_theme"
    THEME_DIR.mkdir(parents=True, exist_ok=True)
    xml_path = THEME_DIR / "Morandi.xml"

    baseline = Path(__file__).parent / "blender-eclipse-theme.xml"
    if not baseline.exists():
        print(f"Baseline XML not found: {baseline}")
        return

    def rgba(h, a="ff"):
        return f"#{h.lstrip('#')}{a}"

    m = palette
    # The Eclipse theme uses #242bf0 as its primary blue accent
    # We replace all color values systematically
    replacements = {
        # ── Primary accent (the big blue #242bf0 -> iris) ──
        "#242bf0":   rgba(m["iris"]),
        "#242bf0ff": rgba(m["iris"]),
        "#242bf033": rgba(m["iris"], "33"),
        "#242bf040": rgba(m["iris"], "40"),
        "#242bf002": rgba(m["iris"], "02"),

        # ── Backgrounds ──
        "#080808":   rgba(m["mantle"]),
        "#080808ff": rgba(m["mantle"]),
        "#08080800": rgba(m["mantle"], "00"),
        "#080808b3": rgba(m["mantle"], "b3"),
        "#121216":   rgba(m["base"]),
        "#18191e":   rgba(m["base"]),
        "#18191eff": rgba(m["base"]),
        "#18191e00": rgba(m["base"], "00"),
        "#18191eab": rgba(m["base"], "ab"),
        "#18191e66": rgba(m["base"], "66"),
        "#1b1c21ff": rgba(m["surface0"]),
        "#020202":   rgba(m["mantle"]),
        "#030303ff": rgba(m["mantle"]),
        "#0d0d0d":   rgba(m["mantle"]),
        "#0d0d0dff": rgba(m["mantle"]),
        "#0d0d0d00": rgba(m["mantle"], "00"),
        "#202124ff": rgba(m["surface0"]),
        "#22232dff": rgba(m["surface0"]),
        "#23252aff": rgba(m["surface1"]),
        "#23252a00": rgba(m["surface1"], "00"),
        "#23252aff": rgba(m["surface1"]),
        "#27292eff": rgba(m["surface1"]),
        "#292b339c": rgba(m["surface1"], "9c"),
        "#292c3373": rgba(m["surface1"], "73"),
        "#2c2e3b":   rgba(m["surface0"]),
        "#2e2f3b":   rgba(m["surface0"]),
        "#2f313b":   rgba(m["surface0"]),
        "#24262e":   rgba(m["surface1"]),
        "#24262eff": rgba(m["surface1"]),
        "#393d45ff": rgba(m["surface1"]),
        "#414452":   rgba(m["surface1"]),
        "#424552":   rgba(m["surface0"]),
        "#484a52ff": rgba(m["surface1"]),
        "#484a5200": rgba(m["surface1"], "00"),
        "#60636eff": rgba(m["surface2"]),
        "#17191f":   rgba(m["mantle"]),

        # ── Text ──
        "#d2d4d9":   rgba(m["text"]),
        "#d2d4d9ff": rgba(m["text"]),
        "#d0d6e0":   rgba(m["text"]),
        "#f8f8f9":   rgba(m["text"]),
        "#f8f8f9ff": rgba(m["text"]),
        "#f7f8f8":   rgba(m["text"]),
        "#e4e7f0":   rgba(m["text"]),
        "#eeefff":   rgba(m["text"]),
        "#eeeeee":   rgba(m["text"]),
        "#e6e6e6":   rgba(m["text"]),
        "#ffffff":   rgba(m["text"]),
        "#b2b3b8":   rgba(m["subtext0"]),
        "#bbbdc2":   rgba(m["subtext0"]),
        "#88898c":   rgba(m["subtext0"]),
        "#a2a9b8":   rgba(m["subtext0"]),
        "#717482":   rgba(m["subtext0"]),
        "#717480":   rgba(m["subtext0"]),
        "#66676e":   rgba(m["subtext0"]),
        "#585b69":   rgba(m["subtext0"]),
        "#b7b7b8":   rgba(m["subtext0"]),

        # ── Active / selection (Eclipse blue -> gold) ──
        "#eef4ff":   rgba(m["gold"]),
        "#f8f8f9":   rgba(m["text"]),

        # ── Greens ──
        "#26ff8a":   rgba(m["pine"]),
        "#33ff9d":   rgba(m["pine"]),
        "#54ffcc":   rgba(m["pine"]),
        "#26ffbe":   rgba(m["pine"]),
        "#78f244":   rgba(m["pine"]),
        "#94e575":   rgba(m["pine"]),
        "#95d600":   rgba(m["pine"]),
        "#188625":   rgba(m["pine"]),
        "#61c042":   rgba(m["pine"]),
        "#53992e":   rgba(m["pine"]),
        "#38a600":   rgba(m["pine"]),
        "#409030":   rgba(m["pine"]),
        "#40c030":   rgba(m["pine"]),
        "#3c5e03":   rgba(m["pine"]),
        "#156e49":   rgba(m["pine"]),
        "#036950":   rgba(m["pine"]),
        "#008062":   rgba(m["pine"]),
        "#0e7ee6":   rgba(m["sky"]),
        "#0ee68b":   rgba(m["pine"]),
        "#00ff00ff": rgba(m["pine"]),

        # ── Reds ──
        "#ff337c":   rgba(m["love"]),
        "#f02814":   rgba(m["love"]),
        "#ff4d84":   rgba(m["love"]),
        "#ff2674":   rgba(m["love"]),
        "#771111":   rgba(m["love"]),
        "#e8b3cc":   rgba(m["rose"]),
        "#f28080":   rgba(m["love"]),
        "#ff1900":   rgba(m["love"]),
        "#740d00":   rgba(m["love"]),
        "#cc5a52":   rgba(m["love"]),
        "#e63776":   rgba(m["love"]),
        "#f090a0":   rgba(m["rose"]),
        "#803232":   rgba(m["love"]),
        "#8054ff":   rgba(m["iris"]),
        "#5e26ff":   rgba(m["iris"]),
        "#548eff":   rgba(m["sky"]),
        "#2670ff":   rgba(m["sky"]),
        "#ff5491":   rgba(m["rose"]),
        "#994030":   rgba(m["peach"]),
        "#f0af90":   rgba(m["peach"]),
        "#803060":   rgba(m["rose"]),
        "#cc0099":   rgba(m["rose"]),
        "#dd23dd":   rgba(m["rose"]),
        "#ff0000ff": rgba(m["love"]),

        # ── Golds / yellows ──
        "#edba18":   rgba(m["gold"]),
        "#ffc300":   rgba(m["gold"]),
        "#f0ff40":   rgba(m["gold"]),
        "#909000":   rgba(m["gold"]),
        "#a28962":   rgba(m["gold"]),
        "#cc7529":   rgba(m["peach"]),
        "#d26400":   rgba(m["peach"]),
        "#ac8737":   rgba(m["gold"]),
        "#ffaf23":   rgba(m["gold"]),
        "#ffff00":   rgba(m["gold"]),
        "#ebc80f":   rgba(m["gold"]),
        "#f4c90c":   rgba(m["gold"]),
        "#eec236":   rgba(m["gold"]),
        "#f3ff00":   rgba(m["gold"]),
        "#d4a233":   rgba(m["gold"]),

        # ── Blues -> morandi sky/iris ──
        "#2670ff":   rgba(m["sky"]),
        "#63ffff":   rgba(m["sky"]),
        "#2e75db":   rgba(m["sky"]),
        "#5db6ea":   rgba(m["sky"]),
        "#00a5ff":   rgba(m["sky"]),
        "#00ffff":   rgba(m["sky"]),
        "#22dddd":   rgba(m["sky"]),
        "#50c8ff":   rgba(m["sky"]),
        "#8cffff":   rgba(m["sky"]),
        "#2361dd":   rgba(m["sky"]),
        "#0000cc":   rgba(m["sky"]),
        "#48d9e6":   rgba(m["sky"]),
        "#93dbe8":   rgba(m["sky"]),
        "#54bfed":   rgba(m["sky"]),
        "#28487d":   rgba(m["sky"]),
        "#4444ff":   rgba(m["sky"]),
        "#232374":   rgba(m["sky"]),
        "#096494":   rgba(m["sky"]),
        "#2a2482":   rgba(m["iris"]),
        "#551a80":   rgba(m["iris"]),
        "#9c73e6":   rgba(m["iris"]),
        "#8d59da":   rgba(m["iris"]),
        "#692196":   rgba(m["iris"]),
        "#332642":   rgba(m["mantle"]),
        "#867acc":   rgba(m["iris"]),
        "#3a40f099": rgba(m["iris"], "99"),
        "#32369966": rgba(m["iris"], "66"),
        "#252ab4":   rgba(m["iris"]),
        "#1d3c692a": rgba(m["iris"], "2a"),

        # ── Teals ──
        "#00c3c3":   rgba(m["sky"]),
        "#118f8f":   rgba(m["sky"]),
        "#4c9797":   rgba(m["sky"]),
        "#084d4d":   rgba(m["sky"]),
        "#54ffff":   rgba(m["sky"]),
        "#33ffff":   rgba(m["sky"]),
        "#1f7a7a":   rgba(m["sky"]),
        "#2b3d3d":   rgba(m["mantle"]),

        # ── Oranges / warm ──
        "#c4753b":   rgba(m["peach"]),
        "#6e3d15":   rgba(m["peach"]),
        "#834326":   rgba(m["peach"]),
        "#8b5811":   rgba(m["peach"]),
        "#bd6a11":   rgba(m["peach"]),
        "#7a5441":   rgba(m["peach"]),
        "#996952":   rgba(m["peach"]),
        "#8f6e56":   rgba(m["peach"]),
        "#6278a3":   rgba(m["sky"]),
        "#8c548c":   rgba(m["iris"]),
        "#7b5f80":   rgba(m["rose"]),
        "#568f6d":   rgba(m["pine"]),
        "#8f5656":   rgba(m["love"]),
        "#9f926f":   rgba(m["peach"]),
        "#689d06":   rgba(m["pine"]),
        "#ff734d":   rgba(m["peach"]),
        "#e62e67":   rgba(m["love"]),

        # ── NLA / strip fills ──
        "#0d0d0d":   rgba(m["mantle"]),
        "#1c2630":   rgba(m["mantle"]),
        "#332642":   rgba(m["mantle"]),
        "#664162":   rgba(m["mantle"]),
        "#76512f":   rgba(m["mantle"]),
        "#33527f":   rgba(m["mantle"]),
        "#7d7d3a":   rgba(m["mantle"]),
        "#4d3b174d": rgba(m["mantle"], "4d"),
        "#4df31a":   rgba(m["pine"]),

        # ── Misc ──
        "#4da84d":   rgba(m["pine"]),
        "#a33535":   rgba(m["love"]),
        "#7fff7f":   rgba(m["pine"]),
        "#ccad63":   rgba(m["gold"]),
        "#cc6670":   rgba(m["rose"]),
        "#e19658":   rgba(m["peach"]),
        "#00d4a3":   rgba(m["pine"]),
        "#74a2ff":   rgba(m["sky"]),
        "#ab3c48":   rgba(m["love"]),
        "#f1a355":   rgba(m["peach"]),
        "#f1dc55":   rgba(m["gold"]),
        "#7bcc7b":   rgba(m["pine"]),
        "#c673b8":   rgba(m["rose"]),
        "#519fcc":   rgba(m["sky"]),
        "#99995c":   rgba(m["gold"]),
        "#7b995c":   rgba(m["pine"]),
        "#cc8a48":   rgba(m["peach"]),
        "#b3a33f":   rgba(m["gold"]),
        "#5c995c":   rgba(m["pine"]),
        "#8d59da":   rgba(m["iris"]),
        "#1e9109":   rgba(m["pine"]),
        "#59b70b":   rgba(m["pine"]),
        "#83ef1d":   rgba(m["pine"]),
        "#0a3694":   rgba(m["sky"]),
        "#3667df":   rgba(m["sky"]),
        "#5ec1ef":   rgba(m["sky"]),
        "#a9294e":   rgba(m["love"]),
        "#c1416a":   rgba(m["love"]),
        "#f05d91":   rgba(m["rose"]),
        "#430c78":   rgba(m["iris"]),
        "#543aa3":   rgba(m["iris"]),
        "#8764d5":   rgba(m["iris"]),
        "#24785a":   rgba(m["pine"]),
        "#3c9579":   rgba(m["pine"]),
        "#6fb6ab":   rgba(m["sky"]),
        "#4b707c":   rgba(m["sky"]),
        "#6a8691":   rgba(m["sky"]),
        "#9bc2cd":   rgba(m["sky"]),
        "#6f2f6a":   rgba(m["iris"]),
        "#9845be":   rgba(m["iris"]),
        "#d330d6":   rgba(m["rose"]),
        "#6c8e22":   rgba(m["pine"]),
        "#7fb022":   rgba(m["pine"]),
        "#bbef5b":   rgba(m["pine"]),
        "#1e2024":   rgba(m["mantle"]),
        "#484c56":   rgba(m["surface1"]),
        "#08310e":   rgba(m["pine"]),
        "#1c430b":   rgba(m["pine"]),
        "#34622b":   rgba(m["pine"]),
        "#f74018":   rgba(m["peach"]),
        "#f66913":   rgba(m["peach"]),
        "#fa9900":   rgba(m["gold"]),
        "#1e9109":   rgba(m["pine"]),
        "#59b70b":   rgba(m["pine"]),
        "#83ef1d":   rgba(m["pine"]),
        "#0a3694":   rgba(m["sky"]),
        "#3667df":   rgba(m["sky"]),
        "#5ec1ef":   rgba(m["sky"]),
        "#a9294e":   rgba(m["love"]),
        "#c1416a":   rgba(m["love"]),
        "#f05d91":   rgba(m["rose"]),
        "#430c78":   rgba(m["iris"]),
        "#543aa3":   rgba(m["iris"]),
        "#8764d5":   rgba(m["iris"]),
        "#24785a":   rgba(m["pine"]),
        "#3c9579":   rgba(m["pine"]),
        "#6fb6ab":   rgba(m["sky"]),
        "#4b707c":   rgba(m["sky"]),
        "#6a8691":   rgba(m["sky"]),
        "#9bc2cd":   rgba(m["sky"]),

        # ── Preview stitch ──
        "#7f7f0033": rgba(m["gold"], "33"),
        "#ff00ff33": rgba(m["rose"], "33"),
        "#0000ff33": rgba(m["sky"], "33"),
        "#e1d2c323": rgba(m["peach"], "23"),

        # ── Remaining blues from Eclipse ──
        "#191d8080": rgba(m["sky"], "80"),
        "#0046cc02": rgba(m["sky"], "02"),
        "#0051f033": rgba(m["sky"], "33"),
        "#3339ff":   rgba(m["iris"]),
        "#1317801a": rgba(m["iris"], "1a"),
        "#001566":   rgba(m["iris"]),
        "#0000ff":   rgba(m["sky"]),
        "#c4c4ff":   rgba(m["sky"]),
        "#0000ff33": rgba(m["sky"], "33"),

        # ── Transparent / overlay fills ──
        "#ffffff04": rgba(m["mantle"], "04"),
        "#ffffff05": rgba(m["mantle"], "05"),
        "#ffffff0a": rgba(m["mantle"], "0a"),
        "#ffffff15": rgba(m["mantle"], "15"),
        "#ffffff1a": rgba(m["mantle"], "1a"),
        "#ffffff1f": rgba(m["mantle"], "1f"),
        "#ffffff26": rgba(m["mantle"], "26"),
        "#ffffff30": rgba(m["mantle"], "30"),
        "#ffffff33": rgba(m["mantle"], "33"),
        "#ffffff4d": rgba(m["mantle"], "4d"),
        "#ffffff80": rgba(m["text"], "80"),
        "#ffffff8f": rgba(m["text"], "8f"),
        "#ffffffb3": rgba(m["text"], "b3"),
        "#ffffffff": rgba(m["text"]),
        "#00000080": rgba(m["mantle"], "80"),
        "#00000099": rgba(m["mantle"], "99"),
        "#0000004d": rgba(m["mantle"], "4d"),
        "#000000ff": rgba(m["mantle"]),
        "#000000":   rgba(m["mantle"]),
        "#0000ffb3": rgba(m["sky"], "b3"),

        # ── Special view3d ──
        "#ececff33": rgba(m["surface1"], "33"),
        "#50c8ff0f": rgba(m["sky"], "0f"),

        # ── Info bar ──
        "#120730ff": rgba(m["mantle"]),
        "#460ee6":   rgba(m["iris"]),
        "#07301fff": rgba(m["mantle"]),
    }

    xml_content = baseline.read_text()

    # Apply replacements (longest first to avoid partial matches)
    for old, new in sorted(replacements.items(), key=lambda x: -len(x[0])):
        xml_content = xml_content.replace(old, new)

    # Rename theme
    xml_content = xml_content.replace(
        'name="Eclipse"',
        'name="Morandi"'
    ).replace(
        '<ThemeUserInterface',
        '<ThemeUserInterface name="Morandi"'
    )

    # Playhead: mid-dark bg so white text is readable
    xml_content = xml_content.replace(
        'playhead="#afac9cff"',
        'playhead="#302f2cff"'
    )
    xml_content = xml_content.replace(
        'time_marker_selected="#f2f2f2b3"',
        'time_marker_selected="#111112b3"'
    )

    xml_path.write_text(xml_content)
    print(f"Morandi theme written to {xml_path}")

    # Auto-install via Blender
    subprocess.run([
        "blender", "-b", "--python-expr",
        f"import bpy; bpy.ops.preferences.theme_install(filepath='{xml_path}')"
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def write_godot(palette):
    godot_settings = list(Path.home().glob(".config/godot/editor_settings-*.tres"))
    if not godot_settings: return
    
    def hex_to_color(hex_str):
        hex_str = hex_str.lstrip('#')
        r, g, b = (int(hex_str[i:i+2], 16)/255.0 for i in (0, 2, 4))
        return f"Color({r:.3f}, {g:.3f}, {b:.3f}, 1)"
        
    base_color = hex_to_color(palette["base"])
    accent_color = hex_to_color(palette["iris"])
    
    for path in godot_settings:
        content = path.read_text()
        content = re.sub(r'interface/theme/base_color\s*=\s*Color\([^)]+\)', f'interface/theme/base_color = {base_color}', content)
        content = re.sub(r'interface/theme/accent_color\s*=\s*Color\([^)]+\)', f'interface/theme/accent_color = {accent_color}', content)
        content = re.sub(r'interface/theme/color_preset\s*=\s*".*"', 'interface/theme/color_preset = "Custom"', content)
        path.write_text(content)

def write_obs(palette):
    obs_theme_dir = Path.home() / ".config/obs-studio/themes"
    obs_theme_dir.mkdir(parents=True, exist_ok=True)
    
    def rgb_str(hex_c):
        r, g, b = hex_to_rgb(hex_c)
        return f"rgb({r},{g},{b})"
        
    def darken(hex_c, amount=10):
        return morandi(hex_c, 0, -amount, 0, 100)

    obs_iris = darken(palette['iris'], 12)
    obs_foam = darken(palette['foam'], 12)
    obs_sky = darken(palette['sky'], 12)

    content = f"""@OBSThemeMeta {{
    name: 'Morandi';
    id: 'com.obsproject.Yami.Morandi';
    extends: 'com.obsproject.Yami';
    author: 'morandi-gen';
    dark: 'true';
}}

@OBSThemeVars {{
    --primary: {rgb_str(obs_iris)};
    --primary_light: {rgb_str(obs_foam)};
    --primary_lighter: {rgb_str(obs_sky)};
    --primary_dark: {rgb_str(palette['pine'])};
    --primary_darker: {rgb_str(palette['base'])};

    --blue1: {rgb_str(obs_sky)};
    --blue2: {rgb_str(obs_foam)};
    --blue3: {rgb_str(obs_iris)};
    --blue4: {rgb_str(palette['pine'])};
    --blue5: {rgb_str(palette['surface1'])};
    --blue6: {rgb_str(palette['surface0'])};

    --bg_base: {rgb_str(palette['mantle'])};
    --bg_window: {rgb_str(palette['base'])};
    --bg_preview: {rgb_str(palette['mantle'])};

    --border_color: {rgb_str(palette['surface1'])};

    --input_bg: {rgb_str(palette['surface0'])};
    --input_bg_hover: {rgb_str(palette['surface1'])};
    --input_bg_focus: {rgb_str(palette['surface1'])};

    --list_item_bg_selected: {rgb_str(palette['surface0'])};
    --list_item_bg_hover: {rgb_str(palette['surface1'])};

    --input_border: {rgb_str(palette['surface2'])};
    --input_border_hover: {rgb_str(obs_iris)};
    --input_border_focus: {rgb_str(obs_iris)};

    --button_bg: {rgb_str(palette['surface0'])};
    --button_bg_hover: {rgb_str(palette['surface1'])};
    --button_bg_down: {rgb_str(palette['surface2'])};
    --button_bg_disabled: {rgb_str(palette['mantle'])};

    --button_bg_red: {rgb_str(palette['love'])};
    --button_bg_red_hover: {rgb_str(palette['rose'])};
    --button_bg_red_down: {rgb_str(palette['love'])};

    --button_border: {rgb_str(palette['surface2'])};
    --button_border_hover: {rgb_str(obs_iris)};
    --button_border_focus: {rgb_str(obs_iris)};

    --tab_bg: {rgb_str(palette['surface0'])};
    --tab_bg_hover: {rgb_str(palette['surface1'])};
    --tab_bg_down: {rgb_str(palette['surface2'])};
    --tab_bg_disabled: {rgb_str(palette['mantle'])};

    --tab_border: {rgb_str(palette['surface0'])};
    --tab_border_hover: {rgb_str(palette['surface2'])};
    --tab_border_focus: {rgb_str(palette['surface2'])};
    --tab_border_selected: {rgb_str(obs_iris)};

    --scrollbar_handle: {rgb_str(palette['surface1'])};
    --scrollbar_hover: {rgb_str(palette['surface2'])};
    --scrollbar_down: {rgb_str(palette['surface0'])};
    --scrollbar_border: {rgb_str(palette['surface1'])};

    --toolbutton_bg: {rgb_str(palette['surface0'])};
    --toolbutton_bg_hover: {rgb_str(palette['surface1'])};
    --toolbutton_bg_down: {rgb_str(palette['surface2'])};
    --toolbutton_bg_disabled: {rgb_str(palette['mantle'])};
}}
"""
    (obs_theme_dir / "Yami_Morandi.ovt").write_text(content)
    
    obs_config = Path.home() / ".config/obs-studio/global.ini"
    if obs_config.exists():
        conf = obs_config.read_text()
        conf = re.sub(r"^CurrentTheme3=.*", "CurrentTheme3=Yami_Morandi", conf, flags=re.MULTILINE)
        obs_config.write_text(conf)

def write_clash_verge(palette):
    config_path = Path.home() / ".local/share/io.github.clash-verge-rev.clash-verge-rev/verge.yaml"
    if not config_path.exists():
        return

    content = config_path.read_text()

    css = f""":root {{
  --joy-palette-background-body: {palette['base']} !important;
  --joy-palette-background-surface: {palette['surface0']} !important;
  --joy-palette-background-level1: {palette['surface1']} !important;
  --joy-palette-background-level2: {palette['surface2']} !important;
  --joy-palette-background-level3: {palette['overlay0']} !important;
  --mui-palette-background-default: {palette['base']} !important;
  --mui-palette-background-paper: {palette['surface0']} !important;
  --bg-base: {palette['base']} !important;
  --bg-surface: {palette['surface0']} !important;
  --mui-palette-primary-contrastText: #ffffff !important;
  --joy-palette-primary-solidColor: #ffffff !important;
}}
body, #root, main, .MuiDrawer-paper, .MuiAppBar-root, .layout-content, .page, .page-content {{
  background-color: {palette['base']} !important;
  background-image: none !important;
  color: {palette['text']} !important;
}}
.MuiPaper-root, .MuiCard-root, .MuiDialog-paper, .MuiPopover-paper {{
  background-color: {palette['surface0']} !important;
  background-image: none !important;
  border-radius: 12px !important;
  border: 1px solid {palette['surface1']} !important;
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.15) !important;
}}
.Mui-selected, .Mui-selected *, .MuiButton-containedPrimary, .MuiButton-containedPrimary *, .clash-active {{
  color: #ffffff !important;
}}
* {{
  transition: background-color 0.4s cubic-bezier(0.4, 0, 0.2, 1), 
              border-color 0.4s cubic-bezier(0.4, 0, 0.2, 1),
              color 0.4s cubic-bezier(0.4, 0, 0.2, 1),
              box-shadow 0.4s cubic-bezier(0.4, 0, 0.2, 1),
              transform 0.3s cubic-bezier(0.4, 0, 0.2, 1) !important;
}}
.MuiButtonBase-root:hover, .MuiMenuItem-root:hover, .clash-hover-effect:hover {{
  transform: translateY(-2px) !important;
  box-shadow: 0 6px 16px rgba(0,0,0,0.2) !important;
}}
.MuiButtonBase-root:active, .MuiMenuItem-root:active, .clash-hover-effect:active {{
  transform: translateY(1px) !important;
  box-shadow: none !important;
}}"""

    css_indented = "\n    ".join(css.split("\n"))
    
    theme_setting = f"theme_setting:\n  primary_color: '{palette['iris']}'\n  secondary_color: '{palette['foam']}'\n  info_color: '{palette['sky']}'\n  error_color: '{palette['love']}'\n  warning_color: '{palette['gold']}'\n  success_color: '{palette['pine']}'\n  css_injection: |\n    {css_indented}"
    
    if "theme_setting: null" in content:
        content = re.sub(r"^theme_setting:\s*null", theme_setting, content, flags=re.MULTILINE)
    elif re.search(r"^theme_setting:", content, flags=re.MULTILINE):
        content = re.sub(r"^theme_setting:.*(\n\s+.*)*", theme_setting, content, flags=re.MULTILINE)
    else:
        content += "\n" + theme_setting + "\n"
        
    content = re.sub(r"^css_injection:.*(\n\s+.*)*", "", content, flags=re.MULTILINE).strip() + "\n"
        
    config_path.write_text(content)




def apply_system_changes(wallpaper_path=None):
    def run_ignore_missing(*args, **kwargs):
        try:
            subprocess.run(*args, **kwargs)
        except FileNotFoundError:
            pass

    env = os.environ.copy()
    env["DISPLAY"] = ":0"
    env["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"
    run_ignore_missing(["dbus-send", "--session", "--dest=org.kde.plasmashell", "--type=method_call", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", "string: var allDesktops = desktops(); for (var i=0; i<allDesktops.length; i++) { allDesktops[i].wallpaperPlugin = '' }"], env=env, stderr=subprocess.DEVNULL)
    run_ignore_missing(["qdbus", "org.kde.KWin", "/KWin", "reconfigure"], env=env, stderr=subprocess.DEVNULL)
    run_ignore_missing(["niri", "msg", "action", "load-config-file"], stderr=subprocess.DEVNULL)
    run_ignore_missing(["mmsg", "reload_config"], stderr=subprocess.DEVNULL)
    run_ignore_missing(["pkill", "-USR2", "cava"], stderr=subprocess.DEVNULL)
    
    if wallpaper_path and Path(wallpaper_path).exists():
        efi_dir = "/boot/efi"
        subprocess.run(["sudo", "magick", wallpaper_path, "-blur", "0x12", "-resize", "1920x1080!", "-quality", "95", f"{efi_dir}/limine_bg.png"], stderr=subprocess.DEVNULL)
        
    try:
        pid = subprocess.check_output(["pgrep", "-x", "fcitx5"]).decode().strip()
        if pid:
            subprocess.run(["kill", pid])
            subprocess.run(["sleep", "0.3"])
    except subprocess.CalledProcessError:
        pass
    subprocess.Popen(["fcitx5"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

def write_flclash(palette):
    config_path = Path.home() / ".local/share/com.follow.clash/shared_preferences.json"
    if not config_path.exists():
        return
        
    try:
        with open(config_path, "r") as f:
            data = json.load(f)
            
        if "flutter.config" in data:
            flutter_config = json.loads(data["flutter.config"])
            
            hex_color = palette['iris'].lstrip('#')
            if len(hex_color) == 6:
                argb_int = int("ff" + hex_color, 16)
            else:
                argb_int = int(hex_color, 16)
                
            if "themeProps" not in flutter_config:
                flutter_config["themeProps"] = {}
                
            flutter_config["themeProps"]["primaryColor"] = argb_int
            flutter_config["themeProps"]["pureBlack"] = False
            flutter_config["themeProps"]["themeMode"] = "dark"
            
            data["flutter.config"] = json.dumps(flutter_config, separators=(',', ':'))
            
            with open(config_path, "w") as f:
                json.dump(data, f, separators=(',', ':'))
    except Exception as e:
        print(f"Failed to write flclash theme: {e}")

def write_cava(palette):
    cava_dir = Path.home() / ".config/cava"
    theme_dir = cava_dir / "themes"
    theme_dir.mkdir(parents=True, exist_ok=True)
    theme_path = theme_dir / "morandi"
    content = f"""; Auto-generated by morandi-gen.py — do not edit manually
[color]
background = 'default'
foreground = '{palette['iris']}'

gradient = 1
gradient_color_1 = '{palette['sky']}'
gradient_color_2 = '{palette['foam']}'
gradient_color_3 = '{palette['pine']}'
gradient_color_4 = '{palette['iris']}'
gradient_color_5 = '{palette['gold']}'
gradient_color_6 = '{palette['peach']}'
gradient_color_7 = '{palette['rose']}'
gradient_color_8 = '{palette['love']}'
"""
    theme_path.write_text(content)


def write_libswell(palette):
    swell_conf = Path.home() / ".config/REAPER/libSwell-user.colortheme"
    if not swell_conf.exists(): return
    content = swell_conf.read_text()
    
    bg = palette["base"]
    bg_alt = palette["mantle"]
    bg_dark = morandi(palette["base"], 0, -3)
    text = palette["text"]
    text_dim = palette["subtext0"]
    accent = palette["iris"]
    
    replacements = {
        "#333333": bg, "#2e2e2e": bg_alt, "#282828": bg_alt, "#2a2a2a": bg_alt,
        "#303030": bg, "#2f2f2f": bg_alt, "#292929": bg_alt, "#242424": bg_dark,
        "#202020": bg_dark, "#353535": bg_dark, "#2c2c2c": bg_dark,
        "#d1a660": accent, "#d1d1d1": text, "#c3c3c3": text_dim,
        "#9a9a9a": text_dim, "#7a7a7a": text_dim, "#777777": text_dim,
        "#676767": text_dim, "#585858": text_dim, "#050505": bg_dark,
        "#1a1a1a": bg_alt, "#e6e6e6": text, "#1A1A1A": bg_alt, "#E6E6E6": text
    }
    
    content = re.sub(r"#[0-9a-fA-F]{6}", lambda m: replacements.get(m.group(0), m.group(0).lower()), content)
    # also try lower casing for the map
    content = re.sub(r"#[0-9a-fA-F]{6}", lambda m: replacements.get(m.group(0).lower(), m.group(0)), content)
    swell_conf.write_text(content)

def write_zed(palette):
    zed_theme_dir = Path.home() / ".config/zed/themes"
    zed_theme_dir.mkdir(parents=True, exist_ok=True)
    
    theme = {
        "$schema": "https://zed.dev/schema/themes/v0.1.0.json",
        "name": "Morandi",
        "author": "morandi-gen",
        "themes": [
            {
                "name": "Morandi",
                "appearance": "dark",
                "style": {
                    "border": palette["surface2"],
                    "border.variant": palette["surface1"],
                    "border.focused": palette["iris"],
                    "border.selected": palette["iris"],
                    "border.transparent": "#00000000",
                    "border.disabled": palette["surface1"],
                    "elevated_surface.background": palette["surface0"],
                    "surface.background": palette["base"],
                    "background": palette["base"],
                    "element.background": palette["base"],
                    "element.hover": palette["surface0"],
                    "element.active": palette["surface1"],
                    "element.selected": palette["surface1"],
                    "element.disabled": palette["base"],
                    "drop_target.background": palette["surface1"],
                    "ghost_element.background": "#00000000",
                    "ghost_element.hover": palette["surface0"],
                    "ghost_element.active": palette["surface1"],
                    "ghost_element.selected": palette["surface1"],
                    "ghost_element.disabled": "#00000000",
                    "text": palette["text"],
                    "text.muted": palette["subtext0"],
                    "text.placeholder": palette["subtext1"],
                    "text.disabled": palette["subtext0"],
                    "text.accent": palette["iris"],
                    "icon": palette["text"],
                    "icon.muted": palette["subtext0"],
                    "icon.disabled": palette["subtext0"],
                    "icon.placeholder": palette["subtext1"],
                    "icon.accent": palette["iris"],
                    "status_bar.background": palette["mantle"],
                    "title_bar.background": palette["mantle"],
                    "toolbar.background": palette["mantle"],
                    "tab_bar.background": palette["mantle"],
                    "tab.inactive_background": palette["mantle"],
                    "tab.active_background": palette["base"],
                    "panel.background": palette["mantle"],
                    "panel.focused_border": palette["iris"],
                    "editor.foreground": palette["text"],
                    "editor.background": palette["base"],
                    "editor.gutter.background": palette["base"],
                    "editor.line_number": palette["overlay0"],
                    "editor.active_line_number": palette["text"],
                    "editor.active_line.background": palette["surface0"],
                    "editor.highlighted_line.background": palette["surface0"],
                    "editor.invisible": palette["surface1"],
                    "editor.wrap_guide": palette["surface1"],
                    "editor.active_wrap_guide": palette["surface2"],
                    "search.match_background": palette["surface2"],
                    "terminal.background": palette["base"],
                    "terminal.foreground": palette["text"],
                    "terminal.ansi.black": palette["surface1"],
                    "terminal.ansi.red": palette["love"],
                    "terminal.ansi.green": blend(palette["pine"], palette["surface1"], 0.4),
                    "terminal.ansi.yellow": palette["gold"],
                    "terminal.ansi.blue": blend(palette["iris"], palette["surface1"], 0.4),
                    "terminal.ansi.magenta": palette["rose"],
                    "terminal.ansi.cyan": blend(palette["sky"], palette["surface1"], 0.4),
                    "terminal.ansi.white": palette["text"],
                    "terminal.ansi.bright_black": palette["surface2"],
                    "terminal.ansi.bright_red": palette["love"],
                    "terminal.ansi.bright_green": blend(palette["pine"], palette["surface1"], 0.4),
                    "terminal.ansi.bright_yellow": palette["gold"],
                    "terminal.ansi.bright_blue": blend(palette["iris"], palette["surface1"], 0.4),
                    "terminal.ansi.bright_magenta": palette["rose"],
                    "terminal.ansi.bright_cyan": blend(palette["sky"], palette["surface1"], 0.4),
                    "terminal.ansi.bright_white": palette["text"],
                    "players": [
                        {
                            "cursor": palette["pine"],
                            "background": palette["pine"],
                            "selection": palette["surface2"]
                        }
                    ],
                    "created": palette["pine"] + "50",
                    "modified": palette["iris"] + "50",
                    "deleted": palette["love"] + "50",
                    "conflict": palette["peach"] + "50",
                    "ignored": palette["subtext0"],
                    "hint": palette["subtext0"],
                    "info": palette["foam"],
                    "predictive": palette["subtext0"],
                    "scrollbar_thumb.background": palette["surface2"] + "80",
                    "scrollbar.thumb.background": palette["surface2"] + "80",
                    "scrollbar.thumb.hover_background": palette["surface2"] + "c0",
                    "scrollbar.track.background": "#00000000",
                    "scrollbar.track.border": "#00000000",
                    "syntax": {
                        "keyword": {"color": palette["rose"]},
                        "function": {"color": palette["iris"]},
                        "string": {"color": palette["pine"]},
                        "type": {"color": palette["gold"]},
                        "number": {"color": palette["peach"]},
                        "constant": {"color": palette["peach"]},
                        "property": {"color": palette["text"]},
                        "variable": {"color": palette["text"]},
                        "comment": {"color": palette["subtext0"], "font_style": "italic"},
                        "punctuation": {"color": palette["subtext0"]},
                        "operator": {"color": palette["subtext0"]},
                        "boolean": {"color": palette["peach"]},
                        "label": {"color": palette["pine"]},
                        "predictive": {"color": palette["subtext0"], "font_style": "italic"}
                    }
                }
            }
        ]
    }
    
    (zed_theme_dir / "morandi.json").write_text(json.dumps(theme, indent=2))


def write_vscode(palette):
    vscode_ext_dir = Path.home() / ".vscode/extensions/morandi-theme-0.0.1/themes"
    vscode_user_dir = Path.home() / ".config/Code/User/themes"
    vscode_ext_dir.mkdir(parents=True, exist_ok=True)
    vscode_user_dir.mkdir(parents=True, exist_ok=True)

    theme = {
        "name": "Morandi",
        "type": "dark",
        "colors": {
            "editor.background": palette["base"],
            "editor.foreground": palette["text"],
            "editorLineNumber.foreground": palette["overlay0"],
            "editorLineNumber.activeForeground": palette["text"],
            "editor.lineHighlightBackground": palette["surface0"],
            "editor.selectionBackground": palette["surface2"],
            "editor.inactiveSelectionBackground": palette["surface1"],
            "editorCursor.foreground": palette["pine"],
            "editorWhitespace.foreground": palette["surface1"],
            "editorIndentGuide.background": palette["surface1"],
            "editorIndentGuide.activeBackground": palette["surface2"],
            "editor.findMatchBackground": palette["surface2"],
            "editor.findMatchHighlightBackground": palette["surface2"] + "80",
            "editorBracketMatch.background": palette["surface2"] + "80",
            "editorBracketMatch.border": palette["iris"],
            "editorGutter.background": palette["base"],
            "editorWidget.background": palette["surface0"],
            "editorWidget.border": palette["surface2"],
            "editorSuggestWidget.background": palette["surface0"],
            "editorSuggestWidget.border": palette["surface2"],
            "editorSuggestWidget.selectedBackground": palette["surface1"],
            "editorHoverWidget.background": palette["surface0"],
            "editorHoverWidget.border": palette["surface2"],
            "minimap.background": palette["base"] + "cc",
            "scrollbarSlider.background": palette["surface2"] + "80",
            "scrollbarSlider.hoverBackground": palette["surface2"] + "c0",
            "scrollbarSlider.activeBackground": palette["surface2"],
            "sideBar.background": palette["mantle"],
            "sideBar.foreground": palette["text"],
            "sideBar.border": palette["surface1"],
            "sideBarTitle.foreground": palette["text"],
            "sideBarSectionHeader.background": palette["mantle"],
            "sideBarSectionHeader.foreground": palette["subtext0"],
            "statusBar.background": palette["mantle"],
            "statusBar.foreground": palette["subtext0"],
            "statusBar.border": palette["surface1"],
            "titleBar.activeBackground": palette["mantle"],
            "titleBar.activeForeground": palette["subtext0"],
            "titleBar.inactiveBackground": palette["mantle"],
            "titleBar.border": palette["surface1"],
            "tab.activeBackground": palette["base"],
            "tab.activeForeground": palette["text"],
            "tab.inactiveBackground": palette["mantle"],
            "tab.inactiveForeground": palette["subtext0"],
            "tab.activeBorderTop": palette["iris"],
            "tab.border": palette["mantle"],
            "editorGroupHeader.tabsBackground": palette["mantle"],
            "editorGroupHeader.tabsBorder": palette["surface1"],
            "panel.background": palette["mantle"],
            "panel.border": palette["surface1"],
            "panelTitle.activeBorder": palette["iris"],
            "panelTitle.activeForeground": palette["text"],
            "panelTitle.inactiveForeground": palette["subtext0"],
            "terminal.background": palette["base"],
            "terminal.foreground": palette["text"],
            "terminal.ansiBlack": palette["surface1"],
            "terminal.ansiRed": palette["love"],
            "terminal.ansiGreen": palette["pine"],
            "terminal.ansiYellow": palette["gold"],
            "terminal.ansiBlue": palette["iris"],
            "terminal.ansiMagenta": palette["rose"],
            "terminal.ansiCyan": palette["sky"],
            "terminal.ansiWhite": palette["text"],
            "terminal.ansiBrightBlack": palette["surface2"],
            "terminal.ansiBrightRed": palette["love"],
            "terminal.ansiBrightGreen": palette["pine"],
            "terminal.ansiBrightYellow": palette["gold"],
            "terminal.ansiBrightBlue": palette["iris"],
            "terminal.ansiBrightMagenta": palette["rose"],
            "terminal.ansiBrightCyan": palette["sky"],
            "terminal.ansiBrightWhite": palette["text"],
            "input.background": palette["surface0"],
            "input.border": palette["surface2"],
            "input.foreground": palette["text"],
            "input.placeholderForeground": palette["subtext0"],
            "inputOption.activeBorder": palette["iris"],
            "dropdown.background": palette["surface0"],
            "dropdown.border": palette["surface2"],
            "dropdown.foreground": palette["text"],
            "button.background": palette["iris"],
            "button.foreground": palette["base"],
            "button.hoverBackground": palette["iris"] + "cc",
            "list.activeSelectionBackground": palette["surface1"],
            "list.activeSelectionForeground": palette["text"],
            "list.hoverBackground": palette["surface0"],
            "list.focusBackground": palette["surface1"],
            "list.highlightForeground": palette["iris"],
            "gitDecoration.modifiedResourceForeground": palette["iris"],
            "gitDecoration.deletedResourceForeground": palette["love"],
            "gitDecoration.untrackedResourceForeground": blend(palette["pine"], palette["surface1"], 0.4),
            "gitDecoration.conflictingResourceForeground": palette["peach"],
            "gitDecoration.ignoredResourceForeground": palette["subtext0"],
            "diffEditor.insertedTextBackground": palette["pine"] + "20",
            "diffEditor.removedTextBackground": palette["love"] + "20",
        },
        "tokenColors": [
            {
                "scope": ["comment", "punctuation.definition.comment"],
                "settings": {
                    "foreground": palette["subtext0"],
                    "fontStyle": "italic"
                }
            },
            {
                "scope": [
                    "keyword",
                    "keyword.control",
                    "keyword.operator.new",
                    "keyword.operator.expression",
                    "storage",
                    "storage.type",
                    "storage.modifier"
                ],
                "settings": {
                    "foreground": palette["rose"]
                }
            },
            {
                "scope": [
                    "entity.name.function",
                    "support.function",
                    "meta.function-call"
                ],
                "settings": {
                    "foreground": palette["iris"]
                }
            },
            {
                "scope": [
                    "string",
                    "string.quoted",
                    "string.template"
                ],
                "settings": {
                    "foreground": palette["pine"]
                }
            },
            {
                "scope": [
                    "entity.name.type",
                    "entity.other.inherited-class",
                    "support.type",
                    "support.class"
                ],
                "settings": {
                    "foreground": palette["gold"]
                }
            },
            {
                "scope": [
                    "constant.numeric",
                    "constant.language"
                ],
                "settings": {
                    "foreground": palette["peach"]
                }
            },
            {
                "scope": ["variable.other", "variable.language"],
                "settings": {
                    "foreground": palette["text"]
                }
            },
            {
                "scope": ["variable.parameter", "variable.other.readwrite"],
                "settings": {
                    "foreground": palette["text"]
                }
            },
            {
                "scope": ["entity.name.tag"],
                "settings": {
                    "foreground": palette["rose"]
                }
            },
            {
                "scope": ["entity.other.attribute-name"],
                "settings": {
                    "foreground": palette["gold"]
                }
            },
            {
                "scope": ["punctuation"],
                "settings": {
                    "foreground": palette["subtext0"]
                }
            },
            {
                "scope": ["keyword.operator"],
                "settings": {
                    "foreground": palette["subtext0"]
                }
            },
            {
                "scope": ["support.constant"],
                "settings": {
                    "foreground": palette["peach"]
                }
            },
            {
                "scope": ["entity.name.class", "entity.name.type.class"],
                "settings": {
                    "foreground": palette["gold"]
                }
            },
            {
                "scope": ["entity.name.namespace"],
                "settings": {
                    "foreground": palette["gold"]
                }
            },
            {
                "scope": ["markup.heading", "entity.name.section"],
                "settings": {
                    "foreground": palette["iris"],
                    "fontStyle": "bold"
                }
            },
            {
                "scope": ["markup.italic"],
                "settings": {
                    "fontStyle": "italic"
                }
            },
            {
                "scope": ["markup.bold"],
                "settings": {
                    "fontStyle": "bold"
                }
            },
            {
                "scope": ["markup.deleted"],
                "settings": {
                    "foreground": palette["love"]
                }
            },
            {
                "scope": ["markup.inserted"],
                "settings": {
                    "foreground": palette["pine"]
                }
            },
            {
                "scope": ["markup.changed"],
                "settings": {
                    "foreground": palette["gold"]
                }
            },
        ]
    }

    theme_json = json.dumps(theme, indent=4)
    ext_path = vscode_ext_dir / "morandi.json"
    ext_path.write_text(theme_json)
    user_path = vscode_user_dir / "morandi.json"
    user_path.write_text(theme_json)
    print(f"VSCode Morandi theme written to {ext_path} and {user_path}")


def write_idea(palette):
    """Generate IntelliJ IDEA Morandi UI theme and editor color scheme."""
    import zipfile
    base = palette["base"].lstrip("#")
    text = palette["text"].lstrip("#")
    surface0 = palette["surface0"].lstrip("#")
    surface1 = palette["surface1"].lstrip("#")
    surface2 = palette["surface2"].lstrip("#")
    overlay0 = palette["overlay0"].lstrip("#")
    overlay1 = palette["overlay1"].lstrip("#")
    subtext0 = palette["subtext0"].lstrip("#")
    subtext1 = palette["subtext1"].lstrip("#")
    love = palette["love"].lstrip("#")
    rose = palette["rose"].lstrip("#")
    gold = palette["gold"].lstrip("#")
    peach = palette["peach"].lstrip("#")
    pine = palette["pine"].lstrip("#")
    foam = palette["foam"].lstrip("#")
    iris = palette["iris"].lstrip("#")
    sky = palette["sky"].lstrip("#")

    icls_content = f"""<scheme name="Morandi" version="142" parent_scheme="Darcula">
  <metaInfo>
    <property name="created">2026-10-15</property>
    <property name="description">Morandi Dark Color Scheme</property>
    <property name="ide">idea</property>
  </metaInfo>
  <colors>
    <option name="ADDED_LINES_COLOR" value="{foam}" />
    <option name="ANNOTATIONS_COLOR" value="{overlay1}" />
    <option name="CARET_COLOR" value="{text}" />
    <option name="CARET_ROW_COLOR" value="{surface0}" />
    <option name="CONSOLE_BACKGROUND_KEY" value="{base}" />
    <option name="DELETED_LINES_COLOR" value="{love}" />
    <option name="DIFF_SEPARATORS_BACKGROUND" value="{surface0}" />
    <option name="DOCUMENTATION_COLOR" value="{surface0}" />
    <option name="DOC_COMMENT_GUIDE" value="{surface1}" />
    <option name="DOC_COMMENT_LINK" value="{sky}" />
    <option name="EDITOR_GUTTER_BACKGROUND" value="{base}" />
    <option name="ERROR_HINT" value="{surface1}" />
    <option name="FILESTATUS_ADDED" value="{foam}" />
    <option name="FILESTATUS_COPIED" value="{foam}" />
    <option name="FILESTATUS_DELETED" value="{love}" />
    <option name="FILESTATUS_IDEA_FILESTATUS_DELETED_FROM_FILE_SYSTEM" value="{overlay0}" />
    <option name="FILESTATUS_IDEA_FILESTATUS_IGNORED" value="{overlay0}" />
    <option name="FILESTATUS_IDEA_FILESTATUS_MERGED_WITH_BOTH_CONFLICTS" value="{love}" />
    <option name="FILESTATUS_IDEA_FILESTATUS_MERGED_WITH_CONFLICTS" value="{love}" />
    <option name="FILESTATUS_IDEA_FILESTATUS_MERGED_WITH_PROPERTY_CONFLICTS" value="{love}" />
    <option name="FILESTATUS_MERGED" value="{iris}" />
    <option name="FILESTATUS_MODIFIED" value="{sky}" />
    <option name="FILESTATUS_NOT_CHANGED_IMMEDIATE" value="{sky}" />
    <option name="FILESTATUS_NOT_CHANGED_RECURSIVE" value="{sky}" />
    <option name="FILESTATUS_RENAMED" value="{sky}" />
    <option name="FILESTATUS_UNKNOWN" value="{peach}" />
    <option name="FILESTATUS_addedOutside" value="{foam}" />
    <option name="FILESTATUS_changelistConflict" value="{love}" />
    <option name="FILESTATUS_modifiedOutside" value="{sky}" />
    <option name="FOLDED_TEXT_BORDER_COLOR" value="{surface1}" />
    <option name="GUTTER_BACKGROUND" value="{base}" />
    <option name="HINT_BORDER" value="{surface1}" />
    <option name="INDENT_GUIDE" value="{surface0}" />
    <option name="INFORMATION_HINT" value="{surface0}" />
    <option name="LINE_NUMBERS_COLOR" value="{overlay0}" />
    <option name="LINE_NUMBER_ON_CARET_ROW_COLOR" value="{subtext0}" />
    <option name="LOOKUP_COLOR" value="{surface0}" />
    <option name="MATCHED_BRACES_INDENT_GUIDE_COLOR" value="{surface2}" />
    <option name="METHOD_SEPARATORS_COLOR" value="{surface1}" />
    <option name="MODIFIED_LINES_COLOR" value="{sky}" />
    <option name="NOTIFICATION_BACKGROUND" value="{surface0}" />
    <option name="QUESTION_HINT" value="{surface0}" />
    <option name="RECENT_LOCATIONS_SELECTION" value="{surface1}" />
    <option name="RIGHT_MARGIN_COLOR" value="{surface1}" />
    <option name="SELECTED_INDENT_GUIDE" value="{surface2}" />
    <option name="SELECTION_BACKGROUND" value="{surface2}" />
    <option name="SELECTION_FOREGROUND" value="{text}" />
    <option name="TEARLINE_COLOR" value="{surface1}" />
    <option name="VISUAL_INDENT_GUIDE" value="{surface0}" />
    <option name="WHITESPACES" value="{surface1}" />
  </colors>
  <attributes>
    <option name="TEXT">
      <value>
        <option name="FOREGROUND" value="{text}" />
        <option name="BACKGROUND" value="{base}" />
      </value>
    </option>
    <option name="BAD_CHARACTER">
      <value>
        <option name="FOREGROUND" value="{love}" />
        <option name="EFFECT_COLOR" value="{love}" />
        <option name="EFFECT_TYPE" value="2" />
      </value>
    </option>
    <option name="DEFAULT_KEYWORD">
      <value>
        <option name="FOREGROUND" value="{rose}" />
        <option name="FONT_TYPE" value="1" />
      </value>
    </option>
    <option name="DEFAULT_STRING">
      <value>
        <option name="FOREGROUND" value="{gold}" />
      </value>
    </option>
    <option name="DEFAULT_NUMBER">
      <value>
        <option name="FOREGROUND" value="{peach}" />
      </value>
    </option>
    <option name="DEFAULT_FUNCTION_CALL">
      <value>
        <option name="FOREGROUND" value="{foam}" />
      </value>
    </option>
    <option name="DEFAULT_FUNCTION_DECLARATION">
      <value>
        <option name="FOREGROUND" value="{foam}" />
        <option name="FONT_TYPE" value="1" />
      </value>
    </option>
    <option name="DEFAULT_CLASS_NAME">
      <value>
        <option name="FOREGROUND" value="{sky}" />
      </value>
    </option>
    <option name="DEFAULT_INTERFACE_NAME">
      <value>
        <option name="FOREGROUND" value="{sky}" />
      </value>
    </option>
    <option name="DEFAULT_LINE_COMMENT">
      <value>
        <option name="FOREGROUND" value="{overlay1}" />
        <option name="FONT_TYPE" value="2" />
      </value>
    </option>
    <option name="DEFAULT_BLOCK_COMMENT">
      <value>
        <option name="FOREGROUND" value="{overlay1}" />
        <option name="FONT_TYPE" value="2" />
      </value>
    </option>
    <option name="DEFAULT_DOC_COMMENT">
      <value>
        <option name="FOREGROUND" value="{pine}" />
        <option name="FONT_TYPE" value="2" />
      </value>
    </option>
    <option name="DEFAULT_DOC_COMMENT_TAG">
      <value>
        <option name="FOREGROUND" value="{iris}" />
        <option name="EFFECT_TYPE" value="1" />
      </value>
    </option>
    <option name="DEFAULT_CONSTANT">
      <value>
        <option name="FOREGROUND" value="{rose}" />
        <option name="FONT_TYPE" value="2" />
      </value>
    </option>
    <option name="DEFAULT_IDENTIFIER">
      <value>
        <option name="FOREGROUND" value="{text}" />
      </value>
    </option>
    <option name="DEFAULT_LOCAL_VARIABLE">
      <value>
        <option name="FOREGROUND" value="{text}" />
      </value>
    </option>
    <option name="DEFAULT_GLOBAL_VARIABLE">
      <value>
        <option name="FOREGROUND" value="{text}" />
      </value>
    </option>
    <option name="DEFAULT_PARAMETER">
      <value>
        <option name="FOREGROUND" value="{subtext0}" />
      </value>
    </option>
    <option name="DEFAULT_INSTANCE_FIELD">
      <value>
        <option name="FOREGROUND" value="{text}" />
      </value>
    </option>
    <option name="DEFAULT_STATIC_FIELD">
      <value>
        <option name="FOREGROUND" value="{rose}" />
        <option name="FONT_TYPE" value="2" />
      </value>
    </option>
    <option name="DEFAULT_STATIC_METHOD">
      <value>
        <option name="FOREGROUND" value="{foam}" />
        <option name="FONT_TYPE" value="2" />
      </value>
    </option>
    <option name="DEFAULT_BRACES">
      <value>
        <option name="FOREGROUND" value="{subtext1}" />
      </value>
    </option>
    <option name="DEFAULT_BRACKETS">
      <value>
        <option name="FOREGROUND" value="{subtext1}" />
      </value>
    </option>
    <option name="DEFAULT_PARENTHS">
      <value>
        <option name="FOREGROUND" value="{subtext1}" />
      </value>
    </option>
    <option name="DEFAULT_COMMA">
      <value>
        <option name="FOREGROUND" value="{subtext1}" />
      </value>
    </option>
    <option name="DEFAULT_DOT">
      <value>
        <option name="FOREGROUND" value="{subtext1}" />
      </value>
    </option>
    <option name="DEFAULT_SEMICOLON">
      <value>
        <option name="FOREGROUND" value="{subtext1}" />
      </value>
    </option>
    <option name="DEFAULT_OPERATION_SIGN">
      <value>
        <option name="FOREGROUND" value="{subtext0}" />
      </value>
    </option>
    <option name="MATCHED_BRACE_ATTRIBUTES">
      <value>
        <option name="BACKGROUND" value="{surface2}" />
        <option name="EFFECT_COLOR" value="{iris}" />
      </value>
    </option>
    <option name="SEARCH_RESULT_ATTRIBUTES">
      <value>
        <option name="BACKGROUND" value="{surface2}" />
        <option name="ERROR_STRIPE_COLOR" value="{surface2}" />
      </value>
    </option>
    <option name="IDENTIFIER_UNDER_CARET_ATTRIBUTES">
      <value>
        <option name="BACKGROUND" value="{surface1}" />
        <option name="ERROR_STRIPE_COLOR" value="{surface1}" />
      </value>
    </option>
    <option name="WRITE_IDENTIFIER_UNDER_CARET_ATTRIBUTES">
      <value>
        <option name="BACKGROUND" value="{surface1}" />
        <option name="ERROR_STRIPE_COLOR" value="{surface1}" />
      </value>
    </option>
    <option name="ERRORS_ATTRIBUTES">
      <value>
        <option name="EFFECT_COLOR" value="{love}" />
        <option name="ERROR_STRIPE_COLOR" value="{love}" />
        <option name="EFFECT_TYPE" value="2" />
      </value>
    </option>
    <option name="WARNINGS_ATTRIBUTES">
      <value>
        <option name="EFFECT_COLOR" value="{gold}" />
        <option name="ERROR_STRIPE_COLOR" value="{gold}" />
        <option name="EFFECT_TYPE" value="2" />
      </value>
    </option>
  </attributes>
</scheme>"""

    theme_json = {
        "name": "Morandi Dark",
        "dark": True,
        "author": "LanRhyme",
        "parentTheme": "ExperimentalDark",
        "editorScheme": "Morandi",
        "colors": {
            "Gray1": palette["mantle"],
            "Gray2": palette["base"],
            "Gray3": palette["surface0"],
            "Gray4": palette["surface1"],
            "Gray5": palette["surface2"],
            "Gray6": palette["overlay0"],
            "Gray7": palette["overlay1"],
            "Gray8": palette["overlay2"],
            "Gray9": palette["subtext0"],
            "Gray10": palette["subtext1"],
            "Gray11": palette["text"],
            "Gray12": palette["text"],
            "Gray13": palette["text"],
            "Gray14": "#FFFFFF",
            "Blue1": palette["mantle"],
            "Blue2": palette["surface1"],
            "Blue3": palette["surface2"],
            "Blue4": palette["iris"],
            "Blue5": palette["iris"],
            "Blue6": palette["iris"],
            "Blue7": palette["sky"],
            "Blue8": palette["sky"],
            "Blue9": palette["sky"],
            "Blue10": palette["sky"],
            "Blue11": palette["sky"],
            "Blue12": palette["text"],
            "Blue13": palette["text"]
        },
        "ui": {
            "*": {
                "foreground": palette["text"],
                "background": palette["base"],
                "borderColor": palette["surface0"],
                "disabledBackground": palette["base"],
                "disabledForeground": palette["overlay0"],
                "disabledText": palette["overlay0"],
                "inactiveForeground": palette["overlay1"],
                "selectionBackground": palette["surface2"],
                "selectionForeground": palette["text"],
                "selectionInactiveBackground": palette["surface1"],
                "hoverBackground": palette["surface0"],
                "focusColor": palette["iris"],
                "separatorColor": palette["surface1"],
                "separatorForeground": palette["overlay1"]
            },
            "Editor": {
                "background": palette["base"],
                "foreground": palette["text"]
            },
            "ToolWindow": {
                "Header": {
                    "background": palette["mantle"],
                    "borderColor": palette["surface0"]
                },
                "HeaderCloseButton": {
                    "background": palette["mantle"]
                }
            },
            "Tree": {
                "background": palette["base"],
                "foreground": palette["text"],
                "selectionBackground": palette["surface1"],
                "selectionForeground": palette["text"]
            },
            "List": {
                "background": palette["base"],
                "foreground": palette["text"],
                "selectionBackground": palette["surface1"],
                "selectionForeground": palette["text"]
            },
            "Popup": {
                "Header": {
                    "background": palette["surface0"]
                },
                "borderColor": palette["surface1"]
            },
            "StatusBar": {
                "background": palette["mantle"],
                "borderColor": palette["surface0"]
            },
            "NavBar": {
                "background": palette["base"],
                "borderColor": palette["surface0"]
            }
        }
    }

    plugin_xml = """<idea-plugin>
  <id>io.github.lanrhyme.morandi</id>
  <name>Morandi Theme</name>
  <version>1.0.0</version>
  <vendor>LanRhyme</vendor>
  <description>Morandi UI and Editor Color Scheme</description>
  <idea-version since-build="240" />
  <depends>com.intellij.modules.platform</depends>
  <extensions defaultExtensionNs="com.intellij">
    <themeProvider id="morandi.dark" path="/themes/morandi.theme.json"/>
    <bundledColorScheme id="Morandi" path="/themes/morandi.xml"/>
  </extensions>
</idea-plugin>"""

    config_roots = list(Path.home().glob(".config/JetBrains/*"))
    for c_dir in config_roots:
        if not c_dir.is_dir():
            continue
        colors_dir = c_dir / "colors"
        colors_dir.mkdir(parents=True, exist_ok=True)
        (colors_dir / "Morandi.icls").write_text(icls_content)

        options_dir = c_dir / "options"
        options_dir.mkdir(parents=True, exist_ok=True)
        (options_dir / "colors.scheme.xml").write_text("""<application>
  <component name="EditorColorsManagerImpl">
    <global_color_scheme name="Morandi" />
  </component>
</application>
""")
        (options_dir / "laf.xml").write_text("""<application>
  <component name="LafManager">
    <laf class-name="com.intellij.ide.ui.laf.darcula.DarculaLaf" themeId="morandi.dark" />
  </component>
</application>
""")

    plugin_roots = list(Path.home().glob(".local/share/JetBrains/*"))
    for p_dir in plugin_roots:
        if not p_dir.is_dir():
            continue
        lib_dir = p_dir / "morandi-theme" / "lib"
        lib_dir.mkdir(parents=True, exist_ok=True)
        jar_path = lib_dir / "morandi-theme.jar"
        with zipfile.ZipFile(jar_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("META-INF/plugin.xml", plugin_xml)
            z.writestr("themes/morandi.theme.json", json.dumps(theme_json, indent=2))
            z.writestr("themes/morandi.xml", icls_content)
    print("IntelliJ IDEA Morandi theme and color scheme generated")


def write_krita(palette):
    """Generate Krita Morandi color scheme (.colors) and theme JSON."""
    krita_colors_dir = Path.home() / ".local/share/krita/color-schemes"
    krita_colors_dir.mkdir(parents=True, exist_ok=True)
    scheme_file = krita_colors_dir / "Morandi-System.colors"

    def rgb_str(hex_c):
        h = hex_c.lstrip("#")
        return f"{int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)}"

    bg = palette["base"]
    bg_alt = palette["surface0"]
    fg = palette["text"]
    fg_inact = palette["subtext0"]
    highlight = palette["iris"]
    negative = palette["love"]
    neutral = palette["gold"]
    positive = palette["pine"]

    bg_rgb = rgb_str(bg)
    bg_alt_rgb = rgb_str(bg_alt)
    fg_rgb = rgb_str(fg)
    fg_inact_rgb = rgb_str(fg_inact)
    hl_rgb = rgb_str(highlight)
    neg_rgb = rgb_str(negative)
    neu_rgb = rgb_str(neutral)
    pos_rgb = rgb_str(positive)

    content = f"""[ColorEffects:Disabled]
Color={bg_rgb}
ColorAmount=0
ColorEffect=0
ContrastAmount=0.65
ContrastEffect=1
IntensityAmount=0.1
IntensityEffect=2

[ColorEffects:Inactive]
ChangeSelectionColor=false
Color={fg_inact_rgb}
ColorAmount=0.025
ColorEffect=2
ContrastAmount=0.1
ContrastEffect=2
Enable=false
IntensityAmount=0
IntensityEffect=0

[Colors:Button]
BackgroundAlternate={bg_alt_rgb}
BackgroundNormal={bg_rgb}
DecorationFocus={hl_rgb}
DecorationHover={hl_rgb}
ForegroundActive={hl_rgb}
ForegroundInactive={fg_inact_rgb}
ForegroundLink={hl_rgb}
ForegroundNegative={neg_rgb}
ForegroundNeutral={neu_rgb}
ForegroundNormal={fg_rgb}
ForegroundPositive={pos_rgb}
ForegroundVisited={hl_rgb}

[Colors:Complementary]
BackgroundAlternate={bg_alt_rgb}
BackgroundNormal={bg_rgb}
DecorationFocus={hl_rgb}
DecorationHover={hl_rgb}
ForegroundActive={hl_rgb}
ForegroundInactive={fg_inact_rgb}
ForegroundLink={hl_rgb}
ForegroundNegative={neg_rgb}
ForegroundNeutral={neu_rgb}
ForegroundNormal={fg_rgb}
ForegroundPositive={pos_rgb}
ForegroundVisited={hl_rgb}

[Colors:Header]
BackgroundAlternate={bg_alt_rgb}
BackgroundNormal={bg_rgb}
DecorationFocus={hl_rgb}
DecorationHover={hl_rgb}
ForegroundActive={hl_rgb}
ForegroundInactive={fg_inact_rgb}
ForegroundLink={hl_rgb}
ForegroundNegative={neg_rgb}
ForegroundNeutral={neu_rgb}
ForegroundNormal={fg_rgb}
ForegroundPositive={pos_rgb}
ForegroundVisited={hl_rgb}

[Colors:Selection]
BackgroundAlternate={hl_rgb}
BackgroundNormal={hl_rgb}
DecorationFocus={hl_rgb}
DecorationHover={hl_rgb}
ForegroundActive={bg_rgb}
ForegroundInactive={bg_rgb}
ForegroundLink={bg_rgb}
ForegroundNegative={neg_rgb}
ForegroundNeutral={neu_rgb}
ForegroundNormal={bg_rgb}
ForegroundPositive={pos_rgb}
ForegroundVisited={bg_rgb}

[Colors:Tooltip]
BackgroundAlternate={bg_alt_rgb}
BackgroundNormal={bg_rgb}
DecorationFocus={hl_rgb}
DecorationHover={hl_rgb}
ForegroundActive={hl_rgb}
ForegroundInactive={fg_inact_rgb}
ForegroundLink={hl_rgb}
ForegroundNegative={neg_rgb}
ForegroundNeutral={neu_rgb}
ForegroundNormal={fg_rgb}
ForegroundPositive={pos_rgb}
ForegroundVisited={hl_rgb}

[Colors:View]
BackgroundAlternate={bg_alt_rgb}
BackgroundNormal={bg_rgb}
DecorationFocus={hl_rgb}
DecorationHover={hl_rgb}
ForegroundActive={hl_rgb}
ForegroundInactive={fg_inact_rgb}
ForegroundLink={hl_rgb}
ForegroundNegative={neg_rgb}
ForegroundNeutral={neu_rgb}
ForegroundNormal={fg_rgb}
ForegroundPositive={pos_rgb}
ForegroundVisited={hl_rgb}

[Colors:Window]
BackgroundAlternate={bg_alt_rgb}
BackgroundNormal={bg_rgb}
DecorationFocus={hl_rgb}
DecorationHover={hl_rgb}
ForegroundActive={hl_rgb}
ForegroundInactive={fg_inact_rgb}
ForegroundLink={hl_rgb}
ForegroundNegative={neg_rgb}
ForegroundNeutral={neu_rgb}
ForegroundNormal={fg_rgb}
ForegroundPositive={pos_rgb}
ForegroundVisited={hl_rgb}

[General]
ColorScheme=Morandi-System
Name=Morandi System
shadeSortColumn=true

[KDE]
contrast=4

[WM]
activeBackground={bg_rgb}
activeBlend={fg_rgb}
activeForeground={fg_rgb}
inactiveBackground={bg_alt_rgb}
inactiveBlend={fg_inact_rgb}
inactiveForeground={fg_inact_rgb}
"""
    scheme_file.write_text(content)

    json_path = Path.home() / ".config/krita/morandi_theme.json"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    theme_data = {
        "highlight": highlight,
        "background": bg,
        "alternate": bg_alt,
        "text": fg,
        "inactive_text": fg_inact,
        "iris": palette.get("iris", "#8c829e"),
        "gold": palette.get("gold", "#bfa980"),
        "rose": palette.get("rose", "#c48c90"),
        "pine": palette.get("pine", "#7b9c90"),
        "foam": palette.get("foam", "#809c95"),
        "peach": palette.get("peach", "#c79685"),
        "sky": palette.get("sky", "#7f9bb0")
    }
    json_path.write_text(json.dumps(theme_data, indent=2))


def write_tvp_timeline(palette):
    """Generate TVP Timeline Morandi theme JSON config."""
    json_path = Path.home() / ".config/krita/tvp_timeline_morandi.json"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    theme_data = {
        "bg_dark": palette.get("base", "#1a1a18"),
        "bg_alt": palette.get("mantle", "#222220"),
        "surface0": palette.get("surface0", "#2c2c29"),
        "surface1": palette.get("surface1", "#363632"),
        "border": palette.get("overlay0", "#444440"),
        "text": palette.get("text", "#dededd"),
        "subtext": palette.get("subtext0", "#a5a5a0"),
        "iris": palette.get("iris", "#afac9c"),
        "gold": palette.get("gold", "#bdb79a"),
        "rose": palette.get("rose", "#c25f63"),
        "pine": palette.get("pine", "#a8aba0"),
        "foam": palette.get("foam", "#acac9f"),
        "peach": palette.get("peach", "#c2725f"),
        "sky": palette.get("sky", "#a9aba0")
    }
    json_path.write_text(json.dumps(theme_data, indent=2))




def write_krita_tvp(palette):
    import json
    from pathlib import Path
    out_path = Path.home() / ".local/share/krita/pykrita/tvp_timeline/morandi_colors.json"
    if out_path.parent.exists():
        out_path.write_text(json.dumps(palette, indent=2))

def write_bilibili_danmaku(palette):
    config_dir = Path.home() / ".config" / "bilibili-pixel-danmaku"
    config_dir.mkdir(parents=True, exist_ok=True)
    colors_file = config_dir / "morandi_colors.json"
    
    # We output all keys needed by theme.py
    theme_colors = {
        "bg_dark": palette.get("base", "#1a1b26"),
        "bg_panel": palette.get("surface0", "#24283b"),
        "bg_card": palette.get("surface1", "#2f3549"),
        "bg_active": palette.get("surface2", "#3b4261"),
        "border": palette.get("overlay0", "#414868"),
        "border_dark": palette.get("crust", "#16161e"),
        "text": palette.get("text", "#c0caf5"),
        "text_dim": palette.get("subtext0", "#a9b1d6"),
        "subtext": palette.get("subtext1", "#a9b1d6"),
        "primary": palette.get("iris", "#7aa2f7"),
        "primary_hover": palette.get("rose", "#89ddff"),
        "accent_gold": palette.get("gold", "#e0af68"),
        "accent_rose": palette.get("love", "#f7768e"),
        "accent_green": palette.get("pine", "#9ece6a"),
        "accent_cyan": palette.get("foam", "#7dcfff"),
        "accent_purple": palette.get("term_magenta", "#bb9af7"),
        "shadow": palette.get("mantle", "#101018"),
        "surface": palette.get("base", "#1a1b26"),
        "surface_variant": palette.get("surface0", "#24283b"),
        "surfaceContainerHigh": palette.get("surface1", "#2f3549"),
        "onSurface": palette.get("text", "#c0caf5")
    }
    
    with open(colors_file, "w", encoding="utf-8") as f:
        json.dump(theme_colors, f, indent=2)

def write_hyprland(palette):
    hypr_dir = Path.home() / ".config/hypr"
    hypr_dir.mkdir(parents=True, exist_ok=True)
    colors_file = hypr_dir / "colors.conf"
    
    iris_hex = palette.get("iris", "#89a484").lstrip("#")
    pine_hex = palette.get("pine", "#728a7c").lstrip("#")
    surface0_hex = palette.get("surface0", "#24283b").lstrip("#")
    mantle_hex = palette.get("mantle", "#101018").lstrip("#")
    love_hex = palette.get("love", "#eb6f92").lstrip("#")

    content = f"""# Auto-generated by morandi-gen.py — do not edit manually
$activeBorderFrom = rgb({iris_hex})
$activeBorderTo = rgb({pine_hex})
$inactiveBorder = rgba({surface0_hex}cc)
$urgentBorder = rgb({love_hex})
$shadowColor = rgba({mantle_hex}70)
"""
    with open(colors_file, "w", encoding="utf-8") as f:
        f.write(content)

def write_noctalia(palette, path):
    """Apply an explicit layout preset to a TOML file, keeping plugins and wallpaper state."""
    import tomlkit
    doc = tomlkit.parse(path.read_text())
    def update(section, **values):
        table = doc
        for key in section.split("."):
            if key not in table:
                table.add(key, tomlkit.table())
            table = table[key]
        for key, value in values.items():
            table[key] = value

    # Keep the native muted wallpaper roles. Slightly denser glass on light backgrounds.
    dark = hex_to_hsl(palette["base"])[2] < 50
    update("bar.default", position="left", margin_edge=0, margin_ends=0,
           thickness=42, padding=12, widget_spacing=12, scale=1.1,
           font_weight=600, concave_edge_corners=True, radius=0,
           radius_top_right=20, radius_bottom_right=20,
           background_opacity=0.94 if dark else 0.97,
           start=["launcher", "clock", "cat_2", "media", "audio_visualizer",
                  "recorder", "clipboard", "sysmon"])
    update("widget.workspaces", active_pill_size=2.5)
    update("widget.audio_visualizer", bands=32)
    update("widget.media", art_size=22)
    update("dock", icon_size=34, item_spacing=7, margin_edge=7, radius=20,
           magnification_scale=1.28, background_opacity=0.9 if dark else 0.95)
    update("shell", font_family="HarmonyOS Sans", corner_radius_scale=1.5)
    update("shell.launcher", app_grid=True, width=720, search_position="top",
           categories=True, category_icons_only=True)
    update("shell.panel", launcher_placement="attached", control_center_placement="attached",
           borders=False, shadow=True, transparency_mode="glass")
    update("shell.shadow", alpha=0.56)
    update("control_center", width=656, sidebar="compact", show_avatar_border=False,
           show_shortcut_labels=True)
    update("control_center.media", show_visualizer=True)
    update("notification", width=340, offset_x=16, offset_y=16, border=False,
           background_opacity=0.95, group_by_app=True, max_visible=3)
    update("osd", border=False, background_opacity=0.94, offset_y=16, hide_delay_ms=1150)
    result = tomlkit.dumps(doc)
    tomlkit.parse(result)
    path.write_text(result)


def apply_dms_classic():
    """Explicit preset only. Wallpaper changes must preserve live UI edits."""
    path = Path.home() / ".config/dms/settings.json"
    settings = json.loads(path.read_text())
    bar = next(b for b in settings["barConfigs"] if b.get("id") == "default")
    def widget_id(item):
        return item if isinstance(item, str) else item["id"]
    bar["leftWidgets"] = [item for item in bar["leftWidgets"]
                          if widget_id(item) not in ("cpuUsage", "memUsage")]
    bar.update(position=2, spacing=0, innerPadding=6, barInsetPadding=4,
               widgetPadding=3, iconScale=1.0, fontScale=1.0,
               squareCorners=False, borderEnabled=False, gothCornersEnabled=True,
               gothCornerRadiusOverride=True, gothCornerRadiusValue=16,
               followInterfaceStyle=False, transparency=0.92, hoverPopoutDelay=120)
    settings.update(interfaceStyle="classic", density="comfortable",
                    radiusMode="fixed", fixedRadius=16, frameEnabled=False,
                    animationDuration=250, syncComponentAnimationSpeeds=False,
                    popoutAnimationDuration=280, modalAnimationDuration=350)
    tmp = path.with_suffix(".classic.tmp")
    tmp.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n")
    tmp.chmod(path.stat().st_mode & 0o777)
    tmp.replace(path)


def write_dms(palette):
    """Dux Shell watches this custom theme and reloads it on changes."""
    folder = Path.home() / ".config/dms"
    if not folder.is_dir():
        return
    primary = blend(palette["iris"], palette["text"], 0.48)
    theme = {
        "name": "Morandi", "primary": primary, "primaryText": palette["mantle"],
        "primaryContainer": blend(palette["base"], palette["iris"], 0.45),
        "secondary": blend(palette["foam"], palette["text"], 0.45),
        "tertiary": blend(palette["rose"], palette["text"], 0.45),
        "surface": palette["base"], "surfaceText": palette["text"],
        "surfaceVariant": palette["surface0"], "surfaceVariantText": palette["subtext0"],
        "surfaceTint": primary, "background": palette["base"], "backgroundText": palette["text"],
        "outline": palette["overlay1"], "surfaceContainerLowest": palette["mantle"],
        "surfaceContainerLow": blend(palette["base"], palette["surface0"], 0.18),
        "surfaceContainer": blend(palette["base"], palette["surface0"], 0.35),
        "surfaceContainerHigh": blend(palette["base"], palette["surface0"], 0.64),
        "surfaceContainerHighest": palette["surface0"],
    }
    output = folder / "morandi.json"
    text = json.dumps(theme, indent=2) + "\n"
    if not output.exists() or output.read_text() != text:
        temp = output.with_suffix(".json.tmp")
        temp.write_text(text)
        temp.replace(output)


def watch_dms():
    from gi.repository import Gio, GLib
    state = Path.home() / ".local/state/dms/session.json"
    stamp = state.with_name("morandi-wallpaper")
    def refresh():
        try:
            data = json.loads(state.read_text())
            wallpaper = data.get("wallpaperPath", "")
            if not wallpaper or not Path(wallpaper).is_file():
                return False
            if stamp.exists() and stamp.read_text().strip() == wallpaper:
                return False
            tmp = NOCTALIA_COLORS.with_suffix(".dms.tmp.json")
            subprocess.run(["noctalia", "theme", wallpaper, "--scheme", "muted", "-o", str(tmp)], check=True)
            generate_palette(json.loads(tmp.read_text()))
            tmp.replace(NOCTALIA_COLORS)
            subprocess.run([sys.executable, __file__, "--wallpaper", wallpaper], check=True)
            stamp.write_text(wallpaper)
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
            print(f"DMS wallpaper sync failed: {error}", file=sys.stderr, flush=True)
        return False
    pending = None
    def update():
        nonlocal pending
        pending = None
        return refresh()
    def changed(monitor, file, other, event):
        nonlocal pending
        if any(item and item.get_basename() == state.name for item in (file, other)):
            if pending is not None:
                GLib.source_remove(pending)
            pending = GLib.timeout_add(800, update)
    monitor = Gio.File.new_for_path(str(state.parent)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
    monitor.connect("changed", changed)
    refresh()
    # DMS waits for niri's ConfigLoaded event before swapping frame surfaces.
    # Keep our own layout, and acknowledge only a stalled frame change.
    settings = Path.home() / ".config/dms/settings.json"
    def check_frame(remaining):
        try:
            expected = json.loads(settings.read_text()).get("frameEnabled", False)
            layers = json.loads(subprocess.check_output(["niri", "msg", "-j", "layers"], timeout=2))
            names = {row["namespace"] for row in layers}
            if not ({"dms:frame", "dms:bar"} & names) or ("dms:frame" in names) == expected:
                return False
            subprocess.run(["niri", "validate"], check=True, timeout=4)
            subprocess.run(["niri", "msg", "action", "load-config-file"], check=True, timeout=4)
            if remaining:
                GLib.timeout_add(1000, check_frame, remaining - 1)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            print(f"DMS frame sync failed: {error}", file=sys.stderr, flush=True)
        return False
    def frame_mode():
        try:
            return json.loads(settings.read_text()).get("frameEnabled", False)
        except (OSError, ValueError):
            return None
    last_mode = frame_mode()
    def settings_changed(monitor, file, other, event):
        nonlocal last_mode
        if not any(item and item.get_basename() == settings.name for item in (file, other)):
            return
        mode = frame_mode()
        if mode is not None and mode != last_mode:
            last_mode = mode
            GLib.timeout_add(900, check_frame, 1)
    bar_monitor = Gio.File.new_for_path(str(settings.parent)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
    bar_monitor.connect("changed", settings_changed)
    GLib.timeout_add(2000, check_frame, 1)
    GLib.MainLoop().run()


def write_caelestia_tools(palette, dest=None):
    roles = ["surface", "onSurface", "onSurfaceVariant", "primary", "onPrimary",
             "surfaceContainerHigh", "secondaryContainer", "onSecondaryContainer",
             "surfaceContainerLow", "outlineVariant", "tertiary", "primaryContainer"]
    keys = ["base", "ink", "soft", "accent", "onAccent", "box", "selected", "onSelected", "tile", "line", "mint", "folder"]
    path = dest or Path.home() / ".config/caelestia/tools-theme.json"
    path.write_text(json.dumps({k: [role, palette[role]] for k, role in zip(keys, roles)}, indent=2) + "\n")


def write_caelestia_island(palette, root):
    """Resolve live island roles for both the current palette and future previews."""
    path = root / "modules/island/ActivityIsland.qml"
    source = path.read_text()
    result = source
    for key, role, fallback in (("ink", "onSurface", "onBackground"),
                                ("surface", "surface", "surface"),
                                ("accent", "primary", "onSurface")):
        chosen = role if palette.get(role) else fallback
        palette_name = "tPalette" if key == "surface" else "palette"
        prefix = "    readonly property color " + key + ": Colours." + palette_name + ".m3"
        result, n = re.subn(r"(?m)^" + re.escape(prefix) + r"\w+$", prefix + chosen, result)
        if n != 1:
            raise ValueError("Unexpected Caelestia island palette")
    if result != source:
        path.write_text(result)


def write_caelestia_clock(palette, root):
    """Use a live theme binding so previews and wallpaper changes update both rows."""
    path = root / "modules/bar/components/Clock.qml"
    source = path.read_text()
    role = "onSurface" if palette.get("onSurface") else "onBackground"
    pattern = r"(?m)^    readonly property color colour: Colours\.palette\.m3\w+$"
    result, count = re.subn(pattern, "    readonly property color colour: Colours.palette.m3" + role, source)
    if count != 1:
        raise ValueError("Unexpected Caelestia clock layout")
    if result != source:
        path.write_text(result)


def write_caelestia_backdrop(palette, root):
    """Tint only the cached overview backdrop with the live wallpaper palette."""
    target = root / "modules/background/Background.qml"
    if not target.exists():
        return
    source = target.read_text()
    anchor = "                    transparentBorder: false\n                }"
    if source.count(anchor) != 1 or "id: overviewBackdrop" not in source:
        raise ValueError("Unexpected overview layout, leaving Background.qml unchanged")
    role = "primary" if palette.get("primary") else "onSurface"
    overlay = """
                Rectangle {
                    id: overviewThemeTint
                    anchors.fill: parent
                    readonly property real brightness: Colours.getLuminance(Colours.palette.m3surface)
                    color: Qt.tint(Colours.palette.m3surface, Qt.alpha(Colours.palette.m3ROLE, 0.16 + 0.06 * brightness))
                    opacity: 0.34 - 0.10 * brightness
                }""".replace("m3ROLE", "m3" + role)
    start = source.index(anchor) + len(anchor)
    end = start
    if "id: overviewThemeTint" in source:
        if not source[start:].startswith("\n                Rectangle {\n                    id: overviewThemeTint"):
            raise ValueError("Unexpected tint block")
        close = "\n                }"
        end = source.index(close, start) + len(close)
    result = source[:start] + overlay + source[end:]
    if result != source:
        target.write_text(result)


def write_caelestia_icon_dot(palette, root):
    """Generate the shared launcher fallback with a live Material colour binding."""
    target = root / "components/AppIconOrDot.qml"
    role = "primary" if palette.get("primary") else "onSurface"
    component = """import QtQuick
import Quickshell
import Quickshell.Widgets
import qs.services

IconImage {
    id: icon
    required property string iconName
    readonly property bool missing: status === Image.Null || status === Image.Error
    source: {
        const name = iconName.trim()
        if (!name || name === "image-missing" || name === "image-missing-symbolic" || name === "undefined")
            return ""
        if (name.startsWith("/") || name.startsWith("file:"))
            return Qt.resolvedUrl(name)
        return Quickshell.iconPath(name, true)
    }

    Rectangle {
        visible: icon.missing
        anchors.centerIn: parent
        width: Math.max(5, Math.min(12, Math.round(icon.actualSize * 0.23)))
        height: width
        radius: width / 2
        color: Colours.palette.m3ROLE
    }
}
""".replace("m3ROLE", "m3" + role)
    if not target.exists() or target.read_text() != component:
        target.write_text(component)


def write_caelestia_power(palette):
    """Bind only the bar icon to the live primary colour, including previews."""
    path = Path.home() / ".local/opt/caelestia-niri/run/modules/bar/components/Power.qml"
    if not path.exists():
        return
    source = path.read_text()
    role = "primary" if palette.get("primary") else "onSurface"
    binding = "color: Colours.palette.m3" + role
    if binding in source:
        return
    old = "color: Colours.palette.m3error"
    if source.count(old) != 1 or 'text: "power_settings_new"' not in source:
        raise ValueError("Unexpected Caelestia Power.qml, keeping it unchanged")
    path.write_text(source.replace(old, binding))


def write_prism_plus(palette):
    """Update only the Prism fields owned by the wallpaper theme."""
    import tempfile
    path = Path.home() / ".codex-prism/config.json"
    if not path.is_file() or path.is_symlink():
        return
    try:
        original = path.read_bytes()
        cfg = json.loads(original)
        if not isinstance(cfg, dict):
            raise ValueError("invalid Prism settings")
        accent = palette["iris"]
        fields = dict(bg=palette["base"], side=palette["mantle"],
                      card=blend(palette["base"], palette["surface0"], .46),
                      ink=palette["text"], tint=accent, gold=palette["gold"],
                      rose=palette["rose"], foam=palette["foam"])
        if not all(re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in fields.values()):
            raise ValueError("invalid Prism colour")
        if "morandi" not in cfg:
            cfg.update(language="zh-CN", motionLevel="reduced", autoCheckUpdates=False,
                       liquidGlass=False, dotBackground=False, autoTint=False,
                       sidebarGlowMode="custom", darkPalette="warm")
        cfg.update(morandi=fields, sidebarGlowColor=accent, sidebarGlowColor2=palette["rose"])
        data = (json.dumps(cfg, ensure_ascii=False, indent=2) + "\n").encode()
        if data == original:
            return
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            out.write(data)
        try:
            if path.read_bytes() == original:
                tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    except (OSError, ValueError) as exc:
        print(f"Prism Plus: {exc}", file=sys.stderr)


def write_qq_drag(palette):
    """Replace only the known transparent QQ placeholder or our own icon."""
    from hashlib import sha256
    from io import BytesIO
    from tempfile import NamedTemporaryFile

    root = Path.home() / ".config/QQ/versions"
    if not (root / "config.json").is_file():
        return
    try:
        from PIL import Image, ImageDraw, PngImagePlugin
        version = json.loads((root / "config.json").read_text())["curVersion"]
        if not re.fullmatch(r"[0-9.]+-[0-9]+", version):
            return
        target = root / version / "resource/drag.png"
        if not target.is_file() or target.is_symlink() or root.resolve() not in target.resolve().parents:
            return
        old = target.read_bytes()
        original = "cbf0bfeef6862daf385e502e79b4f1bfdb47239095dafdad747a20efde9ac33a"
        if sha256(old).hexdigest() != original:
            with Image.open(BytesIO(old)) as im:
                if im.info.get("Generator") != "morandi-qq-drag":
                    return
        else:
            backup = Path.home() / ".local/state/morandi/qq" / version / "drag.png"
            backup.parent.mkdir(parents=True, exist_ok=True)
            if not backup.exists():
                backup.write_bytes(old)
            if sha256(backup.read_bytes()).hexdigest() != original:
                return

        accent = "#" + palette["primary"].lstrip("#")
        base = "#" + palette.get("surface", palette.get("base")).lstrip("#")
        im = Image.new("RGBA", (256, 224))
        draw = ImageDraw.Draw(im)
        draw.rounded_rectangle((12, 16, 214, 178), 34, fill=base, outline=accent, width=10)
        draw.ellipse((47, 47, 80, 80), fill=accent)
        draw.polygon([(35, 148), (86, 94), (111, 118), (151, 71), (192, 119), (192, 148)], fill=accent)
        draw.ellipse((140, 108, 246, 214), fill=accent, outline=base, width=9)
        draw.line((168, 161, 218, 161), fill=base, width=12)
        draw.line((193, 136, 193, 186), fill=base, width=12)
        meta = PngImagePlugin.PngInfo()
        meta.add_text("Generator", "morandi-qq-drag")
        data = BytesIO()
        im.resize((64, 56), Image.Resampling.LANCZOS).save(data, "PNG", pnginfo=meta)
        if old != data.getvalue():
            with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
                tmp.write(data.getvalue())
            Path(tmp.name).replace(target)
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print("QQ drag icon skipped:", exc, file=sys.stderr)


def prism_from_caelestia(values):
    colors = {re.sub(r"(?<!^)([A-Z])", r"_\1", k).lower(): "#" + v.lstrip("#")
              for k, v in values.items() if isinstance(v, str)}
    required = {"surface", "on_surface", "surface_variant", "primary", "secondary",
                "tertiary", "outline", "error", "surface_container_lowest"}
    if not required <= colors.keys():
        return
    palette = generate_palette(colors)
    palette.update(base=colors["surface"], text=colors["on_surface"],
                   mantle=colors["surface_container_lowest"], surface0=colors["surface_variant"])
    write_prism_plus(palette)
    write_qq_drag(palette)


def write_caelestia(palette, colors):
    """Only update the Caelestia shell, leaving system theme appliers disabled."""
    target = Path.home() / ".local/state/caelestia/scheme.json"
    if os.environ.get("SCHEME_COLOURS"):
        scheme = json.loads(target.read_text())
        if scheme["mode"] != "dark" or scheme["name"] != "dynamic":
            return
        colors = {re.sub(r"(?<!^)([A-Z])", r"_\1", k).lower(): "#" + v.lstrip("#")
                  for k, v in json.loads(os.environ["SCHEME_COLOURS"]).items()}
        palette = generate_palette(colors)
    else:
        source = next(Path("/usr/lib").glob("python*/site-packages/caelestia/data/schemes/caelestia/default/dark.txt"))
        scheme = dict(name="dynamic", flavour="default", mode="dark", variant="tonalspot",
                      colours=dict(line.split() for line in source.read_text().splitlines() if line.strip()))
    values = scheme["colours"]
    apply_caelestia_palette(values, palette, colors)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".morandi.tmp")
    temp.write_text(json.dumps(scheme, indent=2) + "\n")
    temp.replace(target)
    prism_from_caelestia(values)
    write_nautilus(values)


def write_nautilus(palette=None):
    """Keep native GTK colors, including high contrast and backdrop states."""
    from tempfile import NamedTemporaryFile

    css = """/* Generated by morandi-gen.py — inherit the active GTK theme */
window.nautilus-window .nautilus-list-view .nautilus-view-cell { padding: 3px 6px; }
window.nautilus-window .nautilus-list-view columnview > listview { padding-top: 8px; }
window.nautilus-window .navigation-sidebar > row { margin: 1px 6px; }

@media (prefers-reduced-motion: no-preference) {
  window.nautilus-window .nautilus-list-view columnview > listview > row,
  window.nautilus-window .nautilus-grid-view gridview > child {
    transition: background-color 120ms ease-out, color 120ms ease-out;
  }
  window.nautilus-window .nautilus-list-view columnview > listview > row:selected,
  window.nautilus-window .nautilus-grid-view gridview > child:selected {
    transition-duration: 160ms;
  }
  window.nautilus-window .navigation-sidebar > row {
    transition: background-color 180ms ease-out, color 180ms ease-out;
  }
  window.nautilus-window headerbar button,
  window.nautilus-window popover modelbutton {
    transition: background-color 100ms ease-out, color 100ms ease-out, transform 100ms ease-out;
  }
  window.nautilus-window headerbar button:active {
    transform: scale(0.96);
    transition-duration: 80ms;
  }
  window.nautilus-window scrollbar slider {
    transition: background-color 150ms ease-out, opacity 150ms ease-out;
  }
}
"""
    folder = Path.home() / ".config/gtk-4.0"
    folder.mkdir(parents=True, exist_ok=True)

    def update(path, content):
        path = path.resolve()
        if path.exists() and path.read_text() == content:
            return
        with NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
            tmp.write(content)
        Path(tmp.name).replace(path)

    update(folder / "nautilus-morandi.css", css)
    gtk = folder / "gtk.css"
    current = gtk.read_text() if gtk.exists() else ""
    rule = '@import url("nautilus-morandi.css");'
    if rule not in current.splitlines():
        update(gtk, current.rstrip() + "\n" + rule + "\n")


def apply_caelestia_palette(values, palette, colors):
    for key, colour in colors.items():
        name = re.sub(r"_([a-z])", lambda m: m[1].upper(), key)
        if name in values and isinstance(colour, str) and re.fullmatch("#[0-9a-fA-F]{6}", colour):
            values[name] = colour[1:]
    for name, key in {"background": "base", "surface": "base", "onSurface": "text",
                      "onBackground": "text", "outline": "overlay1", "surfaceContainerLowest": "mantle",
                      "surfaceVariant": "surface0", "onSurfaceVariant": "subtext0"}.items():
        values[name] = palette[key].lstrip("#")


def write_caelestia_selection(selection):
    """List previews or atomically apply one installed palette to the shell only."""
    from caelestia.utils.scheme import (Scheme, get_scheme_names, get_scheme_flavours,
        get_scheme_modes, scheme_variants, read_colours_from_file, scheme_path)
    from caelestia.utils.material import get_colours_for_image
    current = json.loads(scheme_path.read_text())
    options = []
    failures = []
    for name in sorted(get_scheme_names()):
        for flavour in sorted(get_scheme_flavours(name)):
            for mode in get_scheme_modes(name, flavour):
                variants = scheme_variants if name == "dynamic" else [current["variant"]]
                for variant in variants:
                    key = [name, flavour, mode, variant]
                    if selection and key != selection:
                        continue
                    item = Scheme(dict(name=name, flavour=flavour, mode=mode, variant=variant, colours={}))
                    try:
                        if name == "dynamic":
                            values = get_colours_for_image(scheme=item)
                            if mode == "dark":
                                colors = {re.sub(r"(?<!^)([A-Z])", r"_\1", k).lower(): "#" + v.lstrip("#")
                                          for k, v in values.items()}
                                apply_caelestia_palette(values, generate_palette(colors), colors)
                        else:
                            values = read_colours_from_file(item.get_colours_path())
                        swatches = ["#" + values[k].lstrip("#") for k in
                                    ("surface", "onSurface", "primary", "secondary", "tertiary")]
                    except (OSError, ValueError, KeyError) as exc:
                        if selection:
                            raise
                        failures.append(str(exc))
                        continue
                    if selection:
                        Scheme(dict(name=name, flavour=flavour, mode=mode, variant=variant, colours=values)).save()
                        if mode == "dark":
                            prism_from_caelestia(values)
                        write_nautilus(values)
                        return
                    options.append(dict(key=key, colors=swatches))
    if selection:
        raise ValueError("Scheme no longer available")
    print(json.dumps(dict(current=[current[k] for k in ("name", "flavour", "mode", "variant")],
                          options=options, skipped=len(failures))))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prism-only", action="store_true")
    parser.add_argument("--wallpaper", help="Path to current wallpaper for limine sync")
    parser.add_argument("--caelestia-catalog", action="store_true")
    parser.add_argument("--caelestia-apply", nargs=4)
    parser.add_argument("--caelestia-tools", action="store_true")
    parser.add_argument("--caelestia-island", action="store_true")
    parser.add_argument("--caelestia-clock", action="store_true")
    parser.add_argument("--caelestia-backdrop", action="store_true")
    parser.add_argument("--caelestia-icon-dot", action="store_true")
    parser.add_argument("--caelestia-power-only", action="store_true")
    parser.add_argument("--caelestia-only", action="store_true")
    parser.add_argument("--dms-only", action="store_true")
    parser.add_argument("--watch-dms", action="store_true")
    parser.add_argument("--dms-classic", action="store_true", help="Apply the left-edge DMS Classic preset once")
    parser.add_argument("--noctalia-preset", type=Path, metavar="TOML",
                        help="Apply the left bar and panel preset once to a Noctalia settings file")
    parser.add_argument("--nautilus-only", action="store_true")
    parser.add_argument("--qq-drag-only", action="store_true")
    args = parser.parse_args()
    if args.qq_drag_only:
        scheme = Path.home() / ".local/state/caelestia/scheme.json"
        return write_qq_drag(json.loads(scheme.read_text())["colours"])
    if args.nautilus_only:
        return write_nautilus()
    if args.caelestia_catalog or args.caelestia_apply:
        return write_caelestia_selection(args.caelestia_apply)
    if args.caelestia_tools:
        scheme = Path.home() / ".local/state/caelestia/scheme.json"
        return write_caelestia_tools(json.loads(scheme.read_text())["colours"])
    if args.caelestia_island:
        scheme = Path.home() / ".local/state/caelestia/scheme.json"
        return write_caelestia_island(json.loads(scheme.read_text())["colours"],
                                     Path.home() / ".local/opt/caelestia-niri/run")
    if args.caelestia_clock:
        scheme = Path.home() / ".local/state/caelestia/scheme.json"
        return write_caelestia_clock(json.loads(scheme.read_text())["colours"],
                                    Path.home() / ".local/opt/caelestia-niri/run")
    if args.caelestia_backdrop:
        scheme = Path.home() / ".local/state/caelestia/scheme.json"
        return write_caelestia_backdrop(json.loads(scheme.read_text())["colours"],
                                        Path.home() / ".local/opt/caelestia-niri/run")
    if args.caelestia_icon_dot:
        scheme = Path.home() / ".local/state/caelestia/scheme.json"
        return write_caelestia_icon_dot(json.loads(scheme.read_text())["colours"],
                                       Path.home() / ".local/opt/caelestia-niri/run")
    if args.caelestia_power_only:
        scheme = Path.home() / ".local/state/caelestia/scheme.json"
        return write_caelestia_power(json.loads(scheme.read_text())["colours"])
    if args.dms_classic:
        apply_dms_classic()
        args.dms_only = True
    if args.watch_dms:
        return watch_dms()

    if args.prism_only:
        scheme = Path.home() / ".local/state/caelestia/scheme.json"
        if scheme.exists():
            current = json.loads(scheme.read_text())
            if current["mode"] == "dark":
                return prism_from_caelestia(current["colours"])

    if not NOCTALIA_COLORS.exists():
        print(f"Error: {NOCTALIA_COLORS} not found")
        sys.exit(1)

    with open(NOCTALIA_COLORS) as f:
        colors = json.load(f)

    palette = generate_palette(colors)
    if args.prism_only:
        return write_prism_plus(palette)
    if args.caelestia_only:
        return write_caelestia(palette, colors)
    if args.noctalia_preset:
        return write_noctalia(palette, args.noctalia_preset)
    if args.dms_only or (Path.home() / ".local/state/dms/session.json").exists() and subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", "dms.service"]).returncode == 0:
        write_dms(palette)
    if args.dms_only:
        return
    write_prism_plus(palette)
    write_qq_drag(palette)
    write_niri(palette)
    write_hyprland(palette)
    write_mango(palette)
    write_starship(palette)
    write_fcitx5(palette)
    write_fastfetch(palette)
    write_alacritty(palette)
    write_ghostty(palette)
    write_nautilus(palette)
    write_kde(colors)
    write_obs(palette)
    write_clash_verge(palette)
    write_cava(palette)
    write_flclash(palette)
    write_libswell(palette)
    write_zed(palette)
    write_vscode(palette)
    write_idea(palette)

    apply_system_changes(args.wallpaper)
    
    try:
        write_blender(palette)
    except Exception as e:
        print(f"Failed to write blender theme: {e}")
        
    try:
        write_krita_tvp(palette)
    except Exception as e:
        print(f"Failed to write krita tvp theme: {e}")
        
    try:
        write_godot(palette)
    except Exception as e:
        print(f"Failed to write godot theme: {e}")
        
    try:
        write_krita(palette)
    except Exception as e:
        print(f"Failed to write krita theme: {e}")

    try:
        write_tvp_timeline(palette)
    except Exception as e:
        print(f"Failed to write tvp_timeline theme: {e}")


    try:
        write_obs(palette)
    except Exception as e:
        print(f"Failed to write obs theme: {e}")

    write_opencode(palette)
    write_pi(palette)
    write_antigravity(palette)
    write_antigravity_ide(palette)
    write_ly(palette)
    
    try:
        write_bilibili_danmaku(palette)
    except Exception as e:
        print(f"Failed to write bilibili_danmaku theme: {e}")
        
    apply_system_changes(args.wallpaper)
    print("Morandi theme generated and system changes applied successfully.")

if __name__ == "__main__":
    main()
