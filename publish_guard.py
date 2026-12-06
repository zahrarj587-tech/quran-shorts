import datetime, json, os
from zoneinfo import ZoneInfo

now = datetime.datetime.now(datetime.timezone.utc)
pl = os.environ.get("PLATFORMS", "yt+fb+ig")
parts = [p.strip() for p in pl.split("+") if p.strip()]
yt, fb, ig = "yt" in parts, "fb" in parts, "ig" in parts
allow = os.environ.get("ALLOW_RECENT", "").strip().lower() == "true"
go, why = True, ""
if not (yt or fb or ig):
    go, why = False, "no platforms selected"
if go:
    try:
        st = json.load(open("stats.json"))
        for e in reversed(st.get("log", [])):
            if str(e.get("title", "")).startswith("FB Quran image"):
                continue
            t = datetime.datetime.fromisoformat(str(e["t"]).replace("Z", "+00:00"))
            mins = (now - t).total_seconds() / 60
            if mins < 60 and not allow:
                go, why = False, "last video %d min ago" % mins
            break
    except Exception as e:
        print("guard: stats read failed, allowing:", e)
slot = datetime.datetime.now(ZoneInfo("Africa/Cairo")).strftime("%Y-%m-%d-manual-%H%M")
print("guard:", pl, "->", "go" if go else "stop: " + why)
if "GITHUB_OUTPUT" in os.environ:
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write("go=%s\nyt=%s\nfb=%s\nig=%s\nforce_yt=%s\nslot=%s\n" % (
            "true" if go else "false", str(yt).lower(), str(fb).lower(), str(ig).lower(),
            str(yt).lower(), slot))
