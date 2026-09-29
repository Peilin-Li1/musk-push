import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

STATE_FILE = "state.json"

HANDLE = "elonmusk"
XT_API = f"https://xtracker.polymarket.com/api/users/{HANDLE}/posts"
TRANSLATE_API = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=zh-CN&dt=t&q={q}"
VX_API = "https://api.vxtwitter.com/i/status/{tid}"
PUSH_API = "https://sctapi.ftqq.com/{sckey}.send"
UA = "curl/8.7.1"

MAX_LEN = 400
MAX_QUOTE_LEN = 200

EXCLUDE_KEYWORDS = ["grok", "xai", "x.ai"]


def is_excluded(post):
    text = (post.get("content") or "").lower()
    return any(k in text for k in EXCLUDE_KEYWORDS)


def clip(text, n):
    text = (text or "").strip()
    if len(text) > n:
        return text[:n] + " …"
    return text


def fetch_quote_info(tid):
    try:
        d = http_get_json(VX_API.format(tid=tid))
    except Exception as e:
        print("quote fetch failed for", tid, e, file=sys.stderr)
        return {}
    info = {}
    r = d.get("retweet")
    if isinstance(r, dict) and r.get("tweetID"):
        info["kind"] = "retweet"
        info["author"] = r.get("user_screen_name") or ""
        info["origin_text"] = clip(r.get("text"), MAX_LEN)
        info["origin_url"] = r.get("tweetURL") or f"https://twitter.com/i/status/{r.get('tweetID')}"
        return info
    q = d.get("qrt")
    if isinstance(q, dict):
        info["kind"] = "quote"
        info["author"] = q.get("user_screen_name") or ""
        info["origin_text"] = clip(q.get("text"), MAX_QUOTE_LEN)
        info["origin_url"] = q.get("tweetURL") or f"https://twitter.com/i/status/{q.get('tweetID')}"
        return info
    return {}


def http_get_json(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def translate(text):
    if not text:
        return ""
    url = TRANSLATE_API.format(q=urllib.parse.quote(text))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8", errors="replace"))
        parts = []
        for seg in data[0]:
            if seg and seg[0]:
                parts.append(seg[0])
        return "".join(parts).strip()
    except Exception:
        return ""


def send(title, desp):
    if not os.environ.get("SCKEY"):
        print("ERROR: SCKEY not set", file=sys.stderr)
        sys.exit(2)
    data = urllib.parse.urlencode({"title": title, "desp": desp}).encode()
    req = urllib.request.Request(
        PUSH_API.format(sckey=os.environ["SCKEY"]),
        data=data,
        headers={"User-Agent": UA},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        res = json.loads(r.read().decode("utf-8", errors="replace"))
    if res.get("code") != 0:
        print("WARN: push returned:", json.dumps(res, ensure_ascii=False), file=sys.stderr)
    print("push ok, messageLen:", len(desp))


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(day):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"day": day, "pushedAt": datetime.now(timezone.utc).isoformat()}, f)


def build_digest(posts, excluded=0):
    lines = []
    head = "过去 24 小时 @elonmusk 新帖 **%d** 条（原文+机翻，链接可点）" % len(posts)
    if excluded:
        head += "，另已滤除 Grok 相关 %d 条" % excluded
    lines.append(head + "\n")
    for i, p in enumerate(posts, 1):
        text = (p.get("content") or "").strip()
        pid = p.get("platformId", "")
        url = f"https://x.com/{HANDLE}/status/{pid}"
        tz8 = timezone(timedelta(hours=8))
        try:
            t = datetime.fromisoformat(p["createdAt"].replace("Z", "+00:00")).astimezone(tz8)
            label = " · " + t.strftime("%m/%d %H:%M") + "（北京时间）"
        except Exception:
            label = ""
        qi = fetch_quote_info(pid)
        kind = qi.get("kind")
        header = "**%d.**%s" % (i, label)
        if kind in ("retweet", "quote"):
            header += "　· %s @%s" % ("转发" if kind == "retweet" else "引用", qi.get("author"))
        lines.append(header)
        disp = clip(text, MAX_LEN)
        clipped = ""
        if len(text) > MAX_LEN:
            clipped = "\n> *(长帖已截断，完整见链接)*"
        if kind == "retweet":
            zh = translate(qi.get("origin_text") or "")
            lines.append("> **原贴（@%s）**：%s" % (qi.get("author"), qi.get("origin_text", "").replace("\n", " ")))
            if zh:
                lines.append("> **机翻**：%s" % zh.replace("\n", " "))
            lines.append("> 原贴：%s" % qi.get("origin_url"))
        elif kind == "quote":
            lines.append("> **引用原贴（@%s）**：%s" % (qi.get("author"), qi.get("origin_text", "").replace("\n", " ")))
            lines.append("> 原贴：%s" % qi.get("origin_url"))
            lines.append("> **Musk 原文**：%s" % disp.replace("\n", " "))
            zh = translate(disp)
            if zh:
                lines.append("> **机翻**：%s" % zh.replace("\n", " "))
        else:
            lines.append("> **原文**：%s" % disp.replace("\n", " "))
            zh = translate(disp)
            if zh:
                lines.append("> **机翻**：%s" % zh.replace("\n", " "))
        lines.append("> %s%s" % (url, clipped))
        lines.append("")
    return "\n".join(lines)


def main():
    now = datetime.now(timezone.utc)
    bjt = now.astimezone(timezone(timedelta(hours=8)))
    day = bjt.strftime("%Y-%m-%d")
    hhmm = bjt.strftime("%H:%M")
    if load_state().get("day") == day:
        print("already pushed today, skip")
        return
    if hhmm < "11:50":
        print("outside push window, skip:", bjt.strftime("%Y-%m-%d %H:%M:%S"))
        return
    since = now - timedelta(days=1)
    since_iso = since.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    api_url = f"{XT_API}?startDate={urllib.parse.quote(since_iso)}"
    print("fetch:", api_url)
    data = http_get_json(api_url)
    if not data.get("success"):
        raise RuntimeError("tracker api error: " + json.dumps(data, ensure_ascii=False)[:500])
    posts = data.get("data") or []
    posts = [p for p in posts if p.get("createdAt") and since.isoformat() <= p["createdAt"]]
    posts.sort(key=lambda p: p["createdAt"])
    total = len(posts)
    posts = [p for p in posts if not is_excluded(p)]
    excluded = total - len(posts)
    print("posts in window:", total, "(filtered:", len(posts), ", excluded:", excluded, ")")

    now_s = now.strftime("%m/%d")
    if not posts:
        title = "Musk 今日无新帖"
        desp = "过去 24 小时 @elonmusk 没抓到合条件的新帖（Grok 相关已过滤）。"
        send(title, desp)
    else:
        title = f"@elonmusk 今日 {len(posts)} 帖 · {now_s}"
        desp = build_digest(posts, excluded)
        send(title, desp)
    os.makedirs("archive", exist_ok=True)
    with open(os.path.join("archive", day + ".md"), "w", encoding="utf-8") as f:
        f.write("# %s\n\n%s\n" % (title, desp))
    print("archived archive/%s.md" % day)
    save_state(day)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        if os.environ.get("SCKEY"):
            try:
                send("Musk 推送异常", "抓取失败：%r\n（自动任务仍在继续，明天会重试）" % (e,))
            except Exception:
                pass
        raise