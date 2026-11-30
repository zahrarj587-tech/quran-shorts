# Public-pages stats fetcher. No secrets. Writes channels.json + channels_history.json.
# YouTube RSS + channel page were tested live. Facebook (bot UA) was tested live.
# Instagram answered HTTP 429 in my test, so it may fail; last good value is kept.
import json, re, html, datetime, urllib.request, subprocess, sys, os
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs"))  # GitHub Pages serves docs/; outputs land next to index.html

CH = {
 "youtube_quran": ("yt", "https://www.youtube.com/@AlMushaf-2"),
 "youtube_psych": ("yt", "https://www.youtube.com/@BehaviorLab7"),
 "facebook_quran": ("fb", "https://www.facebook.com/share/1Gr4LVx27i/"),
 "instagram_quran": ("ig", "https://www.instagram.com/almushaf_2/"),
 "tiktok": ("tt", "https://www.tiktok.com/@r__elgamal"),
}
BROWSER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"

def fetch(url, ua=BROWSER, cookie=None):
    h = {"User-Agent": ua, "Accept-Language": "en-US,en;q=0.9"}
    if cookie: h["Cookie"] = cookie
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
        return r.read().decode("utf-8", "replace")

def num(s):
    s = s.replace(",", "").strip(); m = 1
    if s[-1:] in "KkMmBb":
        m = {"k": 1e3, "m": 1e6, "b": 1e9}[s[-1].lower()]; s = s[:-1]
    return int(float(s) * m)

def yt(url):
    page = fetch(url, cookie="CONSENT=YES+1")
    cid = re.search(r'"externalId":"(UC[\w-]+)"', page).group(1)
    subs = re.search(r'([\d.,]+[KMB]?) subscribers', page)
    rss = fetch("https://www.youtube.com/feeds/videos.xml?channel_id=" + cid)
    vids = []
    for e in re.findall(r"<entry>.*?</entry>", rss, re.S):
        vids.append({"id": (re.search(r"<yt:videoId>(.*?)</yt:videoId>", e) or [None, None])[1], "title": html.unescape(re.search(r"<title>(.*?)</title>", e, re.S).group(1)),
                     "date": re.search(r"<published>(.*?)</published>", e).group(1),
                     "views": int(re.search(r'<media:statistics views="(\d+)"', e).group(1))})
    return {"subs": num(subs.group(1)) if subs else None, "subs_rounded": True,
            "recent_views_total": sum(v["views"] for v in vids), "recent_videos": vids[:10]}

def meta(page, prop):
    m = re.search(r'property="%s" content="([^"]*)"' % prop, page) or re.search(r'content="([^"]*)" property="%s"' % prop, page)
    return html.unescape(m.group(1)) if m else ""

def fb(url):
    d = meta(fetch(url, ua="facebookexternalhit/1.1"), "og:description")
    f = re.search(r"([\d.,]+[KMB]?)\s+followers", d); l = re.search(r"([\d.,]+[KMB]?)\s+likes", d)
    if not f and not l: raise ValueError("no counts")
    return {"subs": num(f.group(1)) if f else None, "likes": num(l.group(1)) if l else None}

def ig(url):
    d = meta(fetch(url), "og:description")
    f = re.search(r"([\d.,]+[KMB]?)\s+Followers", d); p = re.search(r"([\d.,]+[KMB]?)\s+Posts", d)
    if not f: raise ValueError("no counts")
    return {"subs": num(f.group(1)), "posts": num(p.group(1)) if p else None}

def tt(url):
    page = fetch(url)
    m = re.search(r'id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', page, re.S)
    u = json.loads(m.group(1))["__DEFAULT_SCOPE__"]["webapp.user-detail"]["userInfo"]
    st = u["stats"]
    try:  # save the photo next to the page (signed TikTok links expire)
        img = urllib.request.urlopen(urllib.request.Request(u["user"]["avatarMedium"], headers={"User-Agent": BROWSER}), timeout=30).read()
        open("avatar.jpg", "wb").write(img)
    except Exception: pass
    res = {"subs": st["followerCount"], "likes": st["heartCount"], "videos": st["videoCount"], "name": u["user"].get("nickname")}
    try:  # per-video stats via yt-dlp profile listing (public, needs curl_cffi for impersonation)
        r = subprocess.run([sys.executable, "-m", "yt_dlp", "--impersonate", "chrome", "--flat-playlist", "-J", url],
                           capture_output=True, text=True, timeout=240, check=True)
        vids = []
        os.makedirs("thumbs/tt", exist_ok=True)
        for x in json.loads(r.stdout).get("entries") or []:
            th = "thumbs/tt/%s.jpg" % x.get("id")
            if not os.path.exists(th):  # download once, small (TikTok cover links expire)
                try:
                    from PIL import Image
                    import io
                    cov = {t["id"]: t["url"] for t in x.get("thumbnails") or []}
                    u = cov.get("cover") or cov.get("originCover") or next(iter(cov.values()), None)
                    raw = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": BROWSER}), timeout=30).read()
                    im = Image.open(io.BytesIO(raw)).convert("RGB"); im.thumbnail((120, 214))
                    im.save(th, "JPEG", quality=68, optimize=True)
                except Exception:
                    pass
            vids.append({"thumb": th if os.path.exists(th) else None, "id": x.get("id"), "title": x.get("title"), "views": x.get("view_count"), "likes": x.get("like_count"),
                         "comments": x.get("comment_count"), "shares": x.get("repost_count"), "ts": x.get("timestamp"),
                         "url": x.get("url") or "https://www.tiktok.com/@r__elgamal/video/%s" % x.get("id")})
        if vids:
            json.dump(vids, open("tiktok_videos.json", "w"), ensure_ascii=False)
            res["views"] = sum(v["views"] or 0 for v in vids)
    except Exception:
        pass  # keep the previous tiktok_videos.json
    return res

def load(p, d):
    try: return json.load(open(p))
    except Exception: return d

old = load("channels.json", {"channels": {}})["channels"]
manual = load("manual.json", {})   # e.g. {"tiktok": {"subs": 2100, "views": 240000, "likes": 31000}}
now = datetime.datetime.utcnow().isoformat() + "Z"
out = {}
for k, (kind, url) in CH.items():
    try:
        out[k] = {"ok": True, "at": now, "url": url, **{"yt": yt, "fb": fb, "ig": ig, "tt": tt}[kind](url)}
    except Exception as e:
        prev = old.get(k, {})
        out[k] = {**prev, "ok": False, "error": type(e).__name__, "url": url}  # keep last good numbers + their old 'at'
for k, v in manual.items():
    if k in out and out[k].get("ok"): continue  # live data wins over manual
    out[k] = {**out.get(k, {}), "ok": True, "manual": True, "at": now, **v}
json.dump({"updated": now, "channels": out}, open("channels.json", "w"), ensure_ascii=False, indent=1)
hist = load("channels_history.json", [])
hist.append({"t": now, **{k: v.get("subs") for k, v in out.items()}})
json.dump(hist[-3000:], open("channels_history.json", "w"))
print(json.dumps({k: (v.get("subs"), v["ok"]) for k, v in out.items()}))
