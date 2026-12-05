"""Moving background for the Quran reels.

Picks a licensed stock clip that matches the ayah's own words, and gives it the
same treatment the still backgrounds get. Every clip here was watched frame by
frame: no people, no animals, commercial use allowed.

Source: Pixabay, Pixabay Content License (free for commercial use, no
attribution required, modification allowed, no standalone resale).
"""

import os
import re
import subprocess
import tempfile

import requests

# theme -> (id, direct mp4, page, author, mode)
# mode "band": the clip sits in a feathered band under the ayah (bright footage
#              such as fire), so no letter ever sits on a flame.
# mode "full": the clip fills the frame, blurred and darkened like the stills,
#              with a feathered scrim over the text zone when it is not dark
#              enough on its own.
CLIPS = {
    "rain": [("47872",
              "https://cdn.pixabay.com/video/2020/08/23/47872-452577384_medium.mp4",
              "https://pixabay.com/videos/rain-river-lake-mountains-nature-47872/",
              "Ambient_Nature_Atmosphere", "full")],
    "sky": [("169951",
             "https://cdn.pixabay.com/video/2023/07/04/169951-842348732_medium.mp4",
             "https://pixabay.com/videos/starry-sky-mountains-milky-way-169951/",
             "Kanenori", "full")],
    "fire": [("175974",
              "https://cdn.pixabay.com/video/2023/08/14/175974-854481146_medium.mp4",
              "https://pixabay.com/videos/flames-fire-campfire-bonfire-175974/",
              "Phile-Rain", "band")],
}
CLIPS["water"] = CLIPS["rain"]

THEME_WORDS = (
    ("fire", ("نار", "لهب", "سعير", "جحيم", "جهنم", "وقود", "شواظ")),
    ("rain", ("مطر", "غيث", "ماء", "سحاب", "رياح", "وابل", "انزل", "ينزل",
              "صببنا", "مدرار")),
    ("sky", ("سماء", "سماوات", "سموت", "سموات", "نجوم", "نجم", "بروج", "قمر",
             "شمس", "ليل", "فجر", "صبح", "شفق")),
    ("water", ("بحر", "موج", "لجي", "انهار", "نهر")),
)

W, H = 1080, 1920
ZONE_TOP, ZONE_BOTTOM = 250, 1500   # where the ayah lines live
BAND_TOP, BAND_FEATHER = 1150, 190  # fire band edge

_DIAC = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_TRIM = "ۖۗۘۙۚۛۜ۝۞۩()[]{}،.,؛:"
_PREF = ("وال", "بال", "كال", "فال", "ال", "و", "ف", "ب", "ك", "ل")


def _tokens(text):
    s = _DIAC.sub("", text)
    s = re.sub("[ٱأإآ]", "ا", s).replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    out = set()
    for w in s.split():
        w = w.strip(_TRIM)
        if not w:
            continue
        out.add(w)
        for p in _PREF:
            if w.startswith(p) and len(w) > len(p) + 1:
                out.add(w[len(p):])
    return out


def pick_theme(texts):
    """Return a theme name for these ayat, or None to keep the still background."""
    words = set()
    for t in texts:
        words |= _tokens(t)
    for theme, kws in THEME_WORDS:
        if any(k in words for k in kws):
            return theme
    return None


def fetch(theme, work, seed=0):
    """Download (once) and return the clip path for a theme, or None."""
    clips = CLIPS.get(theme)
    if not clips:
        return None
    cid, url, page, author, mode = clips[seed % len(clips)]
    os.makedirs(work, exist_ok=True)
    path = os.path.join(work, "vbg_%s.mp4" % cid)
    if not (os.path.exists(path) and os.path.getsize(path) > 200000):
        r = requests.get(url, timeout=300, stream=True)
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    return path


def _mode(theme):
    clips = CLIPS.get(theme) or ()
    return clips[0][4] if clips else "full"


def _duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _frame_luma(path, box):
    from PIL import Image, ImageStat

    tmp = tempfile.mktemp(suffix=".png")
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-ss", "1", "-i", path,
                        "-frames:v", "1", "-y", tmp], check=True)
        im = Image.open(tmp).convert("L").resize((W, H))
        return ImageStat.Stat(im.crop(box)).mean[0]
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _mask(mode, zone_luma):
    """Alpha mask for the clip: 0 hides it, 255 shows it."""
    from PIL import Image

    if mode == "band":
        rows = []
        for y in range(H):
            if y < BAND_TOP:
                a = 0
            elif y < BAND_TOP + BAND_FEATHER:
                a = int(255 * (y - BAND_TOP) / float(BAND_FEATHER))
            elif y < 1700:
                a = 255
            else:
                a = int(255 - 105 * min(1.0, (y - 1700) / 220.0))
            rows.append(a)
        return Image.frombytes("L", (1, H), bytes(rows)).resize((W, H))

    # full frame: same maths as bg._darken, but only over the text zone
    alpha = 0 if zone_luma <= 65 else int(round(255 * min(0.75, 1 - 65.0 / zone_luma)))
    if alpha <= 0:
        return None
    rows = []
    for y in range(H):
        if y < ZONE_TOP - 120 or y > ZONE_BOTTOM + 120:
            a = 0
        elif y < ZONE_TOP:
            a = int(alpha * (y - (ZONE_TOP - 120)) / 120.0)
        elif y > ZONE_BOTTOM:
            a = int(alpha * (1 - (y - ZONE_BOTTOM) / 120.0))
        else:
            a = alpha
        rows.append(max(0, min(255, a)))
    return Image.frombytes("L", (1, H), bytes(rows)).resize((W, H))


def prepare(clip, theme, work, dur):
    """Render a 1080x1920 background video of `dur` seconds and return its path."""
    mode = _mode(theme)
    lum = _frame_luma(clip, (0, ZONE_TOP, W, ZONE_BOTTOM))
    factor = 0.85 if lum <= 65 else max(0.15, 65.0 / lum)
    mask = _mask(mode, lum)
    out = os.path.join(work, "bg_treated.mp4")
    if (os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(clip)
            and abs(_duration(out) - dur) < 0.4):
        return out

    chain = ("scale=%d:%d:force_original_aspect_ratio=increase,"
             "crop=%d:%d,setsar=1,fps=30,boxblur=3:1,"
             "lutrgb=r='val*%.3f':g='val*%.3f':b='val*%.3f'" % (W, H, W, H, factor, factor, factor))

    cmd = ["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-t", "%.3f" % dur, "-i", clip]
    if mask is None:
        cmd += ["-vf", chain, "-an", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "20", "-t", "%.3f" % dur, out]
    else:
        mp = os.path.join(work, "bg_mask.png")
        mask.save(mp)
        cmd += ["-loop", "1", "-i", mp, "-filter_complex",
                "[0:v]%s[c];[1:v]format=gray[m];[c][m]alphamerge[b];"
                "color=c=black:s=%dx%d:r=30:d=%.3f[cv];[cv][b]overlay=0:0[o]"
                % (chain, W, H, dur),
                "-map", "[o]", "-an", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "20", "-t", "%.3f" % dur, out]
    subprocess.run(cmd, check=True)
    print("background: %s mode=%s zone_luma=%.0f darken=%.2f" % (theme, mode, lum, factor))
    return out
