#!/usr/bin/env python3
"""Génère le cadran « Cadran » au format Watch Face Format (WFF v1).

Produit :
  - watchface/src/main/res/raw/watchface.xml   (description du cadran)
  - watchface/src/main/res/drawable-nodpi/*.png (aiguilles)
  - watchface/src/main/res/drawable-nodpi/preview.png (aperçu montré sur la montre)
  - mobile/src/main/res/drawable-nodpi/watchface_preview.png (aperçu dans l'app téléphone)

Usage : python3 tools/generate_watchface.py
Toutes les cotes sont exprimées sur un canevas virtuel de 450 x 450 px,
mis à l'échelle automatiquement par la montre (Galaxy Watch6 40 mm : 396 x 396 px).
"""
from __future__ import annotations

import math
import os
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFilter, ImageFont
import random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF_RES = os.path.join(ROOT, "watchface", "src", "main", "res")
MOBILE_RES = os.path.join(ROOT, "mobile", "src", "main", "res")

SIZE = 450
C = SIZE / 2

# Thèmes de couleur : (id, clé de chaîne, couleur d'accent, couleur secondaire)
THEMES = [
    ("0", "theme_orange", "#FFFF7A1A", "#FF5C2B05"),
    ("1", "theme_blue", "#FF3DA5FF", "#FF0D3157"),
    ("2", "theme_green", "#FF3DDC84", "#FF0E4A2A"),
    ("3", "theme_red", "#FFFF4D5E", "#FF5A1219"),
    ("4", "theme_purple", "#FFB388FF", "#FF35225C"),
    ("5", "theme_gold", "#FFE6C068", "#FF4D3D16"),
    ("6", "theme_white", "#FFFFFFFF", "#FF3A3A3A"),
]

# Fonds : (id, clé de chaîne, couleur centre, couleur bord) ; couleurs None = image « tapisserie »
BACKGROUNDS = [
    ("3", "bg_tapisserie", None, None),
    ("0", "bg_black", "#FF1C1C1E", "#FF000000"),
    ("1", "bg_graphite", "#FF33373E", "#FF0E1013"),
    ("2", "bg_navy", "#FF1A2A4F", "#FF03060E"),
]

ACCENT = "[CONFIGURATION.themeColor.0]"
ACCENT_DIM = "[CONFIGURATION.themeColor.1]"

# Géométrie des aiguilles : (fichier, largeur, longueur vers la pointe, longueur de queue)
HOUR = ("hand_hour", 20, 118, 18)
MINUTE = ("hand_minute", 14, 178, 18)
HOUR_INLAY = ("hand_hour_inlay", 6, 112, -30)  # queue négative : commence après le centre
MINUTE_INLAY = ("hand_minute_inlay", 4, 172, -30)
SECOND = ("hand_second", 14, 196, 42)

# Complications : (slotId, nom, centre x, centre y, fournisseur par défaut, type par défaut)
COMP_SIZE = 80
COMPLICATIONS = [
    ("0", "comp_left", 140, 225, "WATCH_BATTERY", "RANGED_VALUE"),
    ("1", "comp_right", 310, 225, "STEP_COUNT", "SHORT_TEXT"),
    ("2", "comp_bottom", 225, 308, "SUNRISE_SUNSET", "SHORT_TEXT"),
]


