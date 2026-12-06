import json, os, datetime, requests, sys, shutil, subprocess, time
from make import make_chunk
from reciters import pick, RECITERS
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from fb_image import render_ayah_image, post_facebook_image
from ig import publish_image, publish_reel

def _pub(name):
    return os.environ.get(name, "").strip().lower() != "false"
PUB_YT, PUB_FB, PUB_IG = _pub("PUBLISH_YT"), _pub("PUBLISH_FB"), _pub("PUBLISH_IG")
FORCE_YT = PUB_YT and os.environ.get("FORCE_YOUTUBE", "").strip().lower() == "true"

def publish_image_asset(image_path, surah, ayah):
    """Commit a unique public JPEG so Meta can fetch it from raw.githubusercontent.com."""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if repo != "zahrarj587-tech/quran-shorts":
        raise RuntimeError("Expected public quran-shorts repository context")
    branch = os.environ.get("GITHUB_REF_NAME", "main")
    slot_key = os.environ.get("SLOT", f"manual-{int(time.time())}").replace(":", "-")
    rel = f"instagram_images/{slot_key}_ayah_{surah}_{ayah}.jpg"
    os.makedirs(os.path.dirname(rel), exist_ok=True)
    shutil.copyfile(image_path, rel)
    subprocess.run(["git", "config", "user.name", "github-actions[bot]"], check=True)
    subprocess.run(["git", "config", "user.email", "github-actions[bot]@users.noreply.github.com"], check=True)
    subprocess.run(["git", "add", rel], check=True)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet"], check=False).returncode != 0
    if staged:
        subprocess.run(["git", "commit", "-m", f"Add Instagram image {surah}:{ayah}"], check=True)
        subprocess.run(["git", "push", "origin", f"HEAD:{branch}"], check=True)
    url = f"https://raw.githubusercontent.com/{repo}/{branch}/{rel}"
    for attempt in range(5):
        try:
            r = requests.get(url, timeout=20)
            if r.status_code == 200 and "image" in r.headers.get("content-type", "") and r.content:
                return url
        except Exception as e:
            print("Instagram public image check:", e)
        time.sleep(3)
    raise RuntimeError("Public Instagram image URL did not become fetchable")


