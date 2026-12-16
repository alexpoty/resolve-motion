"""Client brand from a website and/or Instagram: colors + fonts for a brand kit.

Website: HTML + linked CSS -> font families (headings vs body) and colors by frequency, plus a
screenshot -> dominant colors. Instagram: a few recent post thumbnails (yt-dlp, with Chrome cookies
when available) or a profile screenshot -> dominant colors. Everything is best effort; the result
says what was found so the user can adjust it in the Clients tab.
"""
from __future__ import annotations

import colorsys
import collections
import os
import re
import tempfile
import urllib.parse
import urllib.request

from . import references as refs

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
GENERIC = {"sans-serif", "serif", "monospace", "system-ui", "-apple-system", "blinkmacsystemfont", "inherit",
           "initial", "arial", "helvetica", "helvetica neue", "segoe ui", "roboto", "apple color emoji",
           "segoe ui emoji", "noto color emoji", "ui-sans-serif", "ui-serif", "var", "times new roman",
           "cursive", "fantasy", "emoji", "math", "fangsong", "ui-monospace", "sfmono-regular", "menlo",
           "monaco", "consolas", "liberation mono", "courier new", "icons", "fontawesome", "font awesome"}


def _get(url: str, limit: int = 3_000_000) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,text/css,*/*"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(limit).decode("utf-8", errors="replace")


def _hex(c: str) -> str | None:
    c = c.strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", c)
    if m:
        h = m.group(1)
        return "#" + ("".join(x * 2 for x in h) if len(h) == 3 else h).upper()
    m = re.fullmatch(r"rgba?\(\s*(\d+)[ ,]+(\d+)[ ,]+(\d+)[^)]*\)", c)
    if m:
        return "#%02X%02X%02X" % tuple(min(255, int(v)) for v in m.groups())
    return None


def _sat_light(h: str):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    hh, l, s = colorsys.rgb_to_hls(r, g, b)
    return s, l, hh


def _fonts_in(css: str) -> collections.Counter:
    cnt = collections.Counter()
    for m in re.finditer(r"font-family\s*:\s*([^;}{]+)", css, re.I):
        first = m.group(1).split(",")[0].strip().strip("'\"").strip()
        if first and not first.lower().startswith("var(") and first.lower() not in GENERIC and len(first) < 40:
            cnt[first] += 1
    return cnt


def from_website(url: str) -> dict:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    out = {"site": url, "fonts": [], "heading_font": None, "colors": [], "notes": []}
    try:
        html = _get(url)
    except Exception as e:
        out["notes"].append(f"website not reachable: {e}")
        return out
    css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.S | re.I))
    css += "\n" + " ".join(f"font-family:{v};" for v in re.findall(r"font-family\s*:\s*([^;\"]+)", html))
    links = re.findall(r"<link[^>]+href=[\"']([^\"']+\.css[^\"']*)[\"']", html, re.I)[:6]
    for href in links:
        try:
            css += "\n" + _get(urllib.parse.urljoin(url, href), 1_500_000)
        except Exception:
            pass
    # Google Fonts links name the families directly
    gf = []
    for href in re.findall(r"fonts\.googleapis\.com/css2?\?([^\"'>]+)", html):
        for fam in re.findall(r"family=([^&:]+)", urllib.parse.unquote(href)):
            gf.append(fam.replace("+", " ").strip())
    fonts = _fonts_in(css)
    for f in gf:
        fonts[f] += 5
    out["fonts"] = [f for f, _ in fonts.most_common(6)]
    heads = collections.Counter()
    for m in re.finditer(r"(h1|h2|\.h1|\.h2|\.title|\.heading)[^{]*\{([^}]*)\}", css, re.I):
        heads.update(_fonts_in(m.group(2)))
    out["heading_font"] = heads.most_common(1)[0][0] if heads else None
    cols = collections.Counter()
    for c in re.findall(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgba?\([^)]+\)", css + html):
        h = _hex(c)
        if h:
            cols[h] += 1
    meta = re.search(r"<meta[^>]+name=[\"']theme-color[\"'][^>]+content=[\"']([^\"']+)", html, re.I)
    if meta and _hex(meta.group(1)):
        cols[_hex(meta.group(1))] += 50
    out["colors"] = [c for c, _ in cols.most_common(24)]
    shot = os.path.join(tempfile.mkdtemp(prefix="amg_site_"), "site.png")
    if refs._screenshot(url, shot):
        out["screenshot"] = shot
        out["shot_colors"] = image_colors([shot])
    else:
        out["notes"].append("site screenshot failed, colors may be incomplete (check the accent)")
    return out


def image_colors(paths: list, n: int = 8) -> list:
    """Dominant colors of images, most common first."""
    from PIL import Image
    cnt = collections.Counter()
    for p in paths:
        try:
            im = Image.open(p).convert("RGB")
            im.thumbnail((200, 200))
            q = im.quantize(colors=n, method=Image.Quantize.MEDIANCUT)
            pal = q.getpalette()
            for count, idx in q.getcolors():
                r, g, b = pal[idx * 3: idx * 3 + 3]
                cnt["#%02X%02X%02X" % (r, g, b)] += count
        except Exception:
            continue
    return [c for c, _ in cnt.most_common(n * 2)]


def from_instagram(handle: str) -> dict:
    # accepts @name, name, or a profile link (instagram.com/name/?igsh=...)
    h = handle.strip().split("?")[0].split("#")[0].rstrip("/")
    m = re.search(r"instagram\.com/([^/]+)", h)
    h = (m.group(1) if m else h.split("/")[-1]).lstrip("@")
    url = f"https://www.instagram.com/{h}/"
    out = {"instagram": url, "colors": [], "notes": []}
    tmp = tempfile.mkdtemp(prefix="amg_ig_")
    thumbs = []
    try:
        import yt_dlp
        for cookies in (("chrome",), None):
            opts = {"quiet": True, "no_warnings": True, "skip_download": True, "writethumbnail": True,
                    "playlistend": 9, "outtmpl": os.path.join(tmp, "%(id)s.%(ext)s"), "ignoreerrors": True}
            if cookies:
                opts["cookiesfrombrowser"] = cookies
            try:
                with yt_dlp.YoutubeDL(opts) as y:
                    y.extract_info(url, download=True)
            except Exception:
                pass
            thumbs = [os.path.join(tmp, f) for f in os.listdir(tmp) if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
            if thumbs:
                break
    except ImportError:
        pass
    if not thumbs:
        shot = os.path.join(tmp, "profile.png")
        if refs._screenshot(url, shot):
            thumbs = [shot]
            out["notes"].append("used a profile screenshot (posts not available without login)")
        else:
            out["notes"].append("Instagram not reachable")
    if thumbs:
        out["colors"] = image_colors(thumbs)
        out["images"] = thumbs[:9]
    return out


def build_settings(site: dict | None, ig: dict | None) -> tuple[dict, list]:
    """Brand kit overrides from the gathered data + a human summary."""
    colors = []
    if site:
        colors += site.get("colors", [])[:16] + site.get("shot_colors", [])
    if ig:
        colors += ig.get("colors", []) * 2  # Instagram look weighs more for reels
    vivid = [c for c in colors if _sat_light(c)[0] > 0.35 and 0.25 < _sat_light(c)[1] < 0.75]
    cnt = collections.Counter(vivid)
    ranked = [c for c, _ in cnt.most_common()]
    picked = []
    for c in ranked:  # distinct hues only
        if all(abs(_sat_light(c)[2] - _sat_light(p)[2]) > 0.06 for p in picked):
            picked.append(c)
    settings, notes = {"colors": {}, "fonts": {}}, []
    if picked:
        settings["colors"]["accent"] = picked[0]
        if len(picked) > 1:
            settings["colors"]["accent2"] = picked[1]
        settings["colors"]["palette"] = (picked + ["#4A6A8A", "#8E44AD", "#D35400"])[:4]
        notes.append(f"accent {picked[0]}" + (f", second {picked[1]}" if len(picked) > 1 else ""))
    else:
        notes.append("no clear brand color found, kept the default accent")
    darks = [c for c in colors if _sat_light(c)[1] < 0.18]
    lights = [c for c in colors if _sat_light(c)[1] > 0.9]
    if darks:
        settings["colors"]["surface"] = collections.Counter(darks).most_common(1)[0][0]
    if lights:
        settings["colors"]["background"] = collections.Counter(lights).most_common(1)[0][0]
    if site and site.get("fonts"):
        body = next((f for f in site["fonts"] if f != site.get("heading_font")), site["fonts"][0])
        head = site.get("heading_font") or site["fonts"][0]
        settings["fonts"]["sans"] = {"family": body, "style": "Bold"}
        settings["fonts"]["sans_regular"] = {"family": body, "style": "Medium"}
        settings["fonts"]["display"] = {"family": head, "style": "Bold"}
        settings["keep_fonts"] = True
        notes.append(f"fonts: {head} (headings), {body} (text)")
    else:
        notes.append("fonts: none found, the look's fonts are used")
    if not settings["fonts"]:
        settings.pop("fonts")
    return settings, notes
