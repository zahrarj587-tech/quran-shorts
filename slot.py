import json, os, datetime
from zoneinfo import ZoneInfo

now = datetime.datetime.now(ZoneInfo("Africa/Cairo"))
today = now.strftime("%Y-%m-%d")

slots = []
planned = False
try:
    # irregular daily plan (today + yesterday, so a late slot near midnight is not lost)
    import plan
    for day in (now - datetime.timedelta(days=1), now):
        items = plan.plan_for(day.date())
        if not items:
            raise RuntimeError("no plan for " + day.strftime("%Y-%m-%d"))
        for item in items:
            h, m = map(int, item["time"].split(":"))
            t = day.replace(hour=h, minute=m, second=0, microsecond=0)
            slots.append((f"{day:%Y-%m-%d}-{item['time']}", t, item["type"]))
    planned = True
except Exception as e:
    print("Plan unavailable, using slots.json:", e)
    slots = []

if not planned:
    try:
        with open("slots.json", "r") as f:
            data = json.load(f)
            for item in data:
                time_str = item["time"]
                stype = item.get("type", "video")
                h, m = map(int, time_str.split(":"))
                t = now.replace(hour=h, minute=m, second=0, microsecond=0)
                sid = f"{today}-{time_str}"
                slots.append((sid, t, stype))
    except Exception as e:
        print("Error parsing slots.json:", e)

try:
    _st = json.load(open("stats.json"))
    done = set(_st.get("slots", []))
except Exception:
    _st = {}
    done = set()

# never two VIDEOS closer than 60 minutes (by the last real video publish time)
video_blocked = False
try:
    for _e in reversed(_st.get("log", [])):
        if not str(_e.get("title", "")).startswith("FB Quran image"):
            _lv = datetime.datetime.fromisoformat(_e["t"].replace("Z", "+00:00"))
            if _lv.tzinfo is None:
                _lv = _lv.replace(tzinfo=datetime.timezone.utc)
            video_blocked = (now - _lv) < datetime.timedelta(minutes=60)
            break
except Exception:
    video_blocked = False

# never two posts closer than 35 minutes (also spreads out any catch-up after a gap)
recent = False
try:
    last = datetime.datetime.fromisoformat(_st["log"][-1]["t"].replace("Z", "+00:00"))
    if last.tzinfo is None:
        last = last.replace(tzinfo=datetime.timezone.utc)
    recent = (now - last) < datetime.timedelta(minutes=35)
except Exception:
    recent = False

slot = ""
slot_type = ""
for sid, t, stype in slots:
    if recent and planned:
        break
    if stype == "video" and video_blocked:
        continue  # wait, stays eligible until its window ends
    if sid not in done and t <= now < t + datetime.timedelta(hours=2 if planned else 3):
        slot = sid
        slot_type = stype
        break

if os.environ.get("TEST_MODE") == "true" and not slot:
    slot = f"{today}-test-{now:%H%M}"
    slot_type = "video"

if os.environ.get("FORCE") == "true" and not slot:
    slot = f"{today}-manual-{now:%H%M}"
    slot_type = "video"

print("now", now.strftime("%H:%M"), "->", slot or "no post", "| type:", slot_type, "| plan" if planned else "| fallback")

if "GITHUB_OUTPUT" in os.environ:
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"slot={slot}\ngo={'true' if slot else 'false'}\ntype={slot_type}\n")
