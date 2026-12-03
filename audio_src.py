"""Fetch one ayah of audio for a reciter key.

Keys:
  <everyayah folder>          -> https://everyayah.com/data/<folder>/SSSAAA.mp3 (unchanged behaviour)
  mp3quran:<slug>/<r>:<id>    -> whole-surah file from cdn.mp3quran.net, cut per ayah with the
                                 mp3quran ayat_timing API using stream copy (no re-encode).
"""
import os, subprocess, requests

EVERY = "https://everyayah.com/data"
MQ_CDN = "https://cdn.mp3quran.net/audio"
MQ_TIMING = "https://www.mp3quran.net/api/v3/ayat_timing"
UA = {"User-Agent": "Mozilla/5.0"}
_timing_cache = {}


def is_mq(key):
    return key.startswith("mp3quran:")


def _mq_parse(key):
    _, slug, rid = key.split(":")
    return slug, rid


def probe(key):
    """Cheap availability check used by reciters.available()."""
    try:
        if is_mq(key):
            slug, rid = _mq_parse(key)
            h = requests.head(f"{MQ_CDN}/{slug}/001.mp3", headers=UA, timeout=20, allow_redirects=True)
            if h.status_code != 200:
                return False
            t = requests.get(MQ_TIMING, params={"surah": 1, "read": rid}, headers=UA, timeout=20)
            return t.status_code == 200 and len(t.json()) > 0
        r = requests.get(f"{EVERY}/{key}/001001.mp3", stream=True, timeout=20)
        ok = r.status_code == 200
        r.close()
        return ok
    except Exception:
        return False


def _duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(r.stdout.strip())


def _mq_timing(rid, surah):
    k = (rid, surah)
    if k not in _timing_cache:
        r = requests.get(MQ_TIMING, params={"surah": surah, "read": rid}, headers=UA, timeout=30)
        r.raise_for_status()
        _timing_cache[k] = {x["ayah"]: x for x in r.json()}
    return _timing_cache[k]


def _mq_surah_file(slug, surah, work):
    os.makedirs(work, exist_ok=True)
    path = os.path.join(work, f"mq_{slug.replace('/', '_')}_{surah:03d}.mp3")
    if not (os.path.exists(path) and os.path.getsize(path) > 100000):
        r = requests.get(f"{MQ_CDN}/{slug}/{surah:03d}.mp3", headers=UA, timeout=120)
        r.raise_for_status()
        with open(path, "wb") as f:
            f.write(r.content)
    return path


def fetch_ayah(key, surah, ayah, dest, work="work"):
    if not is_mq(key):
        r = requests.get(f"{EVERY}/{key}/{surah:03d}{ayah:03d}.mp3", timeout=60)
        r.raise_for_status()
        with open(dest, "wb") as f:
            f.write(r.content)
        return dest
    slug, rid = _mq_parse(key)
    tm = _mq_timing(rid, surah)
    if ayah not in tm:
        raise RuntimeError(f"no timing for {key} {surah}:{ayah}")
    start = tm[ayah]["start_time"] / 1000.0
    end = tm[ayah]["end_time"] / 1000.0
    if end - start < 0.5:
        raise RuntimeError(f"bad timing for {key} {surah}:{ayah}")
    src = _mq_surah_file(slug, surah, work)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
                    "-i", src, "-c:a", "copy", dest], check=True)
    d = _duration(dest)
    if abs(d - (end - start)) > 0.5:
        raise RuntimeError(f"cut mismatch for {key} {surah}:{ayah}: {d:.2f}s vs {end - start:.2f}s")
    return dest