# --------------------------------------------------------------------------
# Images des aiguilles (blanches : la couleur est appliquée par tintColor)
# --------------------------------------------------------------------------
def hand_image(width: int, tip: int, tail: int, kind: str) -> Image.Image:
    scale = 4  # sur-échantillonnage pour un anticrénelage propre
    h = tip + max(tail, 0)
    img = Image.new("RGBA", (width * scale, h * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    W, H = width * scale, h * scale
    if kind == "base":
        # Aiguille blanche avec liseré sombre
        d.rounded_rectangle((0, 0, W - 1, H - 1), radius=W // 2, fill=(20, 20, 20, 255))
        b = int(1.5 * scale)
        d.rounded_rectangle((b, b, W - 1 - b, H - 1 - b), radius=W // 2 - b, fill=(245, 245, 245, 255))
    elif kind == "inlay":
        d.rounded_rectangle((0, 0, W - 1, H - 1), radius=W // 2, fill=(255, 255, 255, 255))
    elif kind == "second":
        needle = 4 * scale
        x0 = (W - needle) // 2
        d.rounded_rectangle((x0, 0, x0 + needle - 1, H - 1), radius=needle // 2, fill=(255, 255, 255, 255))
        # contrepoids dans la queue
        cy = H - int(tail * 0.45 * scale)
        r = W // 2 - 1
        d.ellipse((W // 2 - r, cy - r, W // 2 + r, cy + r), fill=(255, 255, 255, 255))
    return img.resize((width, h), Image.LANCZOS)


def hand_xml(tag: str, spec, tint: str | None = None, extra: str = "") -> str:
    name, width, tip, tail = spec
    tail_px = max(tail, 0)
    height = tip + tail_px
    # Le point de pivot est le centre du cadran.
    if tail >= 0:
        pivot_from_top = tip
        y = C - tip
    else:  # inlay : l'image commence à |tail| px du centre, côté pointe
        pivot_from_top = tip  # on garde la même convention : l'image va jusqu'au centre
        y = C - tip
    pivot_y = pivot_from_top / height
    t = f' tintColor="{tint}"' if tint else ""
    return (
        f'<{tag} resource="{name}" x="{C - width / 2:g}" y="{y:g}" width="{width}" height="{height}" '
        f'pivotX="0.5" pivotY="{pivot_y:.4f}"{t}>{extra}</{tag}>'
    )


def inlay_image(width: int, tip: int, start: int) -> Image.Image:
    """Image allant de la pointe jusqu'au centre, l'incrustation ne couvrant que [start, tip]."""
    scale = 4
    img = Image.new("RGBA", (width * scale, tip * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    W = width * scale
    top = 10 * scale
    bottom = (tip - start) * scale
    d.rounded_rectangle((0, top, W - 1, bottom), radius=W // 2, fill=(255, 255, 255, 255))
    return img.resize((width, tip), Image.LANCZOS)


# --------------------------------------------------------------------------
# Chiffres 1 à 12 (police Quicksand semi-grasse, licence OFL, voir tools/fonts)
# --------------------------------------------------------------------------
FONTS_DIR = os.path.join(ROOT, "tools", "fonts")
EASTERN_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
# Styles de chiffres : (id, clé de chaîne, ressource, police, taille, chiffres orientaux ?)
NUMERAL_STYLES = [
    ("0", "num_eastern", "numerals_eastern", os.path.join(FONTS_DIR, "ReadexPro-Medium-Arabic.ttf"), 44, True),
    ("1", "num_western", "numerals_western", os.path.join(FONTS_DIR, "Quicksand-SemiBold.ttf"), 46, False),
]
NUMERAL_RADIUS = 164     # distance du centre au centre de chaque chiffre
NUMERAL_COLOR = (236, 236, 226, 255)  # blanc cassé « luminescent »


def numerals_image(style=NUMERAL_STYLES[0]) -> Image.Image:
    """Calque transparent 450 x 450 contenant les 12 chiffres, droits, autour du cadran."""
    _sid, _key, _res, font_path, size, eastern = style
    scale = 4
    img = Image.new("RGBA", (SIZE * scale, SIZE * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(font_path, size * scale)
    for n in range(1, 13):
        cx, cy = polar(NUMERAL_RADIUS, n * 30)
        txt = str(n).translate(EASTERN_DIGITS) if eastern else str(n)
        l, t, r, b = d.textbbox((0, 0), txt, font=font)
        # centrage optique sur la boîte englobante réelle des chiffres
        x = cx * scale - (l + r) / 2
        y = cy * scale - (t + b) / 2
        d.text((x, y), txt, font=font, fill=NUMERAL_COLOR)
    return img.resize((SIZE, SIZE), Image.LANCZOS)


def numerals_xml() -> str:
    opts = "\n".join(
        f"""      <ListOption id="{sid}">
        <Group name="numerals_group_{sid}" x="0" y="0" width="{SIZE}" height="{SIZE}">
          <PartImage name="{res}" x="0" y="0" width="{SIZE}" height="{SIZE}">
            <Image resource="{res}"/>
          </PartImage>
          <Variant mode="AMBIENT" target="alpha" value="170"/>
        </Group>
      </ListOption>"""
        for sid, _key, res, *_ in NUMERAL_STYLES
    )
    return f"""
    <!-- Chiffres 1 à 12 (arabes orientaux ou occidentaux, au choix) -->
    <ListConfiguration id="numerals">
{opts}
    </ListConfiguration>"""


# --------------------------------------------------------------------------
# Fond « tapisserie » : grille de petits carrés pyramidaux séparés par des sillons
# --------------------------------------------------------------------------
def tapisserie_image(size: int = SIZE, cell: float = 15.0) -> Image.Image:
    scale = 4
    N = size * scale
    c = cell * scale
    g = 2.0 * scale  # largeur du sillon
    img = Image.new("RGB", (N, N), (5, 5, 6))
    d = ImageDraw.Draw(img)
    n = int(math.ceil(size / cell)) + 1
    off = (size / 2) % cell * scale - c  # une intersection de sillons au centre du cadran
    rnd = random.Random(1)
    for i in range(n + 1):
        for j in range(n + 1):
            x0, y0 = off + i * c + g / 2, off + j * c + g / 2
            x1, y1 = x0 + c - g, y0 + c - g
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            t = (c - g) * 0.26  # demi-côté du sommet plat
            a, b, cc, dd = (cx - t, cy - t), (cx + t, cy - t), (cx + t, cy + t), (cx - t, cy + t)
            jit = rnd.randint(-2, 2)

            def col(v):
                return (v + jit, v + jit, v + jit + 2)

            d.polygon([(x0, y0), (x1, y0), b, a], fill=col(74))   # facette haute, éclairée
            d.polygon([(x0, y0), a, dd, (x0, y1)], fill=col(50))  # gauche
            d.polygon([(x1, y0), (x1, y1), cc, b], fill=col(28))  # droite
            d.polygon([(x0, y1), dd, cc, (x1, y1)], fill=col(17)) # basse
            d.polygon([a, b, cc, dd], fill=col(40))               # sommet plat
    img = img.filter(ImageFilter.GaussianBlur(scale * 0.35)).resize((size, size), Image.LANCZOS)
    # reflet diagonal doux (haut-gauche) et vignettage vers le bord
    shade = Image.new("L", (size, size))
    px = shade.load()
    for y in range(size):
        for x in range(size):
            r = math.hypot(x - size / 2, y - size / 2) / (size / 2)
            diag = ((size - x) + (size - y)) / (2 * size)
            px[x, y] = int(255 * max(0.0, min(1.0, (0.6 + 0.6 * diag) * (1 - 0.45 * r * r))))
    return Image.composite(img, Image.new("RGB", (size, size), (0, 0, 0)), shade)


# --------------------------------------------------------------------------
# watchface.xml
# --------------------------------------------------------------------------
def polar(r: float, deg: float):
    a = math.radians(deg)
    return C + r * math.sin(a), C - r * math.cos(a)


def ticks_xml() -> str:
    minor, major, quarter = [], [], []
    for i in range(60):
        deg = i * 6
        if i % 15 == 0:
            r0, r1, bucket = 192, 214, quarter
        elif i % 5 == 0:
            r0, r1, bucket = 197, 214, major
        else:
            r0, r1, bucket = 204, 214, minor
        x0, y0 = polar(r0, deg)
        x1, y1 = polar(r1, deg)
        bucket.append((x0, y0, x1, y1))

    def lines(items, color, thick, cap):
        return "\n".join(
            f'      <Line startX="{a:.2f}" startY="{b:.2f}" endX="{c:.2f}" endY="{d:.2f}">'
            f'<Stroke color="{color}" thickness="{thick}" cap="{cap}"/></Line>'
            for a, b, c, d in items
        )

    return f"""
    <!-- Graduations -->
    <PartDraw name="minute_ticks" x="0" y="0" width="{SIZE}" height="{SIZE}">
{lines(minor, "#FF6B6B6B", 2, "ROUND")}
      <Variant mode="AMBIENT" target="alpha" value="0"/>
    </PartDraw>
    <PartDraw name="hour_ticks" x="0" y="0" width="{SIZE}" height="{SIZE}">
{lines(major, "#FFF2F2F2", 5, "ROUND")}
      <Variant mode="AMBIENT" target="alpha" value="150"/>
    </PartDraw>
    <PartDraw name="quarter_ticks" x="0" y="0" width="{SIZE}" height="{SIZE}">
{lines(quarter, ACCENT, 8, "ROUND")}
      <Variant mode="AMBIENT" target="alpha" value="170"/>
    </PartDraw>"""


def background_xml() -> str:
    opts = []
    for bid, _key, center, edge in BACKGROUNDS:
        if center is None:
            fill = f"""          <PartImage name="bg_tapisserie" x="0" y="0" width="{SIZE}" height="{SIZE}">
            <Image resource="tapisserie"/>
          </PartImage>"""
        else:
            fill = f"""          <PartDraw name="bg_fill_{bid}" x="0" y="0" width="{SIZE}" height="{SIZE}">
            <Ellipse x="0" y="0" width="{SIZE}" height="{SIZE}">
              <Fill color="#FF000000">
                <RadialGradient centerX="{C:g}" centerY="{C:g}" radius="{C:g}" colors="{center} {edge}" positions="0 1"/>
              </Fill>
            </Ellipse>
          </PartDraw>"""
        opts.append(f"""      <ListOption id="{bid}">
        <Group name="background_{bid}" x="0" y="0" width="{SIZE}" height="{SIZE}">
{fill}
          <PartDraw name="bg_ring_{bid}" x="0" y="0" width="{SIZE}" height="{SIZE}">
            <Ellipse x="4" y="4" width="{SIZE - 8}" height="{SIZE - 8}">
              <Stroke color="{ACCENT_DIM}" thickness="3"/>
            </Ellipse>
          </PartDraw>
          <Variant mode="AMBIENT" target="alpha" value="0"/>
        </Group>
      </ListOption>""")
    return "    <!-- Fond (personnalisable) -->\n    <ListConfiguration id=\"background\">\n" + "\n".join(opts) + "\n    </ListConfiguration>"


def date_xml() -> str:
    return f"""
    <!-- Date : « SAM. 5 » -->
    <PartText name="date" x="125" y="94" width="200" height="34">
      <Text align="CENTER">
        <Font family="SYNC_TO_DEVICE" size="22" weight="MEDIUM" color="#FFFFFFFF">
          <Upper><Template>%s<Parameter expression="[DAY_OF_WEEK_S]"/></Template></Upper>
        </Font>
      </Text>
      <Variant mode="AMBIENT" target="alpha" value="190"/>
    </PartText>
    <PartText name="day" x="175" y="124" width="100" height="36">
      <Text align="CENTER">
        <Font family="SYNC_TO_DEVICE" size="28" weight="BOLD" color="{ACCENT}">
          <Template>%s<Parameter expression="[DAY]"/></Template>
        </Font>
      </Text>
      <Variant mode="AMBIENT" target="alpha" value="190"/>
    </PartText>"""


def complication_xml(slot) -> str:
    sid, name, cx, cy, provider, ptype = slot
    s = COMP_SIZE
    x, y = cx - s / 2, cy - s / 2
    h = s / 2
    ring = f"""          <PartDraw name="{name}_ring" x="0" y="0" width="{s}" height="{s}">
            <Ellipse x="3" y="3" width="{s - 6}" height="{s - 6}">
              <Fill color="#FF141414"/>
              <Stroke color="#FF3A3A3A" thickness="2"/>
            </Ellipse>
          </PartDraw>"""

    def text(part, y0, hgt, size, expr, color="#FFFFFFFF", weight="SEMI_BOLD"):
        return f"""          <PartText name="{name}_{part}" x="8" y="{y0}" width="{s - 16}" height="{hgt}">
            <Text align="CENTER" ellipsis="TRUE">
              <Font family="SYNC_TO_DEVICE" size="{size}" weight="{weight}" color="{color}">
                <Template>%s<Parameter expression="{expr}"/></Template>
              </Font>
            </Text>
          </PartText>"""

    def icon(y0, sz):
        return f"""          <PartImage name="{name}_icon" x="{h - sz / 2:g}" y="{y0}" width="{sz}" height="{sz}" tintColor="{ACCENT}">
            <Image resource="[COMPLICATION.MONOCHROMATIC_IMAGE]"/>
          </PartImage>"""

    value_angle = (
        "([COMPLICATION.RANGED_VALUE_VALUE] - [COMPLICATION.RANGED_VALUE_MIN]) / "
        "([COMPLICATION.RANGED_VALUE_MAX] - [COMPLICATION.RANGED_VALUE_MIN]) * 360"
    )
    ranged = f"""        <Complication type="RANGED_VALUE">
          <Group name="{name}_ranged" x="0" y="0" width="{s}" height="{s}">
          <PartDraw name="{name}_track" x="0" y="0" width="{s}" height="{s}">
            <Ellipse x="3" y="3" width="{s - 6}" height="{s - 6}">
              <Fill color="#FF141414"/>
            </Ellipse>
            <Arc centerX="{h:g}" centerY="{h:g}" width="{s - 10}" height="{s - 10}" startAngle="0" endAngle="360">
              <Stroke color="{ACCENT_DIM}" thickness="6"/>
            </Arc>
          </PartDraw>
          <PartDraw name="{name}_progress" x="0" y="0" width="{s}" height="{s}">
            <Arc centerX="{h:g}" centerY="{h:g}" width="{s - 10}" height="{s - 10}" startAngle="0" endAngle="0">
              <Stroke color="{ACCENT}" thickness="6" cap="ROUND"/>
              <Transform target="endAngle" value="{escape(value_angle)}"/>
            </Arc>
          </PartDraw>
{icon(13, 20)}
{text("value", 36, 26, 19, "[COMPLICATION.TEXT]")}
          </Group>
        </Complication>"""
    short = f"""        <Complication type="SHORT_TEXT">
          <Group name="{name}_short" x="0" y="0" width="{s}" height="{s}">
{ring}
{icon(10, 20)}
{text("text", 30, 26, 19, "[COMPLICATION.TEXT]")}
{text("title", 53, 18, 13, "[COMPLICATION.TITLE]", "#FFB0B0B0", "NORMAL")}
          </Group>
        </Complication>"""
    mono = f"""        <Complication type="MONOCHROMATIC_IMAGE">
          <Group name="{name}_mono" x="0" y="0" width="{s}" height="{s}">
{ring}
{icon(int(h - 18), 36)}
          </Group>
        </Complication>"""
    small = f"""        <Complication type="SMALL_IMAGE">
          <Group name="{name}_small" x="0" y="0" width="{s}" height="{s}">
{ring}
          <PartImage name="{name}_small_image" x="{h - 24:g}" y="{h - 24:g}" width="48" height="48">
            <Image resource="[COMPLICATION.SMALL_IMAGE]"/>
          </PartImage>
          </Group>
        </Complication>"""
    empty = f"""        <Complication type="EMPTY">
          <Group name="{name}_empty" x="0" y="0" width="{s}" height="{s}">
          <PartDraw name="{name}_empty_ring" x="0" y="0" width="{s}" height="{s}">
            <Ellipse x="3" y="3" width="{s - 6}" height="{s - 6}">
              <Stroke color="#FF2A2A2A" thickness="2"/>
            </Ellipse>
          </PartDraw>
          </Group>
        </Complication>"""
    return f"""    <ComplicationSlot slotId="{sid}" name="{name}" displayName="{name}" x="{x:g}" y="{y:g}" width="{s}" height="{s}"
        supportedTypes="RANGED_VALUE SHORT_TEXT MONOCHROMATIC_IMAGE SMALL_IMAGE EMPTY" isCustomizable="TRUE">
      <DefaultProviderPolicy defaultSystemProvider="{provider}" defaultSystemProviderType="{ptype}"/>
      <BoundingOval x="0" y="0" width="{s}" height="{s}"/>
{ranged}
{short}
{mono}
{small}
{empty}
      <Variant mode="AMBIENT" target="alpha" value="150"/>
    </ComplicationSlot>"""


def hands_xml() -> str:
    ambient = '<Variant mode="AMBIENT" target="alpha" value="200"/>'
    return f"""
    <!-- Aiguilles des heures et des minutes -->
    <AnalogClock x="0" y="0" width="{SIZE}" height="{SIZE}">
      {hand_xml("HourHand", HOUR, extra=ambient)}
      {hand_xml("MinuteHand", MINUTE, extra=ambient)}
    </AnalogClock>
    <AnalogClock x="0" y="0" width="{SIZE}" height="{SIZE}">
      {hand_xml("HourHand", (HOUR_INLAY[0], HOUR_INLAY[1], HOUR_INLAY[2], 0), ACCENT)}
      {hand_xml("MinuteHand", (MINUTE_INLAY[0], MINUTE_INLAY[1], MINUTE_INLAY[2], 0), ACCENT)}
    </AnalogClock>
    <!-- Trotteuse (désactivable) -->
    <BooleanConfiguration id="showSeconds">
      <BooleanOption id="TRUE">
        <AnalogClock x="0" y="0" width="{SIZE}" height="{SIZE}">
          {hand_xml("SecondHand", SECOND, ACCENT)}
          <Variant mode="AMBIENT" target="alpha" value="0"/>
        </AnalogClock>
      </BooleanOption>
    </BooleanConfiguration>
    <!-- Axe central -->
    <PartDraw name="center_cap" x="0" y="0" width="{SIZE}" height="{SIZE}">
      <Ellipse x="{C - 9:g}" y="{C - 9:g}" width="18" height="18"><Fill color="{ACCENT}"/></Ellipse>
      <Ellipse x="{C - 4:g}" y="{C - 4:g}" width="8" height="8"><Fill color="#FF000000"/></Ellipse>
    </PartDraw>"""


def user_configs_xml() -> str:
    colors = "\n".join(
        f'      <ColorOption id="{tid}" displayName="{key}" colors="{a} {b}"/>' for tid, key, a, b in THEMES
    )
    bgs = "\n".join(f'      <ListOption id="{bid}" displayName="{key}"/>' for bid, key, *_ in BACKGROUNDS)
    nums = "\n".join(f'      <ListOption id="{sid}" displayName="{key}"/>' for sid, key, *_ in NUMERAL_STYLES)
    return f"""  <UserConfigurations>
    <ColorConfiguration id="themeColor" displayName="config_color" defaultValue="0">
{colors}
    </ColorConfiguration>
    <ListConfiguration id="background" displayName="config_background" defaultValue="3">
{bgs}
    </ListConfiguration>
    <ListConfiguration id="numerals" displayName="config_numerals" defaultValue="0">
{nums}
    </ListConfiguration>
    <BooleanConfiguration id="showSeconds" displayName="config_seconds" defaultValue="TRUE"/>
  </UserConfigurations>"""


def watchface_xml() -> str:
    comps = "\n".join(complication_xml(c) for c in COMPLICATIONS)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!-- Fichier généré par tools/generate_watchface.py : modifiez le script plutôt que ce fichier. -->
<WatchFace width="{SIZE}" height="{SIZE}" clipShape="CIRCLE">
  <Metadata key="CLOCK_TYPE" value="ANALOG"/>
  <Metadata key="PREVIEW_TIME" value="10:08:32"/>
{user_configs_xml()}
  <Scene backgroundColor="#FF000000">
{background_xml()}
{ticks_xml()}
{numerals_xml()}
{date_xml()}
    <!-- Complications (batterie, pas, lever/coucher du soleil par défaut) -->
{comps}
{hands_xml()}
  </Scene>
</WatchFace>
"""


# --------------------------------------------------------------------------
# Aperçu PNG (rendu approximatif du cadran pour la montre et l'app)
# --------------------------------------------------------------------------
def hex_rgba(h: str):
    h = h.lstrip("#")
    if len(h) == 8:
        a, r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4, 6))
    else:
        a, (r, g, b) = 255, (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return (r, g, b, a)


def find_font(bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def render_preview(theme=THEMES[0], bg=BACKGROUNDS[0], numerals=NUMERAL_STYLES[0], out_size=450) -> Image.Image:
    S = 4
    N = SIZE * S
    accent = hex_rgba(theme[2])
    accent_dim = hex_rgba(theme[3])
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # fond : tapisserie ou dégradé radial
    if bg[2] is None:
        img.paste(TAPISSERIE.resize((N, N), Image.LANCZOS).convert("RGBA"), (0, 0))
        steps = 0
    else:
        c0, c1 = hex_rgba(bg[2]), hex_rgba(bg[3])
        steps = 120
    for i in range(steps, 0, -1):
        t = i / steps
        col = tuple(int(c0[k] + (c1[k] - c0[k]) * t) for k in range(3)) + (255,)
        r = C * S * t
        d.ellipse((N / 2 - r, N / 2 - r, N / 2 + r, N / 2 + r), fill=col)
    d.ellipse((4 * S, 4 * S, N - 4 * S, N - 4 * S), outline=accent_dim, width=3 * S)

    def line(r0, r1, deg, color, w):
        x0, y0 = polar(r0, deg)
        x1, y1 = polar(r1, deg)
        d.line((x0 * S, y0 * S, x1 * S, y1 * S), fill=color, width=int(w * S))
        for (px, py) in ((x0, y0), (x1, y1)):
            rr = w * S / 2
            d.ellipse((px * S - rr, py * S - rr, px * S + rr, py * S + rr), fill=color)

    for i in range(60):
        if i % 15 == 0:
            line(192, 214, i * 6, accent, 8)
        elif i % 5 == 0:
            line(197, 214, i * 6, (242, 242, 242, 255), 5)
        else:
            line(204, 214, i * 6, (107, 107, 107, 255), 2)

    img.alpha_composite(numerals_image(numerals).resize((N, N), Image.LANCZOS))

    fr = find_font(False)
    fb = find_font(True)
    f_date = ImageFont.truetype(fr, 20 * S) if fr else ImageFont.load_default()
    f_day = ImageFont.truetype(fb, 25 * S) if fb else ImageFont.load_default()
    f_comp = ImageFont.truetype(fb, 16 * S) if fb else ImageFont.load_default()
    f_small = ImageFont.truetype(fr, 12 * S) if fr else ImageFont.load_default()
    d.text((C * S, 111 * S), "SAM.", font=f_date, fill=(255, 255, 255, 255), anchor="mm")
    d.text((C * S, 142 * S), "5", font=f_day, fill=accent, anchor="mm")

    # complications d'exemple
    previews = [("78 %", None, 0.78), ("6 482", "pas", None), ("17:02", "coucher", None)]
    for (sid, name, cx, cy, *_), (txt, title, frac) in zip(COMPLICATIONS, previews):
        r = (COMP_SIZE / 2 - 3) * S
        d.ellipse((cx * S - r, cy * S - r, cx * S + r, cy * S + r), fill=(20, 20, 20, 255),
                  outline=(58, 58, 58, 255) if frac is None else None, width=2 * S)
        if frac is not None:
            ra = (COMP_SIZE / 2 - 5) * S
            box = (cx * S - ra, cy * S - ra, cx * S + ra, cy * S + ra)
            d.arc(box, 0, 360, fill=accent_dim, width=6 * S)
            d.arc(box, -90, -90 + 360 * frac, fill=accent, width=6 * S)
            d.text((cx * S, (cy + 7) * S), txt, font=f_comp, fill=(255, 255, 255, 255), anchor="mm")
            # petite icône batterie
            bx, by = cx * S, (cy - 14) * S
            d.rounded_rectangle((bx - 5 * S, by - 7 * S, bx + 5 * S, by + 7 * S), radius=2 * S, outline=accent, width=2 * S)
            d.rectangle((bx - 2 * S, by - 10 * S, bx + 2 * S, by - 7 * S), fill=accent)
        else:
            d.text((cx * S, (cy - 1) * S), txt, font=f_comp, fill=(255, 255, 255, 255), anchor="mm")
            d.text((cx * S, (cy + 17) * S), title, font=f_small, fill=(176, 176, 176, 255), anchor="mm")
            d.ellipse((cx * S - 4 * S, (cy - 23) * S, cx * S + 4 * S, (cy - 15) * S), fill=accent)

    # aiguilles à 10:08:32
    def draw_hand(spec, deg, kind, color=None):
        name, width, tip, tail = spec
        if kind == "inlay":
            im = inlay_image(width, tip, -tail)
            pivot = tip
        else:
            im = hand_image(width, tip, tail, kind)
            pivot = tip
        im = im.resize((im.width * S, im.height * S), Image.LANCZOS)
        if color is not None:
            solid = Image.new("RGBA", im.size, color)
            solid.putalpha(im.getchannel("A"))
            im = solid
        canvas = Image.new("RGBA", (N, N), (0, 0, 0, 0))
        canvas.paste(im, (int(N / 2 - im.width / 2), int(N / 2 - pivot * S)), im)
        return canvas.rotate(-deg, resample=Image.BICUBIC, center=(N / 2, N / 2))

    h, m, s = 10, 8, 32
    hdeg = (h % 12 + m / 60) * 30
    mdeg = (m + s / 60) * 6
    sdeg = s * 6
    for layer in (
        draw_hand(HOUR, hdeg, "base"),
        draw_hand(MINUTE, mdeg, "base"),
        draw_hand(HOUR_INLAY, hdeg, "inlay", accent),
        draw_hand(MINUTE_INLAY, mdeg, "inlay", accent),
        draw_hand(SECOND, sdeg, "second", accent),
    ):
        img.alpha_composite(layer)
    d = ImageDraw.Draw(img)
    d.ellipse((N / 2 - 9 * S, N / 2 - 9 * S, N / 2 + 9 * S, N / 2 + 9 * S), fill=accent)
    d.ellipse((N / 2 - 4 * S, N / 2 - 4 * S, N / 2 + 4 * S, N / 2 + 4 * S), fill=(0, 0, 0, 255))

    # masque circulaire
    mask = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, N - 1, N - 1), fill=255)
    out = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out.resize((out_size, out_size), Image.LANCZOS)


TAPISSERIE = tapisserie_image()


def main():
    drawable = os.path.join(WF_RES, "drawable-nodpi")
    raw = os.path.join(WF_RES, "raw")
    mobile_drawable = os.path.join(MOBILE_RES, "drawable-nodpi")
    for p in (drawable, raw, mobile_drawable):
        os.makedirs(p, exist_ok=True)

    hand_image(*HOUR[1:], "base").save(os.path.join(drawable, HOUR[0] + ".png"))
    hand_image(*MINUTE[1:], "base").save(os.path.join(drawable, MINUTE[0] + ".png"))
    hand_image(*SECOND[1:], "second").save(os.path.join(drawable, SECOND[0] + ".png"))
    inlay_image(HOUR_INLAY[1], HOUR_INLAY[2], -HOUR_INLAY[3]).save(os.path.join(drawable, HOUR_INLAY[0] + ".png"))
    inlay_image(MINUTE_INLAY[1], MINUTE_INLAY[2], -MINUTE_INLAY[3]).save(os.path.join(drawable, MINUTE_INLAY[0] + ".png"))

    for style in NUMERAL_STYLES:
        numerals_image(style).save(os.path.join(drawable, style[2] + ".png"))
    TAPISSERIE.save(os.path.join(drawable, "tapisserie.png"))
    old = os.path.join(drawable, "numerals.png")
    if os.path.exists(old):
        os.remove(old)

    with open(os.path.join(raw, "watchface.xml"), "w", encoding="utf-8") as f:
        f.write(watchface_xml())

    render_preview(out_size=300).save(os.path.join(drawable, "preview.png"))
    render_preview(out_size=600).save(os.path.join(mobile_drawable, "watchface_preview.png"))
    render_preview(numerals=NUMERAL_STYLES[1], out_size=600).save(
        os.path.join(mobile_drawable, "watchface_preview_western.png")
    )
    # Aperçus de chaque thème pour l'app téléphone
    for tid, key, *_ in THEMES:
        render_preview(theme=THEMES[int(tid)], out_size=240).save(
            os.path.join(mobile_drawable, f"preview_{key}.png")
        )
    print("Cadran généré.")


if __name__ == "__main__":
    main()
