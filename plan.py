"""Daily irregular posting plan: 5 videos (one after each prayer, all go to YouTube too)
and 2 ayah images (one morning 06:30-10:30, one evening 18:00-22:30) at random times; all posts between 05:00 and 23:00 Cairo. Deterministic per date, so every 5-minute
run of the workflow sees the same plan. Returns None on any problem (caller falls back
to slots.json)."""
import random, datetime, requests

NAMES = ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")


def prayer_minutes(d):
    r = requests.get(
        f"https://api.aladhan.com/v1/timingsByCity/{d.strftime('%d-%m-%Y')}",
        params={"city": "Cairo", "country": "Egypt", "method": 5}, timeout=15)
    r.raise_for_status()
    j = r.json()
    if j.get("code") != 200:
        raise ValueError("prayer API error")
    out = []
    for n in NAMES:
        h, m = j["data"]["timings"][n].split()[0].split(":")
        out.append(int(h) * 60 + int(m))
    return out


def _fmt(x):
    return f"{x // 60:02d}:{x % 60:02d}"


def plan_for(d, prayers=None):
    try:
        pr = prayers or prayer_minutes(d)
        rnd = random.Random(f"almushaf-plan-v1-{d.isoformat()}")
        for _ in range(5000):
            vids = []
            for i, p in enumerate(pr):
                lim = (pr[i + 1] - 15) if i < 4 else 22 * 60 + 40
                lo = max(p + 10, 300)
                hi = max(lo + 30, min(p + 100, lim))
                if hi <= lo:
                    break
                vids.append(rnd.randint(lo, hi))
            if len(vids) != 5:
                continue
            sv = sorted(vids)
            if min(b - a for a, b in zip(sv, sv[1:])) < 60:
                continue
            imgs = [rnd.randint(6 * 60 + 30, 10 * 60 + 30), rnd.randint(18 * 60, 22 * 60 + 30)]
            allt = sorted([(t, "video") for t in vids] + [(t, "fb_image") for t in imgs])
            ts = [t for t, _ in allt]
            gaps = [b - a for a, b in zip(ts, ts[1:])]
            if min(gaps) < 40 or max(gaps) > 330:
                continue
            if ts[0] < 300 or ts[-1] > 23 * 60 or ts[0] > 7 * 60 or ts[-1] < 20 * 60:
                continue
            ytset = set(vids)
            return [{"time": _fmt(t), "type": k, "yt": (k == "video" and t in ytset)}
                    for t, k in allt]
        return None
    except Exception as e:
        print("plan error:", e)
        return None
