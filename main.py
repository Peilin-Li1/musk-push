import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HANDLE = "elonmusk"
XT_API = f"https://xtracker.polymarket.com/api/users/{HANDLE}/posts"
TRANSLATE_API = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=zh-CN&dt=t&q={q}"
PUSH_API = "https://sctapi.ftqq.com/{sckey}.send"
UA = "Mozilla/5.0 (musk-daily-push)"

MAX_LEN = 400

EXCLUDE_KEYWORDS = ["grok", "xai", "x.ai"]


def is_excluded(post):
    text = (post.get("content") or "").lower()
    return any(k in text for k in EXCLUDE_KEYWORDS)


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
        disp = text
        clipped = ""
        if len(disp) > MAX_LEN:
            disp = disp[:MAX_LEN] + " …"
            clipped = "\n> *(长帖已截断，完整见链接)*"
        zh = translate(disp)
        lines.append("**%d.**%s" % (i, label))
        lines.append("> **原文**：%s" % disp.replace("\n", " "))
        if zh:
            lines.append("> **机翻**：%s" % zh.replace("\n", " "))
        lines.append("> %s%s" % (url, clipped))
        lines.append("")
    return "\n".join(lines)


def main():
    now = datetime.now(timezone.utc)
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
        send("Musk 今日无新帖", "过去 24 小时 @elonmusk 没抓到合条件的新帖（Grok 相关已过滤）。")
        return
    title = f"@elonmusk 今日 {len(posts)} 帖 · {now_s}"
    send(title, build_digest(posts, excluded))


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