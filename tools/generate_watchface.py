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

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
import random

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF_RES = os.path.join(ROOT, "watchface", "src", "main", "res")
MOBILE_RES = os.path.join(ROOT, "mobile", "src", "main", "res")

SIZE = 450
C = SIZE / 2


# Fonds : (id, clé de chaîne, couleur centre, couleur bord) ; couleurs None = image « tapisserie »
BACKGROUNDS = [
    ("3", "bg_tapisserie", None, None),
    ("0", "bg_black", "#FF1C1C1E", "#FF000000"),
    ("1", "bg_graphite", "#FF33373E", "#FF0E1013"),
    ("2", "bg_navy", "#FF1A2A4F", "#FF03060E"),
]


# Géométrie des aiguilles : (fichier, largeur, longueur vers la pointe, longueur de queue)
# Aiguilles « bâton » : largeur constante de l'axe jusqu'à la pointe, terminées en pointe.
HOUR = ("hand_hour", 18, 140, 20)
MINUTE = ("hand_minute", 14, 207, 20)    # pointe juste avant les index (r = 211)
SECOND = ("hand_second", 14, 208, 42)
HAND_FRAME = 3.6        # épaisseur du métal autour de la luminescence (px du canevas)
HAND_LUME_START = 24    # la luminescence commence à cette distance de l'axe

# Couleur « luminescente » (Super-LumiNova bleu), relevée sur la photo de référence (#00A0AA)
# puis légèrement éclaircie pour l'écran : cœur un peu plus clair + halo diffus.
LUME = (22, 206, 218, 255)        # matière luminescente
LUME_GLOW = (0, 160, 172)         # couleur du halo
GLOW_PAD = 7                      # marge autour des aiguilles pour le halo (px du canevas)


def add_glow(img: Image.Image, radius: float, strength: float = 0.65) -> Image.Image:
    """Ajoute un halo flou de couleur LUME_GLOW derrière les parties opaques de l'image."""
    alpha = img.getchannel("A").filter(ImageFilter.GaussianBlur(radius))
    alpha = alpha.point(lambda v: int(min(255, v * strength * 1.6)))
    glow = Image.new("RGBA", img.size, LUME_GLOW + (0,))
    glow.putalpha(alpha)
    glow.alpha_composite(img)
    return glow


METAL_BASE = (46, 49, 54)       # acier sombre (bruni)
METAL_LIGHT = (118, 124, 131)   # reflet du biseau, côté haut-gauche
METAL_DARK = (20, 22, 25)       # ombre du biseau, côté bas-droit


def _dilate(mask: Image.Image, px: int) -> Image.Image:
    for _ in range(px):
        mask = mask.filter(ImageFilter.MaxFilter(3))
    return mask


def _shift(mask: Image.Image, dx: int, dy: int) -> Image.Image:
    out = Image.new("L", mask.size, 0)
    out.paste(mask, (dx, dy))
    return out