def _old_is_prayer_video_slot():
    slot = os.environ.get("SLOT", "")
    if not slot or os.environ.get("SLOT_TYPE", "video") != "video":
        print("YouTube skipped: not a video slot.")
        return False
    try:
        from zoneinfo import ZoneInfo
        now = datetime.datetime.now(ZoneInfo("Africa/Cairo"))
        date_text = now.strftime("%d-%m-%Y")
        response = requests.get(
            f"https://api.aladhan.com/v1/timingsByCity/{date_text}",
            params={"city": "Cairo", "country": "Egypt", "method": 5},
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 200:
            raise ValueError("Prayer-time API returned an error")
        timings = payload["data"]["timings"]
        names = ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")
        prayer_times = [
            datetime.datetime.strptime(timings[name].split()[0], "%H:%M").time()
            for name in names
        ]
        with open("slots.json", encoding="utf-8") as f:
            slots = json.load(f)
        video_times = sorted({
            datetime.datetime.strptime(item["time"], "%H:%M").time()
            for item in slots
            if item.get("type", "video") == "video"
        })
        if not video_times:
            raise ValueError("No video slots configured")
        chosen_list = [next((t for t in video_times if t >= prayer), None) for prayer in prayer_times]
        if any(t is None for t in chosen_list) or len(set(chosen_list)) != 5:
            raise ValueError("Configured video slots do not provide five distinct after-prayer times")
        chosen = {t.strftime("%H:%M") for t in chosen_list}
        slot_date, slot_time = slot.rsplit("-", 1)
        if slot_date != now.strftime("%Y-%m-%d"):
            return False
        print("YouTube prayer slots:", ", ".join(sorted(chosen)))
        if slot_time not in chosen:
            return False
        prayer_index = chosen_list.index(datetime.datetime.strptime(slot_time, "%H:%M").time())
        prayer_at = now.replace(hour=prayer_times[prayer_index].hour,
                                minute=prayer_times[prayer_index].minute,
                                second=0, microsecond=0)
        if not prayer_at <= now < prayer_at + datetime.timedelta(hours=2):
            print("YouTube skipped: outside the 2-hour window after prayer.")
            return False
        print("YouTube allowed for prayer slot", slot_time)
        return True
    except Exception as e:
        print("Prayer-time check failed; skipping YouTube only:", e)
        return False


def is_prayer_video_slot():
    """New plan: a video slot flagged yt in today's plan. Otherwise the old prayer logic."""
    slot = os.environ.get("SLOT", "")
    try:
        if slot and os.environ.get("SLOT_TYPE", "video") == "video":
            import plan
            date_text, time_text = slot.rsplit("-", 1)
            d = datetime.date.fromisoformat(date_text)
            items = plan.plan_for(d)
            for it in items or []:
                if it["time"] == time_text and it["type"] == "video":
                    print("YouTube planned slot:", time_text, it.get("yt"))
                    return bool(it.get("yt"))
    except Exception as e:
        print("Plan lookup failed, using old prayer logic:", e)
    return _old_is_prayer_video_slot()


p = json.load(open("progress.json"))
n = p.get("n", 0)
rc = pick(n)
slot_type = os.environ.get("SLOT_TYPE", "video")
if slot_type == "fb_image":
    video, title, nxt = None, "", None
else:
    try:
        video, title, nxt = make_chunk(p["surah"], p["ayah"], rc)
    except Exception as e:
        # safe fallback: whole chunk again with the default EveryAyah reciter, so posting never stops
        print("Reciter", rc, "failed:", e, "-> falling back to Yasser_Ad-Dussary_128kbps")
        rc = "Yasser_Ad-Dussary_128kbps"
        video, title, nxt = make_chunk(p["surah"], p["ayah"], rc)
print("Made:", title or f"Facebook Quran image {p['surah']}:{p['ayah']}")

# --- وضع التجربة ---
if os.environ.get("TEST_MODE") == "true":
    print("🚧 TEST MODE: Video generated. Skipping uploads.")
    sys.exit(0)

# جلب اسم القارئ وعمل هاشتاج منه
reciter_name = RECITERS.get(rc, rc)
reciter_hashtag = "#" + reciter_name.replace(" ", "_")
image_path = "work/fb_ayah.jpg"
image_caption = None
if slot_type == "fb_image":
    try:
        os.makedirs("work", exist_ok=True)
        from bg import make_bg
        background, _ = make_bg(p["surah"] * 7 + p["ayah"], "work")
        image_caption, nxt = render_ayah_image(p["surah"], p["ayah"], background, "font.ttf", image_path)
    except Exception as e:
        print(f"❌ Quran image render failed: {e}")

# 1. يوتيوب (في بلوك منفصل عشان لو فشل ميقفش الباقي)
yt_id = None
if (FORCE_YT or is_prayer_video_slot()):
    try:
        creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.environ["YT_CLIENT_ID"],
            client_secret=os.environ["YT_CLIENT_SECRET"])
        yt = build("youtube", "v3", credentials=creds)

        # جلب التفسير (تفسير الميسر)
        tafsir_section = ""
        try:
            tafsir_url = f"https://api.alquran.cloud/v1/ayah/{p['surah']}:{p['ayah']}/ar.muyassar"
            tafsir_data = requests.get(tafsir_url, timeout=10).json()["data"]
            tafsir_section = f"\n\n📖 تفسير الآية:\n{tafsir_data['text']}"
        except:
            pass

        description = f"{title}\n\n🎙️ بصوت: {reciter_name}{tafsir_section}\n\n#قرآن #shorts #المصحف {reciter_hashtag}"

        r = yt.videos().insert(part="snippet,status",
            body={"snippet": {"title": title + " #Shorts", "description": description, "categoryId": "22"},
                  "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}},
            media_body=MediaFileUpload(video, resumable=True)).execute()
        yt_id = r["id"]
        print("YouTube OK:", yt_id)
    except Exception as e:
        print(f"❌ YouTube Upload Failed: {e}")
else:
    print("YouTube skipped: gate closed or YouTube not selected.")

# 2. فيسبوك (في بلوك منفصل)
fb_ok = False
photo_id = None
pid, tok = os.environ.get("FB_PAGE_ID"), os.environ.get("FB_PAGE_TOKEN")
fb_err = None
if PUB_FB and pid and tok:
    try:
        if slot_type == "fb_image":
            if image_caption:
                photo_id = post_facebook_image(pid, tok, image_path, image_caption)
                fb_ok = True
            else:
                print("Facebook image skipped: image render failed.")
        else:
            g = f"https://graph.facebook.com/v21.0/{pid}/video_reels"
            start_response = requests.post(g, data={"upload_phase": "start", "access_token": tok})
            start = start_response.json()
            if not start.get("upload_url"):
                fb_err = "%d %s" % (start_response.status_code, start_response.text[:300])
                print("Facebook Reel start failed:", start_response.status_code, start)
                raise RuntimeError("Facebook Reel start response missing upload_url")
            data = open(video, "rb").read()
            requests.post(start["upload_url"], data=data, headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(len(data))})
            requests.post(g, data={"upload_phase": "finish", "video_id": start["video_id"], "video_state": "PUBLISHED", "description": title + "\n\n#قرآن #shorts", "access_token": tok})
            print("Facebook OK")
            fb_ok = True
    except Exception as e:
        print(f"❌ Facebook Upload Failed: {e}")
        fb_err = fb_err or str(e)
