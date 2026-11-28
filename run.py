import json, os, datetime, requests, sys
from make import make_chunk
from reciters import pick, RECITERS
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from fb_image import post_facebook_ayah

def is_prayer_video_slot():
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


p = json.load(open("progress.json"))
n = p.get("n", 0)
rc = pick(n)
slot_type = os.environ.get("SLOT_TYPE", "video")
if slot_type == "fb_image":
    video, title, nxt = None, "", None
else:
    video, title, nxt = make_chunk(p["surah"], p["ayah"], rc)
print("Made:", title or f"Facebook Quran image {p['surah']}:{p['ayah']}")

# --- وضع التجربة ---
if os.environ.get("TEST_MODE") == "true":
    print("🚧 TEST MODE: Video generated. Skipping uploads.")
    sys.exit(0)

# جلب اسم القارئ وعمل هاشتاج منه
reciter_name = RECITERS.get(rc, rc)
reciter_hashtag = "#" + reciter_name.replace(" ", "_")

# 1. يوتيوب (في بلوك منفصل عشان لو فشل ميقفش الباقي)
yt_id = None
if is_prayer_video_slot():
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
    print("YouTube skipped: not one of the five Cairo prayer slots.")

# 2. فيسبوك (في بلوك منفصل)
fb_ok = False
pid, tok = os.environ.get("FB_PAGE_ID"), os.environ.get("FB_PAGE_TOKEN")
if pid and tok:
    try:
        if slot_type == "fb_image":
            os.makedirs("work", exist_ok=True)
            from bg import make_bg
            background, _ = make_bg(p["surah"] * 7 + p["ayah"], "work")
            photo_id, nxt = post_facebook_ayah(pid, tok, p["surah"], p["ayah"], background, "font.ttf", "work/fb_ayah.jpg")
            fb_ok = True
        else:
            g = f"https://graph.facebook.com/v21.0/{pid}/video_reels"
            start = requests.post(g, data={"upload_phase": "start", "access_token": tok}).json()
            data = open(video, "rb").read()
            requests.post(start["upload_url"], data=data, headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(len(data))})
            requests.post(g, data={"upload_phase": "finish", "video_id": start["video_id"], "video_state": "PUBLISHED", "description": title + "\n\n#قرآن #shorts", "access_token": tok})
            print("Facebook OK")
            fb_ok = True
    except Exception as e:
        print(f"❌ Facebook Upload Failed: {e}")
else:
    print("Facebook skipped (No keys).")

# 3. تحديث التقدم (بنحدثه طالما تم الرفع على منصة واحدة على الأقل)
if yt_id or fb_ok:
    nxt["n"] = n + 1
    json.dump(nxt, open("progress.json", "w"))

    try:
        st = json.load(open("stats.json"))
    except Exception:
        st = {"log": []}
    st["log"].append({"t": datetime.datetime.utcnow().isoformat() + "Z",
        "title": title or f"FB Quran image {p['surah']}:{p['ayah']}", "reciter": reciter_name,
        "yt": yt_id or "N/A", "fb": photo_id if slot_type == "fb_image" else ("video" if fb_ok else None)})
    st["next"] = {"surah": nxt["surah"], "ayah": nxt["ayah"]}
    st["slots"] = (st.get("slots", []) + [os.environ.get("SLOT", "")])[-60:]
    json.dump(st, open("stats.json", "w"), ensure_ascii=False)
else:
    print("❌ Failed to upload to any platform. Progress not saved.")