def metal_framed_lume(lume: Image.Image, frame: int, glow_radius: float,
                      outer: Image.Image | None = None) -> Image.Image:
    """Matière luminescente (masque `lume`) sertie dans un contour métallique sombre biseauté,
    avec un halo de lumière qui déborde autour du métal. `outer` : silhouette du métal
    (par défaut, `lume` élargi de `frame`)."""
    if outer is None:
        outer = _dilate(lume, frame)
    k = max(1, frame // 2)
    ring = ImageChops.subtract(outer, lume)
    hl = ImageChops.multiply(ring, ImageChops.subtract(outer, _shift(outer, k, k)))
    sh = ImageChops.multiply(ring, ImageChops.subtract(outer, _shift(outer, -k, -k)))

    img = Image.new("RGBA", lume.size, METAL_BASE + (0,))
    img.putalpha(outer)
    for color, m in ((METAL_LIGHT, hl.point(lambda v: int(v * 0.7))), (METAL_DARK, sh)):
        layer = Image.new("RGBA", lume.size, color + (0,))
        layer.putalpha(m)
        img.alpha_composite(layer)
    fill = Image.new("RGBA", lume.size, LUME[:3] + (0,))
    fill.putalpha(lume)
    img.alpha_composite(fill)

    glow_a = lume.filter(ImageFilter.GaussianBlur(glow_radius)).point(lambda v: int(min(255, v * 1.05)))
    glow = Image.new("RGBA", lume.size, LUME_GLOW + (0,))
    glow.putalpha(glow_a)
    glow.alpha_composite(img)
    return glow




# --------------------------------------------------------------------------
# Images des aiguilles (blanches : la couleur est appliquée par tintColor)
# --------------------------------------------------------------------------
def hand_image(width: int, tip: int, tail: int, kind: str) -> Image.Image:
    scale = 4  # sur-échantillonnage pour un anticrénelage propre
    h = tip + max(tail, 0)
    img = Image.new("RGBA", (width * scale, h * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    W, H = width * scale, h * scale
    if kind == "lume":
        # Aiguille bâton (largeur constante, bout en pointe) en métal sombre,
        # remplie de matière luminescente, avec halo
        P = GLOW_PAD * scale
        Wt, Ht = W + 2 * P, H + 2 * P
        cx, py = Wt / 2, P + tip * scale          # axe de rotation
        hm = W / 2                                 # demi-largeur (constante)
        L = tip * scale
        point = W * 1.15                           # longueur de la pointe
        outer = Image.new("L", (Wt, Ht), 0)
        od = ImageDraw.Draw(outer)
        od.polygon([
            (cx - hm, py), (cx - hm, py - L + point), (cx, py - L),
            (cx + hm, py - L + point), (cx + hm, py),
        ], fill=255)
        tw = hm * 0.6                              # queue
        od.rounded_rectangle((cx - tw, py - 8 * scale, cx + tw, py + tail * scale), radius=tw, fill=255)
        hub = 9 * scale                            # moyeu
        od.ellipse((cx - hub, py - hub, cx + hub, py + hub), fill=255)
        b = int(HAND_FRAME * scale)
        lume = outer.filter(ImageFilter.MinFilter(2 * b + 1))
        cut = Image.new("L", (Wt, Ht), 0)
        ImageDraw.Draw(cut).rectangle((0, 0, Wt, py - HAND_LUME_START * scale), fill=255)
        lume = ImageChops.multiply(lume, cut)
        img = metal_framed_lume(lume, b, glow_radius=3.5 * scale, outer=outer)
        return img.resize((width + 2 * GLOW_PAD, h + 2 * GLOW_PAD), Image.LANCZOS)
    elif kind == "second":
        # Trotteuse en métal sombre très fin ; seule la flèche de la pointe est luminescente
        P = GLOW_PAD * scale
        Wt, Ht = W + 2 * P, H + 2 * P
        cx, py = Wt / 2, P + tip * scale
        outer = Image.new("L", (Wt, Ht), 0)
        od = ImageDraw.Draw(outer)
        nw = 1.1 * scale                              # demi-épaisseur de l'aiguille
        od.rectangle((cx - nw, P + 10 * scale, cx + nw, py + tail * scale), fill=255)
        half = W / 2 - 0.5 * scale                    # flèche
        od.polygon([(cx, P), (cx - half, P + 22 * scale), (cx + half, P + 22 * scale)], fill=255)
        r = 5 * scale                                 # contrepoids
        cy = py + (tail - 12) * scale
        od.ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
        od.ellipse((cx - 5 * scale, py - 5 * scale, cx + 5 * scale, py + 5 * scale), fill=255)
        b = int(1.6 * scale)
        tri = Image.new("L", (Wt, Ht), 0)
        ImageDraw.Draw(tri).polygon([(cx, P), (cx - half, P + 22 * scale), (cx + half, P + 22 * scale)], fill=255)
        lume = tri.filter(ImageFilter.MinFilter(2 * b + 1))
        img = metal_framed_lume(lume, b, glow_radius=3 * scale, outer=outer)
        return img.resize((width + 2 * GLOW_PAD, h + 2 * GLOW_PAD), Image.LANCZOS)
    return img.resize((width, h), Image.LANCZOS)


def hand_xml(tag: str, spec, tint: str | None = None, extra: str = "", pad: int = 0) -> str:
    """pad : marge transparente (halo) ajoutée autour de l'image de l'aiguille."""
    name, width, tip, tail = spec
    width = width + 2 * pad
    height = tip + max(tail, 0) + 2 * pad
    # Le point de pivot est le centre du cadran.
    y = C - tip - pad
    pivot_y = (tip + pad) / height
    t = f' tintColor="{tint}"' if tint else ""
    return (
        f'<{tag} resource="{name}" x="{C - width / 2:g}" y="{y:g}" width="{width}" height="{height}" '
        f'pivotX="0.5" pivotY="{pivot_y:.4f}"{t}>{extra}</{tag}>'
    )


# --------------------------------------------------------------------------
# Chiffres 1 à 12 (police Quicksand semi-grasse, licence OFL, voir tools/fonts)
# --------------------------------------------------------------------------
FONTS_DIR = os.path.join(ROOT, "tools", "fonts")
NUMERAL_FONT = os.path.join(FONTS_DIR, "Quicksand-SemiBold.ttf")
NUMERAL_SIZE = 46        # taille de police sur le canevas 450 px
NUMERAL_FRAME = 1.8      # contour métallique autour de chaque chiffre
NUMERAL_OUTER = 196      # rayon max atteint par le contour de chaque chiffre
# Index des heures : blocs d'acier appliqués en relief contre le bord, insert luminescent
INDEX_W, INDEX_L = 13, 20    # largeur, longueur (radiale)
INDEX_R1 = 222               # extrémité extérieure (bord du cadran : 225)
INDEX_FRAME = 3.6            # épaisseur du métal autour de l'insert
TICK_R0, TICK_R1 = 211, 218  # graduations des minutes (entre les index des heures)
TICK_WIDTH = 2.4
NUMERAL_COLOR = LUME  # même matière luminescente que les aiguilles


def hour_indices_layer(scale: int) -> Image.Image:
    """12 index rectangulaires en acier, en relief, collés au bord, avec ombre portée."""
    N = SIZE * scale
    layer = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    # Index dessiné droit (vertical) sur une petite vignette, puis tourné à sa position
    box = 40 * scale
    c = box / 2
    w, l = INDEX_W * scale, INDEX_L * scale
    outer = Image.new("L", (box, box), 0)
    ImageDraw.Draw(outer).rounded_rectangle((c - w / 2, c - l / 2, c + w / 2, c + l / 2), radius=1.5 * scale, fill=255)
    b = int(INDEX_FRAME * scale)
    lume = outer.filter(ImageFilter.MinFilter(2 * b + 1))
    # insert uniquement dans la moitié extérieure (vers le bord) ; moitié intérieure en métal nu
    half = Image.new("L", (box, box), 0)
    ImageDraw.Draw(half).rectangle((0, 0, box, c), fill=255)
    lume = ImageChops.multiply(lume, half)
    piece = metal_framed_lume(lume, b, glow_radius=2.5 * scale, outer=outer)
    r_mid = INDEX_R1 - INDEX_L / 2
    for n in range(12):
        deg = n * 30
        rot = piece.rotate(-deg, resample=Image.BICUBIC)
        # le biseau reste éclairé depuis le haut-gauche quelle que soit l'orientation
        rot_outer = outer.rotate(-deg, resample=Image.BICUBIC)
        k = max(1, b // 2)
        hl = ImageChops.subtract(rot_outer, _shift(rot_outer, k, k))
        light = Image.new("RGBA", rot.size, METAL_LIGHT + (0,))
        light.putalpha(hl.point(lambda v: int(v * 0.55)))
        cx, cy = polar(r_mid, deg)
        x, y = int(cx * scale - c), int(cy * scale - c)
        # ombre portée (relief) décalée vers le bas-droite
        shadow_a = rot_outer.filter(ImageFilter.GaussianBlur(1.6 * scale)).point(lambda v: int(v * 0.85))
        shadow = Image.new("RGBA", rot.size, (0, 0, 0, 0))
        shadow.putalpha(shadow_a)
        layer.alpha_composite(shadow, (x + int(1.6 * scale), y + int(2.2 * scale)))
        layer.alpha_composite(rot, (x, y))
        layer.alpha_composite(light, (x, y))
    return layer


def numerals_image() -> Image.Image:
    """Calque transparent 450 x 450 contenant les chiffres 1 à 12, droits, autour du cadran."""
    scale = 4
    img = Image.new("RGBA", (SIZE * scale, SIZE * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(NUMERAL_FONT, NUMERAL_SIZE * scale)

    # Graduations des minutes (pas aux heures), même matière luminescente
    for i in range(60):
        if i % 5 == 0:
            continue
        x0, y0 = polar(TICK_R0, i * 6)
        x1, y1 = polar(TICK_R1, i * 6)
        w = TICK_WIDTH * scale
        d.line((x0 * scale, y0 * scale, x1 * scale, y1 * scale), fill=NUMERAL_COLOR, width=int(w))
        for px, py in ((x0, y0), (x1, y1)):
            d.ellipse((px * scale - w / 2, py * scale - w / 2, px * scale + w / 2, py * scale + w / 2), fill=NUMERAL_COLOR)

    glyphs = Image.new("L", img.size, 0)
    for n in range(1, 13):
        txt = str(n)
        l, t, r, b = d.textbbox((0, 0), txt, font=font)
        # Masque du chiffre, centré sur sa boîte englobante
        gw, gh = r - l, b - t
        glyph = Image.new("L", (gw + 4, gh + 4), 0)
        ImageDraw.Draw(glyph).text((2 - l, 2 - t), txt, font=font, fill=255)
        ys, xs = np.nonzero(np.asarray(glyph) > 64)
        ox = xs - (gw + 4) / 2
        oy = ys - (gh + 4) / 2
        ux, uy = math.sin(math.radians(n * 30)), -math.cos(math.radians(n * 30))
        # Rayon tel que le point le plus éloigné du chiffre touche exactement NUMERAL_OUTER
        lo, hi = 0.0, NUMERAL_OUTER * scale
        for _ in range(40):
            mid = (lo + hi) / 2
            far = np.sqrt((ox + ux * mid) ** 2 + (oy + uy * mid) ** 2).max()
            lo, hi = (mid, hi) if far < NUMERAL_OUTER * scale else (lo, mid)
        cx = C * scale + ux * lo
        cy = C * scale + uy * lo
        ImageDraw.Draw(glyphs).text(
            (cx - (gw + 4) / 2 + 2 - l, cy - (gh + 4) / 2 + 2 - t), txt, font=font, fill=255
        )
    # Graduations : luminescent simple ; chiffres : sertis de métal sombre
    img = add_glow(img, radius=4 * scale)
    img.alpha_composite(metal_framed_lume(glyphs, int(NUMERAL_FRAME * scale), glow_radius=4 * scale))
    img.alpha_composite(hour_indices_layer(scale))
    return img.resize((SIZE, SIZE), Image.LANCZOS)


# --------------------------------------------------------------------------
# Inscriptions du cadran : monogramme doré « M.D. » + « 1986 » en haut,
# « CHRONOMÈTRE / AUTOMATIQUE » en bas
# --------------------------------------------------------------------------
MONOGRAM_TEXT, MONOGRAM_FONT, MONOGRAM_SIZE, MONOGRAM_Y = "M.D.", "GreatVibes-Regular.ttf", 44, 118
YEAR_TEXT, YEAR_FONT, YEAR_SIZE, YEAR_Y = "1986", "Saira-BoldItalic.ttf", 20, 158
LOWER_LINES = ["CHRONOMÈTRE", "AUTOMATIQUE"]
LOWER_FONT, LOWER_SIZE, LOWER_Y, LOWER_GAP = "Michroma-Regular.ttf", 12.5, 296, 19
TEXT_RGB = (184, 182, 176)          # blanc tamisé, comme le guichet
GOLD_STOPS = [(0.0, (250, 226, 160)), (0.45, (214, 168, 88)), (1.0, (128, 86, 32))]
GOLD_LIGHT, GOLD_DARK = (255, 240, 196), (78, 50, 14)


PLATE_RGB = (17, 17, 19)            # métal noir mat
PLATE_PAD_X, PLATE_PAD_Y = 25, 6    # marges autour du texte (place pour les vis)
SCREW_R = 4.3


def plate_layer(N, scale, box, screw_angles=(35, -20)):
    """Plaque de métal noir mat vissée au cadran par deux vis dorées."""
    x0, y0, x1, y1 = [v * scale for v in box]
    rad = 3 * scale
    layer = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    mask = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mask).rounded_rectangle((x0, y0, x1, y1), rad, fill=255)
    # ombre portée sur le cadran
    sh = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    sh.putalpha(mask.filter(ImageFilter.GaussianBlur(1.6 * scale)).point(lambda v: int(v * 0.95)))
    layer.alpha_composite(sh, (int(1.0 * scale), int(1.6 * scale)))
    # corps mat : léger dégradé vertical + grain fin
    body = _vertical_gradient((N, N), int(y0), int(y1),
                              [(0.0, (26, 26, 29)), (0.5, PLATE_RGB), (1.0, (12, 12, 14))]).convert("RGBA")
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 3.0, (N, N)).astype(np.int16)
    arr = np.asarray(body).astype(np.int16)
    arr[..., :3] = np.clip(arr[..., :3] + noise[..., None], 0, 255)
    body = Image.fromarray(arr.astype(np.uint8), "RGBA")
    body.putalpha(mask)
    layer.alpha_composite(body)
    # biseau : arête claire en haut, sombre en bas
    k = int(1.0 * scale)
    for color, m, f in (
        ((92, 94, 100), ImageChops.subtract(mask, _shift(mask, k, k)), 0.75),
        ((0, 0, 0), ImageChops.subtract(mask, _shift(mask, -k, -k)), 0.9),
    ):
        edge = Image.new("RGBA", (N, N), color + (0,))
        edge.putalpha(m.point(lambda v, f=f: int(v * f)))
        layer.alpha_composite(edge)
    # vis dorées aux extrémités latérales
    cy = (y0 + y1) / 2
    r = SCREW_R * scale
    for cx, ang in ((x0 + 10.5 * scale, screw_angles[0]), (x1 - 10.5 * scale, screw_angles[1])):
        sm = Image.new("L", (N, N), 0)
        ImageDraw.Draw(sm).ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
        ssh = Image.new("RGBA", (N, N), (0, 0, 0, 0))
        ssh.putalpha(sm.filter(ImageFilter.GaussianBlur(0.8 * scale)))
        layer.alpha_composite(ssh, (int(0.6 * scale), int(0.9 * scale)))
        g = _vertical_gradient((N, N), int(cy - r), int(cy + r), GOLD_STOPS).convert("RGBA")
        g.putalpha(sm)
        layer.alpha_composite(g)
        hi = Image.new("RGBA", (N, N), GOLD_LIGHT + (0,))
        hi.putalpha(ImageChops.subtract(sm, _shift(sm, int(0.7 * scale), int(0.7 * scale))).point(lambda v: int(v * 0.8)))
        layer.alpha_composite(hi)
        d = ImageDraw.Draw(layer)
        a = math.radians(ang)
        dx, dy = math.cos(a) * r * 0.82, math.sin(a) * r * 0.82
        d.line((cx - dx, cy - dy, cx + dx, cy + dy), fill=(70, 44, 12, 255), width=int(0.9 * scale))
    return layer


def _text_mask(size_px: int, text: str, font: ImageFont.FreeTypeFont, cx: float, cy: float) -> Image.Image:
    m = Image.new("L", (size_px, size_px), 0)
    d = ImageDraw.Draw(m)
    l, t, r, b = d.textbbox((0, 0), text, font=font)
    d.text((cx - (l + r) / 2, cy - (t + b) / 2), text, font=font, fill=255)
    return m


def _vertical_gradient(size, y0, y1, stops):
    """Image RGB : dégradé vertical entre y0 et y1 selon une liste (position, couleur)."""
    w, h = size
    col = Image.new("RGB", (1, h))
    px = col.load()
    for y in range(h):
        t = min(1.0, max(0.0, (y - y0) / max(1, y1 - y0)))
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if p0 <= t <= p1:
                u = (t - p0) / (p1 - p0)
                px[0, y] = tuple(int(c0[k] + (c1[k] - c0[k]) * u) for k in range(3))
                break
    return col.resize((w, h))


def dial_text_image() -> Image.Image:
    scale = 4
    N = SIZE * scale
    fonts = lambda name, sz: ImageFont.truetype(os.path.join(FONTS_DIR, name), int(sz * scale))
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))

    # Monogramme doré appliqué (relief) : ombre portée, dégradé or, biseau
    mono = _text_mask(N, MONOGRAM_TEXT, fonts(MONOGRAM_FONT, MONOGRAM_SIZE), C * scale, MONOGRAM_Y * scale)
    mono = _dilate(mono, 1)  # trait légèrement épaissi pour rester lisible sur la montre
    bbox = mono.getbbox()
    shadow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    shadow.putalpha(mono.filter(ImageFilter.GaussianBlur(1.4 * scale)).point(lambda v: int(v * 0.9)))
    img.alpha_composite(shadow, (int(1.2 * scale), int(1.8 * scale)))
    gold = _vertical_gradient((N, N), bbox[1], bbox[3], GOLD_STOPS).convert("RGBA")
    gold.putalpha(mono)
    img.alpha_composite(gold)
    k = 2
    for color, m in (
        (GOLD_LIGHT, ImageChops.subtract(mono, _shift(mono, k, k)).point(lambda v: int(v * 0.8))),
        (GOLD_DARK, ImageChops.subtract(mono, _shift(mono, -k, -k)).point(lambda v: int(v * 0.8))),
    ):
        layer = Image.new("RGBA", (N, N), color + (0,))
        layer.putalpha(m)
        img.alpha_composite(layer)

    # Textes imprimés (blanc tamisé)
    def printed(text, font_name, size, y, tracking=0.0):
        font = fonts(font_name, size)
        d = ImageDraw.Draw(img)
        if tracking:
            widths = [d.textlength(ch, font=font) for ch in text]
            total = sum(widths) + tracking * scale * (len(text) - 1)
            x = C * scale - total / 2
            l, t, r, b = d.textbbox((0, 0), "H", font=font)
            for ch, w in zip(text, widths):
                d.text((x, y * scale - (t + b) / 2), ch, font=font, fill=TEXT_RGB + (255,))
                x += w + tracking * scale
        else:
            l, t, r, b = d.textbbox((0, 0), text, font=font)
            d.text((C * scale - (l + r) / 2, y * scale - (t + b) / 2), text, font=font, fill=TEXT_RGB + (255,))

    # Plaques vissées sous « 1986 » et « CHRONOMÈTRE AUTOMATIQUE »
    d0 = ImageDraw.Draw(img)
    yf = fonts(YEAR_FONT, YEAR_SIZE)
    l, t, r, b = d0.textbbox((0, 0), YEAR_TEXT, font=yf)
    yw, yh = (r - l) / scale, (b - t) / scale
    img.alpha_composite(plate_layer(N, scale, (C - yw / 2 - PLATE_PAD_X, YEAR_Y - yh / 2 - PLATE_PAD_Y,
                                               C + yw / 2 + PLATE_PAD_X, YEAR_Y + yh / 2 + PLATE_PAD_Y), (40, -25)))
    lf = fonts(LOWER_FONT, LOWER_SIZE)
    lw = max(sum(d0.textlength(ch, font=lf) for ch in line) + 0.6 * scale * (len(line) - 1)
             for line in LOWER_LINES) / scale
    l, t, r, b = d0.textbbox((0, 0), "H", font=lf)
    lh = (b - t) / scale
    ly0 = LOWER_Y - lh / 2 - PLATE_PAD_Y - 1
    ly1 = LOWER_Y + (len(LOWER_LINES) - 1) * LOWER_GAP + lh / 2 + PLATE_PAD_Y + 1
    img.alpha_composite(plate_layer(N, scale, (C - lw / 2 - PLATE_PAD_X, ly0, C + lw / 2 + PLATE_PAD_X, ly1), (-30, 55)))

    printed(YEAR_TEXT, YEAR_FONT, YEAR_SIZE, YEAR_Y)
    for i, line in enumerate(LOWER_LINES):
        printed(line, LOWER_FONT, LOWER_SIZE, LOWER_Y + i * LOWER_GAP, tracking=0.6)
    return img.resize((SIZE, SIZE), Image.LANCZOS)


def dial_text_xml() -> str:
    return f"""
    <!-- Inscriptions : monogramme M.D., 1986, CHRONOMÈTRE AUTOMATIQUE -->
    <PartImage name="dial_text" x="0" y="0" width="{SIZE}" height="{SIZE}">
      <Image resource="dial_text"/>
      <Variant mode="AMBIENT" target="alpha" value="110"/>
    </PartImage>"""


def numerals_xml() -> str:
    return f"""
    <!-- Chiffres 1 à 12 et graduations des minutes, luminescents -->
    <PartImage name="numerals" x="0" y="0" width="{SIZE}" height="{SIZE}">
      <Image resource="numerals"/>
      <Variant mode="AMBIENT" target="alpha" value="170"/>
    </PartImage>"""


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
          <Variant mode="AMBIENT" target="alpha" value="0"/>
        </Group>
      </ListOption>""")
    return "    <!-- Fond (personnalisable) -->\n    <ListConfiguration id=\"background\">\n" + "\n".join(opts) + "\n    </ListConfiguration>"


# --------------------------------------------------------------------------
# Guichet de date à 3 heures : « SAM 5 » (jour en français, 3 lettres)
# --------------------------------------------------------------------------
# [DAY_OF_WEEK] : 1 = dimanche ... 7 = samedi (spécification WFF)
DAYS_FR = ["DIM", "LUN", "MAR", "MER", "JEU", "VEN", "SAM"]
WIN_W, WIN_H = 92, 34          # ouverture du guichet
WIN_CX, WIN_CY = 336, C        # centre : collé au chiffre 3 (son halo commence à x = 398)
WIN_FRAME = 4                  # épaisseur du cadre en acier
WIN_X, WIN_Y = int(WIN_CX - WIN_W / 2), int(WIN_CY - WIN_H / 2)
# Deux ouvertures séparées par un pont d'acier : jour (gauche) et date (droite)
DAY_AP_W, WIN_DIVIDER = 52, 4
DATE_AP_W = WIN_W - DAY_AP_W - WIN_DIVIDER
DAY_AP_X, DATE_AP_X = WIN_X, WIN_X + DAY_AP_W + WIN_DIVIDER
WIN_MARGIN = 6                 # marge de l'image pour l'ombre portée
DISC_FONT = "LibreBodoni-Bold.ttf"
DISC_TEXT_RGB = (176, 173, 165)  # blanc « assombri par l'obscurité »
DAY_SIZE, DATE_SIZE = 21, 23  # impression blanc cassé, tamisée par l'ombre du cadran


# Un guichet = (x, y, largeur, hauteur, [(x_ouverture, largeur_ouverture), ...])
DATE_WIN = (WIN_X, WIN_Y, WIN_W, WIN_H, [(DAY_AP_X, DAY_AP_W), (DATE_AP_X, DATE_AP_W)])


def _window_canvas(win=DATE_WIN):
    """Origine et taille (px canevas) de l'image du guichet, marge comprise."""
    wx, wy, ww, wh, _ = win
    x0 = wx - WIN_FRAME - WIN_MARGIN
    y0 = wy - WIN_FRAME - WIN_MARGIN
    return x0, y0, ww + 2 * (WIN_FRAME + WIN_MARGIN), wh + 2 * (WIN_FRAME + WIN_MARGIN)


def _window_masks(scale, win=DATE_WIN):
    wx, wy, ww, wh, apertures = win
    x0, y0, w, h = _window_canvas(win)
    S = scale
    frame = Image.new("L", (w * S, h * S), 0)
    fx = (wx - WIN_FRAME - x0) * S
    fy = (wy - WIN_FRAME - y0) * S
    ImageDraw.Draw(frame).rounded_rectangle(
        (fx, fy, fx + (ww + 2 * WIN_FRAME) * S, fy + (wh + 2 * WIN_FRAME) * S), radius=5 * S, fill=255)
    aps = Image.new("L", frame.size, 0)
    ad = ImageDraw.Draw(aps)
    for ax, aw in apertures:
        ad.rounded_rectangle(((ax - x0) * S, (wy - y0) * S, (ax - x0 + aw) * S, (wy - y0 + wh) * S),
                             radius=2.5 * S, fill=255)
    return frame, aps


def date_window_base_image(win=DATE_WIN) -> Image.Image:
    """Cadre d'acier sombre à deux ouvertures, biseauté, posé en relief, disque noir dessous."""
    S = 4
    frame, aps = _window_masks(S, win)
    W, H = frame.size
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # ombre portée du cadre sur le cadran
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh.putalpha(frame.filter(ImageFilter.GaussianBlur(1.8 * S)).point(lambda v: int(v * 0.9)))
    img.alpha_composite(sh, (int(1.2 * S), int(2 * S)))
    # disque de date (noir mat, très légèrement plus clair au centre)
    disc = Image.new("RGBA", (W, H), (4, 4, 5, 255))
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse((W * 0.15, H * 0.1, W * 0.85, H * 0.9), fill=255)
    lift = Image.new("RGBA", (W, H), (16, 16, 17, 0))
    lift.putalpha(glow.filter(ImageFilter.GaussianBlur(10 * S)))
    disc.alpha_composite(lift)
    disc.putalpha(aps)
    img.alpha_composite(disc)
    # acier : dégradé vertical + biseaux extérieurs et chanfreins intérieurs
    metal_mask = ImageChops.subtract(frame, aps)
    steel = _vertical_gradient((W, H), 0, H, [(0.0, (112, 118, 125)), (0.5, (48, 51, 56)), (1.0, (22, 24, 27))])
    steel = steel.convert("RGBA")
    steel.putalpha(metal_mask)
    img.alpha_composite(steel)
    k = int(1.2 * S)
    bands = [
        # arête extérieure : éclairée en haut-gauche, sombre en bas-droite
        ((150, 156, 163), ImageChops.subtract(frame, _shift(frame, k, k)), 0.75),
        ((10, 11, 12), ImageChops.subtract(frame, _shift(frame, -k, -k)), 0.8),
        # chanfrein intérieur : la lèvre basse des ouvertures accroche la lumière
        ((138, 144, 151), ImageChops.multiply(metal_mask, ImageChops.subtract(_shift(aps, 0, -k), aps)), 0.8),
        ((8, 9, 10), ImageChops.multiply(metal_mask, ImageChops.subtract(_shift(aps, 0, k), aps)), 0.9),
    ]
    for color, m, a in bands:
        layer = Image.new("RGBA", (W, H), color + (0,))
        layer.putalpha(m.point(lambda v, a=a: int(v * a)))
        img.alpha_composite(layer)
    return img.resize((W // S, H // S), Image.LANCZOS)


def date_window_glass_image(win=DATE_WIN) -> Image.Image:
    """Par-dessus l'impression : ombre du cadran sur le disque (profondeur) et reflet du verre."""
    S = 4
    frame, aps = _window_masks(S, win)
    W, H = frame.size
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # ombre intérieure : le disque est en retrait sous le cadran (forte en haut, légère sur les côtés)
    inner = ImageChops.subtract(aps, _shift(aps, 0, int(5 * S)))
    inner = inner.filter(ImageFilter.GaussianBlur(2.2 * S))
    sides = ImageChops.subtract(aps, ImageChops.multiply(_shift(aps, int(2 * S), 0), _shift(aps, -int(2 * S), 0)))
    sides = sides.filter(ImageFilter.GaussianBlur(1.5 * S)).point(lambda v: int(v * 0.6))
    shade = ImageChops.multiply(ImageChops.lighter(inner, sides), aps)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    layer.putalpha(shade.point(lambda v: int(min(255, v * 1.1))))
    img.alpha_composite(layer)
    # reflet du verre : bande diagonale très légère
    refl = Image.new("L", (W, H), 0)
    ImageDraw.Draw(refl).polygon([(W * 0.18, 0), (W * 0.40, 0), (W * 0.22, H), (0, H)], fill=26)
    refl = ImageChops.multiply(refl.filter(ImageFilter.GaussianBlur(3 * S)), aps)
    shine = Image.new("RGBA", (W, H), (255, 255, 255, 0))
    shine.putalpha(refl)
    img.alpha_composite(shine)
    return img.resize((W // S, H // S), Image.LANCZOS)


def disc_print_image(text: str, width: int, size: float) -> Image.Image:
    """Impression du disque (jour ou date) : Bodoni, blanc cassé, légèrement adoucie."""
    S = 4
    img = Image.new("RGBA", (width * S, WIN_H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(os.path.join(FONTS_DIR, DISC_FONT), int(size * S))
    l, t, r, b = d.textbbox((0, 0), text, font=font)
    d.text((width * S / 2 - (l + r) / 2, WIN_H * S / 2 - (t + b) / 2 + 0.5 * S), text, font=font,
           fill=DISC_TEXT_RGB + (255,))
    img = img.filter(ImageFilter.GaussianBlur(0.25 * S))  # encre sur disque, pas de netteté « écran »
    return img.resize((width, WIN_H), Image.LANCZOS)


def date_window_xml() -> str:
    x0, y0, w, h = _window_canvas()
    day_ex = "\n".join(
        f'          <Expression name="dow{i}"><![CDATA[[DAY_OF_WEEK] == {i}]]></Expression>' for i in range(1, 8))
    date_ex = "\n".join(
        f'          <Expression name="d{n}"><![CDATA[[DAY] == {n}]]></Expression>' for n in range(1, 32))
    days = "\n".join(
        f"""        <Compare expression="dow{i}">
          <Group name="day_g{i}" x="0" y="0" width="{SIZE}" height="{SIZE}">
            <PartImage name="day_{i}" x="{DAY_AP_X}" y="{WIN_Y}" width="{DAY_AP_W}" height="{WIN_H}">
              <Image resource="disc_day_{i}"/>
            </PartImage>
          </Group>
        </Compare>""" for i in range(1, 8))
    dates = "\n".join(
        f"""        <Compare expression="d{n}">
          <Group name="date_g{n}" x="0" y="0" width="{SIZE}" height="{SIZE}">
            <PartImage name="date_{n}" x="{DATE_AP_X}" y="{WIN_Y}" width="{DATE_AP_W}" height="{WIN_H}">
              <Image resource="disc_date_{n}"/>
            </PartImage>
          </Group>
        </Compare>""" for n in range(1, 32))
    return f"""
    <!-- Guichet jour + date à 3 heures : cadre acier à deux ouvertures, disque imprimé -->
    <Group name="date_window" x="0" y="0" width="{SIZE}" height="{SIZE}">
      <PartImage name="date_window_base" x="{x0}" y="{y0}" width="{w}" height="{h}">
        <Image resource="date_window"/>
      </PartImage>
      <Condition>
        <Expressions>
{day_ex}
        </Expressions>
{days}
      </Condition>
      <Condition>
        <Expressions>
{date_ex}
        </Expressions>
{dates}
      </Condition>
      <PartImage name="date_window_glass" x="{x0}" y="{y0}" width="{w}" height="{h}">
        <Image resource="date_glass"/>
      </PartImage>
      <Variant mode="AMBIENT" target="alpha" value="190"/>
    </Group>"""


# --------------------------------------------------------------------------
# Guichet météo à 9 heures (symétrique du guichet de date) : icône | température
# Données WFF version 2 : [WEATHER.CONDITION], [WEATHER.IS_DAY], [WEATHER.TEMPERATURE]
# --------------------------------------------------------------------------
WX_ICON_W, WX_TEMP_W = 34, 46          # ouverture icône (carrée) | ouverture température
WX_W = WX_ICON_W + WIN_DIVIDER + WX_TEMP_W
WX_X = int(SIZE - WIN_CX - WX_W / 2)  # centré en miroir du guichet de date
WX_Y = WIN_Y
WX_ICON_X, WX_TEMP_X = WX_X, WX_X + WX_ICON_W + WIN_DIVIDER
WEATHER_WIN = (WX_X, WX_Y, WX_W, WIN_H, [(WX_ICON_X, WX_ICON_W), (WX_TEMP_X, WX_TEMP_W)])
TEMP_SIZE = 21
TEMP_CHARS = {"minus": "-", "deg": "°", "dash": "–"} | {f"d{i}": str(i) for i in range(10)}

# Code WFF -> (nom d'icône de jour, nom d'icône de nuit)
WX_CONDITIONS = {
    0: ("unknown", "unknown"), 1: ("sun", "moon"), 2: ("cloud", "cloud"), 3: ("fog", "fog"),
    4: ("heavy_rain", "heavy_rain"), 5: ("heavy_snow", "heavy_snow"), 6: ("rain", "rain"),
    7: ("snow", "snow"), 8: ("sun", "moon"), 9: ("storm", "storm"), 10: ("sleet", "sleet"),
    11: ("light_snow", "light_snow"), 12: ("light_rain", "light_rain"), 13: ("mist", "mist"),
    14: ("partly", "partly_night"), 15: ("wind", "wind"),
}


def weather_icon_image(kind: str) -> Image.Image:
    """Pictogramme météo blanc tamisé sur transparent, imprimé comme sur un disque."""
    S = 8
    W = WX_ICON_W * S
    H = WIN_H * S
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    cx, cy = W / 2, H / 2
    u = S  # 1 px du canevas
    lw = int(2.0 * u)

    def sun(x, y, r, rays=True):
        d.ellipse((x - r, y - r, x + r, y + r), fill=255)
        if rays:
            for k in range(8):
                a = math.radians(k * 45)
                r0, r1 = r + 2.5 * u, r + 5.5 * u
                d.line((x + r0 * math.cos(a), y + r0 * math.sin(a), x + r1 * math.cos(a), y + r1 * math.sin(a)),
                       fill=255, width=lw)

    def moon(x, y, r):
        d.ellipse((x - r, y - r, x + r, y + r), fill=255)
        o = r * 0.55
        d.ellipse((x - r + o, y - r - o * 0.35, x + r + o, y + r - o * 0.35), fill=0)

    def cloud(x, y, w, fill=255):
        # x, y : centre de la base du nuage ; w : largeur
        h = w * 0.36
        d.rounded_rectangle((x - w / 2, y - h, x + w / 2, y), radius=h / 2, fill=fill)
        d.ellipse((x - w * 0.30, y - h * 1.75, x + w * 0.10, y - h * 0.15), fill=fill)
        d.ellipse((x - w * 0.02, y - h * 2.25, x + w * 0.36, y - h * 0.35), fill=fill)

    def drops(n, x0, y0, length, spacing):
        for i in range(n):
            x = x0 + i * spacing
            d.line((x, y0, x - 2 * u, y0 + length), fill=255, width=lw)

    def flakes(n, x0, y0, spacing, r=1.6):
        for i in range(n):
            x = x0 + i * spacing
            d.ellipse((x - r * u, y0 - r * u, x + r * u, y0 + r * u), fill=255)

    if kind == "sun":
        sun(cx, cy, 5.5 * u)
    elif kind == "moon":
        moon(cx, cy, 8 * u)
    elif kind in ("cloud",):
        cloud(cx, cy + 6 * u, 22 * u)
    elif kind in ("partly", "partly_night"):
        if kind == "partly":
            sun(cx + 4 * u, cy - 4 * u, 4.2 * u)
        else:
            moon(cx + 4 * u, cy - 4 * u, 6 * u)
        # nuage détouré par un liseré noir pour passer devant
        cloud(cx - 2 * u, cy + 8 * u, 21 * u + 3 * u, fill=0)
        cloud(cx - 2 * u, cy + 7 * u, 20 * u)
    elif kind in ("rain", "light_rain", "heavy_rain", "storm", "sleet"):
        cloud(cx, cy + 1 * u, 22 * u)
        if kind == "light_rain":
            drops(2, cx - 3 * u, cy + 4 * u, 5 * u, 7 * u)
        elif kind == "heavy_rain":
            drops(4, cx - 8 * u, cy + 4 * u, 8 * u, 5.5 * u)
        elif kind == "rain":
            drops(3, cx - 6 * u, cy + 4 * u, 7 * u, 6 * u)
        elif kind == "sleet":
            drops(2, cx - 5 * u, cy + 4 * u, 6 * u, 10 * u)
            flakes(1, cx, cy + 9 * u, 0)
        else:  # orage
            d.polygon([(cx + 1 * u, cy + 3 * u), (cx - 4 * u, cy + 10 * u), (cx - 0.5 * u, cy + 10 * u),
                       (cx - 3 * u, cy + 16 * u), (cx + 4.5 * u, cy + 7.5 * u), (cx + 1 * u, cy + 7.5 * u),
                       (cx + 3.5 * u, cy + 3 * u)], fill=255)
    elif kind in ("snow", "light_snow", "heavy_snow"):
        cloud(cx, cy + 1 * u, 22 * u)
        if kind == "light_snow":
            flakes(2, cx - 4 * u, cy + 7 * u, 8 * u)
        elif kind == "heavy_snow":
            flakes(4, cx - 8.5 * u, cy + 6 * u, 5.7 * u)
            flakes(3, cx - 6 * u, cy + 11 * u, 5.7 * u)
        else:
            flakes(3, cx - 6 * u, cy + 7 * u, 6 * u)
            flakes(2, cx - 3 * u, cy + 11.5 * u, 6 * u)
    elif kind in ("fog", "mist"):
        rows = 4 if kind == "fog" else 3
        for i in range(rows):
            y = cy - 6 * u + i * 4.5 * u
            off = (i % 2) * 3 * u
            d.line((cx - 10 * u + off, y, cx + 10 * u - (3 * u - off), y), fill=255, width=lw)
    elif kind == "wind":
        for i, (y, l) in enumerate(((cy - 5 * u, 16), (cy, 20), (cy + 5 * u, 13))):
            x0 = cx - 10 * u
            d.line((x0, y, x0 + l * u, y), fill=255, width=lw)
            d.arc((x0 + l * u - 3 * u, y - 6 * u, x0 + l * u + 3 * u, y), -90, 120, fill=255, width=lw)
    else:  # inconnu : petit tiret
        d.line((cx - 5 * u, cy, cx + 5 * u, cy), fill=255, width=lw)

    alpha = img.filter(ImageFilter.GaussianBlur(0.25 * S)).resize((WX_ICON_W, WIN_H), Image.LANCZOS)
    out = Image.new("RGBA", alpha.size, DISC_TEXT_RGB + (0,))
    out.putalpha(alpha)
    return out


def _temp_metrics():
    font = ImageFont.truetype(os.path.join(FONTS_DIR, DISC_FONT), TEMP_SIZE)
    dw = max(font.getlength(str(i)) for i in range(10))
    return {"digit": math.ceil(dw), "minus": math.ceil(font.getlength("-")) + 1,
            "deg": math.ceil(font.getlength("°")) + 1, "dash": math.ceil(font.getlength("–")) + 2}


def temp_char_image(key: str) -> Image.Image:
    m = _temp_metrics()
    width = m["digit"] if key.startswith("d") and key != "dash" and key != "deg" else m[key]
    return disc_print_image(TEMP_CHARS[key], width, TEMP_SIZE)


def weather_xml() -> str:
    x0, y0, w, h = _window_canvas(WEATHER_WIN)
    T = "[WEATHER.TEMPERATURE]"
    m = _temp_metrics()
    # -- icône
    icon_ex, icon_cmp = [], []
    for code, (day, night) in WX_CONDITIONS.items():
        for name, icon, cond in ((f"wn{code}", night, f"[WEATHER.CONDITION] == {code} &amp;&amp; ![WEATHER.IS_DAY]"),
                                 (f"wd{code}", day, f"[WEATHER.CONDITION] == {code}")):
            if name.startswith("wn") and day == night:
                continue
            icon_ex.append(f'          <Expression name="{name}"><![CDATA[{cond.replace("&amp;", "&")}]]></Expression>')
            icon_cmp.append(f"""        <Compare expression="{name}">
          <Group name="wx_{name}" x="0" y="0" width="{SIZE}" height="{SIZE}">
            <PartImage name="wx_icon_{name}" x="{WX_ICON_X}" y="{WX_Y}" width="{WX_ICON_W}" height="{WIN_H}">
              <Image resource="wx_{icon}"/>
            </PartImage>
          </Group>
        </Compare>""")
    icon_default = f"""        <Default>
          <Group name="wx_none" x="0" y="0" width="{SIZE}" height="{SIZE}">
            <PartImage name="wx_icon_none" x="{WX_ICON_X}" y="{WX_Y}" width="{WX_ICON_W}" height="{WIN_H}">
              <Image resource="wx_unknown"/>
            </PartImage>
          </Group>
        </Default>"""

    # -- température : mise en page selon le signe et le nombre de chiffres
    def char(key, x, name):
        width = m["digit"] if key.startswith("d") and key not in ("deg", "dash") else m[key]
        return (f'<PartImage name="{name}" x="{x}" y="{WX_Y}" width="{width}" height="{WIN_H}">'
                f'<Image resource="temp_{key}"/></PartImage>')

    def digit(expr, x, name):
        exprs = "\n".join(
            f'              <Expression name="{name}_{i}"><![CDATA[{expr} == {i}]]></Expression>' for i in range(10))
        cmps = "\n".join(
            f"""            <Compare expression="{name}_{i}"><Group name="{name}_g{i}" x="0" y="0" width="{SIZE}" height="{SIZE}">
              {char(f"d{i}", x, f"{name}_i{i}")}
            </Group></Compare>""" for i in range(10))
        return f"""          <Condition>
            <Expressions>
{exprs}
            </Expressions>
{cmps}
          </Condition>"""

    units = f"(abs({T}) % 10)"
    tens = f"(floor(abs({T}) / 10) % 10)"
    hundreds = f"(floor(abs({T}) / 100) % 10)"
    layouts = [
        ("t_m2", f"{T} &lt;= -10", ["minus", tens, units]),
        ("t_m1", f"{T} &lt; 0", ["minus", units]),
        ("t_p3", f"{T} &gt;= 100", [hundreds, tens, units]),
        ("t_p2", f"{T} &gt;= 10", [tens, units]),
        ("t_p1", f"{T} &gt;= 0", [units]),
    ]
    lay_ex, lay_cmp = [], []
    for name, cond, parts in layouts:
        widths = [m["minus"] if p == "minus" else m["digit"] for p in parts] + [m["deg"]]
        x = int(round(WX_TEMP_X + (WX_TEMP_W - sum(widths)) / 2))
        body = []
        for i, (part, wdt) in enumerate(zip(parts, widths)):
            if part == "minus":
                body.append("          " + char("minus", x, f"{name}_minus"))
            else:
                body.append(digit(part, x, f"{name}_p{i}"))
            x += wdt
        body.append("          " + char("deg", x, f"{name}_deg"))
        raw = cond.replace("&lt;", "<").replace("&gt;", ">")
        lay_ex.append(f'          <Expression name="{name}"><![CDATA[[WEATHER.IS_AVAILABLE] && {raw}]]></Expression>')
        lay_cmp.append(f"""        <Compare expression="{name}">
          <Group name="{name}_g" x="0" y="0" width="{SIZE}" height="{SIZE}">
{chr(10).join(body)}
          </Group>
        </Compare>""")
    dash_x = int(round(WX_TEMP_X + (WX_TEMP_W - 2 * m["dash"]) / 2))
    temp_default = f"""        <Default>
          <Group name="t_na" x="0" y="0" width="{SIZE}" height="{SIZE}">
            {char("dash", dash_x, "t_na_1")}
            {char("dash", dash_x + m["dash"], "t_na_2")}
          </Group>
        </Default>"""
    nl = "\n"
    return f"""
    <!-- Guichet météo à 9 heures : icône | température (données météo de la montre) -->
    <Group name="weather_window" x="0" y="0" width="{SIZE}" height="{SIZE}">
      <PartImage name="weather_window_base" x="{x0}" y="{y0}" width="{w}" height="{h}">
        <Image resource="weather_window"/>
      </PartImage>
      <Condition>
        <Expressions>
          <Expression name="wx_ok"><![CDATA[[WEATHER.IS_AVAILABLE]]]></Expression>
        </Expressions>
        <Compare expression="wx_ok">
          <Group name="wx_icons" x="0" y="0" width="{SIZE}" height="{SIZE}">
            <Condition>
              <Expressions>
{nl.join(icon_ex)}
              </Expressions>
{nl.join(icon_cmp)}
{icon_default}
            </Condition>
          </Group>
        </Compare>
{icon_default.replace("wx_none", "wx_off").replace("wx_icon_none", "wx_icon_off")}
      </Condition>
      <Condition>
        <Expressions>
{nl.join(lay_ex)}
        </Expressions>
{nl.join(lay_cmp)}
{temp_default}
      </Condition>
      <PartImage name="weather_window_glass" x="{x0}" y="{y0}" width="{w}" height="{h}">
        <Image resource="weather_glass"/>
      </PartImage>
      <Variant mode="AMBIENT" target="alpha" value="190"/>
    </Group>"""


def hands_xml() -> str:
    ambient = '<Variant mode="AMBIENT" target="alpha" value="210"/>'
    return f"""
    <!-- Aiguilles des heures et des minutes, luminescentes -->
    <AnalogClock x="0" y="0" width="{SIZE}" height="{SIZE}">
      {hand_xml("HourHand", HOUR, extra=ambient, pad=GLOW_PAD)}
      {hand_xml("MinuteHand", MINUTE, extra=ambient, pad=GLOW_PAD)}
    </AnalogClock>
    <!-- Trotteuse (désactivable) -->
    <BooleanConfiguration id="showSeconds">
      <BooleanOption id="TRUE">
        <AnalogClock x="0" y="0" width="{SIZE}" height="{SIZE}">
          {hand_xml("SecondHand", SECOND, pad=GLOW_PAD)}
          <Variant mode="AMBIENT" target="alpha" value="0"/>
        </AnalogClock>
      </BooleanOption>
    </BooleanConfiguration>
    <!-- Axe central -->
    <PartDraw name="center_cap" x="0" y="0" width="{SIZE}" height="{SIZE}">
      <Ellipse x="{C - 7:g}" y="{C - 7:g}" width="14" height="14"><Fill color="#FF2E3136"/><Stroke color="#FF5A5F66" thickness="1.5"/></Ellipse>
      <Ellipse x="{C - 2.5:g}" y="{C - 2.5:g}" width="5" height="5"><Fill color="#FF0A0A0B"/></Ellipse>
    </PartDraw>"""


def user_configs_xml() -> str:
    bgs = "\n".join(f'      <ListOption id="{bid}" displayName="{key}"/>' for bid, key, *_ in BACKGROUNDS)
    return f"""  <UserConfigurations>
    <ListConfiguration id="background" displayName="config_background" defaultValue="3">
{bgs}
    </ListConfiguration>
    <BooleanConfiguration id="showSeconds" displayName="config_seconds" defaultValue="TRUE"/>
  </UserConfigurations>"""


def watchface_xml() -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!-- Fichier généré par tools/generate_watchface.py : modifiez le script plutôt que ce fichier. -->
<WatchFace width="{SIZE}" height="{SIZE}" clipShape="CIRCLE">
  <Metadata key="CLOCK_TYPE" value="ANALOG"/>
  <Metadata key="PREVIEW_TIME" value="10:08:32"/>
{user_configs_xml()}
  <Scene backgroundColor="#FF000000">
{background_xml()}
{dial_text_xml()}
{numerals_xml()}
{date_window_xml()}
{weather_xml()}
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


def render_preview(bg=BACKGROUNDS[0], out_size=450) -> Image.Image:
    S = 4
    N = SIZE * S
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


    img.alpha_composite(DIAL_TEXT.resize((N, N), Image.LANCZOS))
    img.alpha_composite(numerals_image().resize((N, N), Image.LANCZOS))

    # guichet de date (samedi 5)
    x0, y0, w, h = _window_canvas()
    win = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    win.alpha_composite(WINDOW_BASE)
    win.alpha_composite(disc_print_image("SAM", DAY_AP_W, DAY_SIZE), (DAY_AP_X - x0, WIN_Y - y0))
    win.alpha_composite(disc_print_image("5", DATE_AP_W, DATE_SIZE), (DATE_AP_X - x0, WIN_Y - y0))
    win.alpha_composite(WINDOW_GLASS)
    img.alpha_composite(win.resize((w * S, h * S), Image.LANCZOS), (x0 * S, y0 * S))
    # guichet météo (partiellement nuageux, 12°)
    x0, y0, w, h = _window_canvas(WEATHER_WIN)
    win = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    win.alpha_composite(date_window_base_image(WEATHER_WIN))
    win.alpha_composite(weather_icon_image("partly"), (WX_ICON_X - x0, WX_Y - y0))
    m = _temp_metrics()
    widths = [m["digit"], m["digit"], m["deg"]]
    tx = int(round(WX_TEMP_X + (WX_TEMP_W - sum(widths)) / 2))
    for key, wdt in zip(("d1", "d2", "deg"), widths):
        win.alpha_composite(temp_char_image(key), (tx - x0, WX_Y - y0))
        tx += wdt
    win.alpha_composite(date_window_glass_image(WEATHER_WIN))
    img.alpha_composite(win.resize((w * S, h * S), Image.LANCZOS), (x0 * S, y0 * S))

    # aiguilles à 10:08:32
    def draw_hand(spec, deg, kind, color=None):
        name, width, tip, tail = spec
        im = hand_image(width, tip, tail, kind)
        pivot = tip + (GLOW_PAD if kind in ("lume", "second") else 0)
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
        draw_hand(HOUR, hdeg, "lume"),
        draw_hand(MINUTE, mdeg, "lume"),
        draw_hand(SECOND, sdeg, "second"),
    ):
        img.alpha_composite(layer)
    d = ImageDraw.Draw(img)
    d.ellipse((N / 2 - 7.75 * S, N / 2 - 7.75 * S, N / 2 + 7.75 * S, N / 2 + 7.75 * S), fill=(90, 95, 102, 255))
    d.ellipse((N / 2 - 6.25 * S, N / 2 - 6.25 * S, N / 2 + 6.25 * S, N / 2 + 6.25 * S), fill=(46, 49, 54, 255))
    d.ellipse((N / 2 - 2.5 * S, N / 2 - 2.5 * S, N / 2 + 2.5 * S, N / 2 + 2.5 * S), fill=(10, 10, 11, 255))

    # masque circulaire
    mask = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, N - 1, N - 1), fill=255)
    out = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out.resize((out_size, out_size), Image.LANCZOS)


TAPISSERIE = tapisserie_image()
DIAL_TEXT = dial_text_image()
WINDOW_BASE = date_window_base_image()
WINDOW_GLASS = date_window_glass_image()


def main():
    drawable = os.path.join(WF_RES, "drawable-nodpi")
    raw = os.path.join(WF_RES, "raw")
    mobile_drawable = os.path.join(MOBILE_RES, "drawable-nodpi")
    for p in (drawable, raw, mobile_drawable):
        os.makedirs(p, exist_ok=True)

    hand_image(*HOUR[1:], "lume").save(os.path.join(drawable, HOUR[0] + ".png"))
    hand_image(*MINUTE[1:], "lume").save(os.path.join(drawable, MINUTE[0] + ".png"))
    hand_image(*SECOND[1:], "second").save(os.path.join(drawable, SECOND[0] + ".png"))

    numerals_image().save(os.path.join(drawable, "numerals.png"))
    DIAL_TEXT.save(os.path.join(drawable, "dial_text.png"))
    WINDOW_BASE.save(os.path.join(drawable, "date_window.png"))
    WINDOW_GLASS.save(os.path.join(drawable, "date_glass.png"))
    date_window_base_image(WEATHER_WIN).save(os.path.join(drawable, "weather_window.png"))
    date_window_glass_image(WEATHER_WIN).save(os.path.join(drawable, "weather_glass.png"))
    for icon in sorted({i for pair in WX_CONDITIONS.values() for i in pair}):
        weather_icon_image(icon).save(os.path.join(drawable, f"wx_{icon}.png"))
    for key in TEMP_CHARS:
        temp_char_image(key).save(os.path.join(drawable, f"temp_{key}.png"))
    for i, day in enumerate(DAYS_FR, start=1):
        disc_print_image(day, DAY_AP_W, DAY_SIZE).save(os.path.join(drawable, f"disc_day_{i}.png"))
    for n in range(1, 32):
        disc_print_image(str(n), DATE_AP_W, DATE_SIZE).save(os.path.join(drawable, f"disc_date_{n}.png"))
    TAPISSERIE.save(os.path.join(drawable, "tapisserie.png"))

    with open(os.path.join(raw, "watchface.xml"), "w", encoding="utf-8") as f:
        f.write(watchface_xml())

    render_preview(out_size=300).save(os.path.join(drawable, "preview.png"))
    render_preview(out_size=600).save(os.path.join(mobile_drawable, "watchface_preview.png"))
    # Aperçus de chaque fond pour l'app téléphone
    for bg in BACKGROUNDS:
        render_preview(bg=bg, out_size=240).save(os.path.join(mobile_drawable, f"preview_{bg[1]}.png"))
    for f in os.listdir(mobile_drawable):
        if f.startswith("preview_theme_"):
            os.remove(os.path.join(mobile_drawable, f))
    print("Cadran généré.")


if __name__ == "__main__":
    main()
