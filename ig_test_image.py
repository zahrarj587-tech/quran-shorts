"""Instagram-only test. Creates one Quran image and publishes it to Instagram."""
import os
import shutil
import subprocess
import time
from pathlib import Path

from bg import make_bg
from fb_image import render_ayah_image
from ig import publish_image, publish_reel
from make import make_chunk
from reciters import pick, RECITERS

SURAH, AYAH = 108, 1
OUT = Path("work")
OUT.mkdir(exist_ok=True)

# Image post, using the same Quran artwork and tafsir caption as the Page post.
image_id = None
try:
    background, _ = make_bg(SURAH * 7 + AYAH, str(OUT))
    caption, _ = render_ayah_image(SURAH, AYAH, background, "font.ttf", str(OUT / "ig_test.jpg"))
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    if repo != "zahrarj587-tech/quran-shorts":
        raise RuntimeError("Unexpected repository")
    rel = f"instagram_images/manual-{int(time.time())}_ayah_{SURAH}_{AYAH}.jpg"
    Path(rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(OUT / "ig_test.jpg", rel)
    subprocess.run(["git", "config", "user.name", "github-actions[bot]"], check=True)
    subprocess.run(["git", "config", "user.email", "github-actions[bot]@users.noreply.github.com"], check=True)
    subprocess.run(["git", "add", rel], check=True)
    subprocess.run(["git", "commit", "-m", f"Add Instagram test image {SURAH}:{AYAH}"], check=True)
    subprocess.run(["git", "push", "origin", f"HEAD:{branch}"], check=True)
    url = f"https://raw.githubusercontent.com/{repo}/{branch}/{rel}"
    for _ in range(10):
        try:
            import requests
            r = requests.get(url, timeout=20)
            if r.status_code == 200 and "image" in r.headers.get("content-type", ""):
                break
        except Exception as e:
            print("Public image check:", e)
        time.sleep(3)
    else:
        raise RuntimeError("Test image URL not publicly fetchable")
    image_id = publish_image(url, caption)
except Exception as e:
    print("Image test error:", e)
print("IMAGE_RESULT:", image_id or "FAILED")

# One separate video Reel test. It does not advance progress.json or stats.json.
reel_id = None
try:
    rc = pick(7)
    video, title, _ = make_chunk(SURAH, AYAH, rc)
    name = RECITERS.get(rc, rc)
    desc = f"{title}\n\n🎙️ بصوت الشيخ: {name}\n\n#قرآن #المصحف #{name.replace(' ', '_')}\n\n(منشور تجربة)"
    reel_id = publish_reel(video, desc)
except Exception as e:
    print("Reel test error:", e)
print("REEL_RESULT:", reel_id or "FAILED")
if not image_id or not reel_id:
    raise SystemExit(1)
