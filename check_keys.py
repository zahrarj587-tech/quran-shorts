import os, json, time, sys, urllib.request, urllib.parse, urllib.error
G = "https://graph.facebook.com/v23.0"
bad = []
def call(url, data=None):
    try:
        if data is not None:
            data = urllib.parse.urlencode(data).encode()
        return json.load(urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=30))
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except Exception:
            return {"error": {"message": "HTTP %s" % e.code}}
    except Exception as e:
        return {"error": {"message": type(e).__name__}}
def show(ok, name, msg):
    print(("✅ " if ok else "❌ ") + name + ": " + msg)
    if not ok:
        bad.append(name)
def when(ts):
    if not ts:
        return "never expires"
    d = (ts - time.time()) / 86400
    return "expires %s (%.0f days left)" % (time.strftime("%Y-%m-%d", time.gmtime(ts)), d)
def dbg(tok):
    q = urllib.parse.urlencode({"input_token": tok, "access_token": tok})
    return call(G + "/debug_token?" + q).get("data")
def gget(path, tok, fields):
    q = urllib.parse.urlencode({"fields": fields, "access_token": tok})
    return call(G + "/" + path + "?" + q)
E = os.environ
# YouTube
r = call("https://oauth2.googleapis.com/token", {"client_id": E.get("YT_CLIENT_ID", ""),
    "client_secret": E.get("YT_CLIENT_SECRET", ""), "refresh_token": E.get("YT_REFRESH_TOKEN", ""),
    "grant_type": "refresh_token"})
if r.get("access_token"):
    show(True, "YouTube", "token works (Google gives no expiry date)")
else:
    show(False, "YouTube", str(r.get("error")) + " - " + str(r.get("error_description", ""))[:80])
# Facebook
t = E.get("FB_PAGE_TOKEN", "")
me = gget("me", t, "id,name")
if me.get("id"):
    d = dbg(t)
    ex = when(d.get("expires_at")) if d else "expiry unknown (debug not allowed)"
    show(True, "Facebook", "page '%s' OK, %s" % (me.get("name"), ex))
else:
    show(False, "Facebook", str((me.get("error") or {}).get("message"))[:100])
# Instagram
t = E.get("IG_ACCESS_TOKEN", "")
d = dbg(t)
a = gget("me/assigned_instagram_accounts", t, "id,username")
acc = (a.get("data") or [{}])[0]
if d and not d.get("is_valid", True):
    show(False, "Instagram", "token invalid: " + str((d.get("error") or {}).get("message"))[:80])
elif acc.get("id"):
    ex = when(d.get("expires_at")) if d else "expiry unknown"
    da = when(d.get("data_access_expires_at")) if d else "unknown"
    show(True, "Instagram", "@%s OK, token %s, data access %s" % (acc.get("username"), ex, da))
else:
    show(False, "Instagram", "no account found: " + str((a.get("error") or {}).get("message"))[:100])
sys.exit(1 if bad else 0)