else:
    print("Facebook skipped: not selected or no keys.")

# 3. Instagram is isolated: its failure must not stop YouTube or Facebook.
ig_media_id = None
try:
    if not PUB_IG:
        print("Instagram skipped: not selected.")
    elif slot_type == "fb_image":
        if image_caption and os.environ.get("IG_ACCESS_TOKEN", "").strip():
            public_url = publish_image_asset(image_path, p["surah"], p["ayah"])
            ig_media_id = publish_image(public_url, image_caption)
        elif not os.environ.get("IG_ACCESS_TOKEN", "").strip():
            print("Instagram: no token, skipped")
    else:
        reel_caption = f"{title}\n\n🎙️ بصوت الشيخ: {reciter_name}\n\n#قرآن #المصحف {reciter_hashtag}"
        ig_media_id = publish_reel(video, reel_caption)
except Exception as e:
    print(f"❌ Instagram upload failed: {e}")

# 3. تحديث التقدم (بنحدثه طالما تم الرفع على منصة واحدة على الأقل)
if yt_id or fb_ok or ig_media_id:
    nxt["n"] = n + 1
    json.dump(nxt, open("progress.json", "w"))

    try:
        st = json.load(open("stats.json"))
    except Exception:
        st = {"log": []}
    st["log"].append({"t": datetime.datetime.utcnow().isoformat() + "Z",
        "title": title or f"FB Quran image {p['surah']}:{p['ayah']}", "reciter": reciter_name,
        "yt": yt_id or "N/A", "fb": photo_id if slot_type == "fb_image" else ("video" if fb_ok else None),
        "ig": ig_media_id or "N/A", "fb_err": fb_err})
    st["next"] = {"surah": nxt["surah"], "ayah": nxt["ayah"]}
    st["slots"] = (st.get("slots", []) + [os.environ.get("SLOT", "")])[-60:]
    json.dump(st, open("stats.json", "w"), ensure_ascii=False)
else:
    print("❌ Failed to upload to any platform. Progress not saved.")
