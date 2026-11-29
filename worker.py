"""
The Daily Insight - Repo 2 (V2) worker
--------------------------------------
Flow: RSS -> read the real article -> Bengali article (AI) -> fact-check pass
      -> image -> Blogger (Draft by default) -> Telegram report.
Any failure is reported to Telegram with the step name.
"""
import os
import re
import io
import sys
import json
import time
import random
import hashlib
import html as htmlmod

import requests
import feedparser
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# =========================
# 1. Settings
# =========================
UA = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36"
    )
}

# Main topics: science and technology
MAIN_FEEDS = [
    ("Science", "https://www.thehindu.com/sci-tech/science/feeder/default.rss"),
    ("Technology", "https://www.thehindu.com/sci-tech/technology/feeder/default.rss"),
    ("Gadgets", "https://www.gadgets360.com/rss/news"),
    ("Science", "https://www.sciencedaily.com/rss/all.xml"),
    ("Science", "https://www.livescience.com/feeds/all"),
]

# Other topics, only sometimes (about 1 in 5 runs). These URLs are untested guesses;
# if one does not work the bot simply skips it.
SIDE_FEEDS = [
    ("Sports", "https://www.thehindu.com/sport/feeder/default.rss"),
    ("Movies", "https://www.thehindu.com/entertainment/movies/feeder/default.rss"),
    ("Health", "https://www.thehindu.com/sci-tech/health/feeder/default.rss"),
]
SIDE_CHANCE = 0.2

# Health and custom topics are ALWAYS saved as Draft, even in live mode
ALWAYS_DRAFT = {"Health", "Special"}

MAX_PENDING_DRAFTS = 8          # stop making new drafts if this many are waiting
MIN_SOURCE_CHARS = 400          # skip news items whose full text could not be read
MAX_SCRAPE_TRIES = 12
IMAGE_DIR = "images"
OLD_HISTORY_URL = "https://raw.githubusercontent.com/quettabrowse/Auto-Media-Empire/main/posted_history.json"

SECRET_NAMES = [
    "BLOGGER_CLIENT_ID", "BLOGGER_CLIENT_SECRET", "BLOGGER_REFRESH_TOKEN",
    "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "HF_API_KEY",
    "TELEGRAM_BOT_TOKEN",
]


def env(name):
    return os.environ.get(name, "").strip()


PUBLISH_MODE = (env("PUBLISH_MODE") or "draft").lower()
CUSTOM_TOPIC = env("CUSTOM_TOPIC")


def scrub(value):
    """Hide secret values from any text before printing or sending it."""
    text = str(value)
    for name in SECRET_NAMES:
        secret = env(name)
        if secret and len(secret) > 6:
            text = text.replace(secret, "***")
    return text


# =========================
# 2. Telegram
# =========================
def notify(msg):
    msg = scrub(msg)
    print(msg)
    token, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": msg[:3500], "disable_web_page_preview": True},
            timeout=15,
        )
    except Exception as e:
        print(f"[TELEGRAM_SKIP] {scrub(e)}")


# =========================
# 3. Blogger
# =========================
def blogger_token():
    r = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": env("BLOGGER_CLIENT_ID"),
            "client_secret": env("BLOGGER_CLIENT_SECRET"),
            "refresh_token": env("BLOGGER_REFRESH_TOKEN"),
            "grant_type": "refresh_token",
        },
        timeout=20,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Blogger login failed ({r.status_code}): {r.text[:200]}")
    return r.json()["access_token"]


def blogger_posts(token, blog_id, status, max_results=25):
    try:
        r = requests.get(
            f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts",
            params={"maxResults": max_results, "status": status, "fields": "items(id,title,content)"},
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )
        if r.status_code == 200:
            return r.json().get("items", [])
        print(f"[BLOG_READ_WARN] {status}: HTTP {r.status_code}")
    except Exception as e:
        print(f"[BLOG_READ_WARN] {status}: {scrub(e)}")
    return []


def norm_url(u):
    return u.split("#")[0].strip().rstrip("/").lower()


def collect_known(token, blog_id):
    """Return (known source URLs, number of drafts waiting)."""
    known = set()
    draft_count = 0
    for status in ("live", "draft"):
        items = blogger_posts(token, blog_id, status)
        if status == "draft":
            draft_count = len(items)
        for it in items:
            for u in re.findall(r"https?://[^\s\"'<>)]+", it.get("content", "") or ""):
                known.add(norm_url(u))
    # URLs already used by the old repo
    try:
        r = requests.get(OLD_HISTORY_URL, timeout=15)
        if r.status_code == 200:
            for item in r.json():
                for key in ("url", "source_url"):
                    if isinstance(item, dict) and item.get(key):
                        known.add(norm_url(item[key]))
    except Exception as e:
        print(f"[OLD_HISTORY_SKIP] {scrub(e)}")
    return known, draft_count


def publish_post(token, blog_id, title, content, labels, draft):
    r = requests.post(
        f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts/",
        params={"isDraft": "true" if draft else "false"},
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={"kind": "blogger#post", "title": title, "content": content, "labels": labels},
        timeout=40,
    )
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Blogger publish failed ({r.status_code}): {r.text[:300]}")
    data = r.json()
    return data.get("id", ""), data.get("url", "")


# =========================
# 4. Pick a news item and read the full text
# =========================
def fetch_article_text(url):
    try:
        r = requests.get(url, headers=UA, timeout=20)
        if r.status_code != 200:
            return ""
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "aside", "form"]):
            tag.decompose()
        paras = [" ".join(p.get_text(" ").split()) for p in soup.find_all("p")]
        paras = [p for p in paras if len(p) > 60]
        return "\n".join(paras[:14])[:5000]
    except Exception as e:
        print(f"[FETCH_WARN] {url}: {scrub(e)}")
        return ""


def source_name(url):
    u = url.lower()
    for key, name in (
        ("thehindu.com", "The Hindu"),
        ("gadgets360.com", "Gadgets 360"),
        ("sciencedaily.com", "ScienceDaily"),
        ("livescience.com", "Live Science"),
    ):
        if key in u:
            return name
    return "মূল সংবাদসূত্র"


def pick_topic(known):
    if CUSTOM_TOPIC:
        print(f"[TOPIC] custom: {CUSTOM_TOPIC}")
        return {"category": "Special", "title": CUSTOM_TOPIC, "link": "", "text": ""}

    main, side = MAIN_FEEDS[:], SIDE_FEEDS[:]
    random.shuffle(main)
    random.shuffle(side)
    order = (side + main) if random.random() < SIDE_CHANCE else (main + side)

    tries = 0
    for category, feed_url in order:
        try:
            feed = feedparser.parse(feed_url)
        except Exception as e:
            print(f"[RSS_WARN] {feed_url}: {scrub(e)}")
            continue
        for entry in feed.entries[:8]:
            link = (entry.get("link") or "").strip()
            title = BeautifulSoup(entry.get("title") or "", "html.parser").get_text(" ", strip=True)
            if not link or not title or norm_url(link) in known:
                continue
            if tries >= MAX_SCRAPE_TRIES:
                return None
            tries += 1
            text = fetch_article_text(link)
            if len(text) < MIN_SOURCE_CHARS:
                print(f"[SKIP] could not read full text: {link}")
                continue
            print(f"[TOPIC] {category} | {title}")
            return {"category": category, "title": title, "link": link, "text": text}
    return None


# =========================
# 5. AI engines (Gemini -> Groq -> OpenRouter)
# =========================
def call_gemini(system, user, temperature):
    key = env("GEMINI_API_KEY")
    if not key:
        return None, None
    headers = {"x-goog-api-key": key, "Content-Type": "application/json"}
    try:
        lst = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"pageSize": 200}, headers=headers, timeout=15,
        )
        if lst.status_code != 200:
            print(f"[GEMINI_WARN] model list HTTP {lst.status_code}")
            return None, None
        bad = ("image", "tts", "audio", "live", "robotics", "computer", "embedding", "aqa")
        models = [
            m["name"].replace("models/", "")
            for m in lst.json().get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])
            and "flash" in m["name"].lower()
            and not any(b in m["name"].lower() for b in bad)
        ]
        models.sort(key=lambda n: ("preview" in n or "exp" in n))
        for model in models[:3]:
            for attempt in range(2):
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers=headers,
                    json={
                        "system_instruction": {"parts": [{"text": system}]},
                        "contents": [{"role": "user", "parts": [{"text": user}]}],
                        "generationConfig": {"temperature": temperature},
                    },
                    timeout=60,
                )
                if r.status_code == 200:
                    cands = r.json().get("candidates", [])
                    if cands:
                        parts = cands[0].get("content", {}).get("parts", [])
                        text = "".join(p.get("text", "") for p in parts).strip()
                        if text:
                            return text, f"Gemini ({model})"
                    break
                print(f"[GEMINI_WARN] {model} HTTP {r.status_code}")
                if r.status_code in (429, 503) and attempt == 0:
                    time.sleep(5)
                    continue
                break
    except Exception as e:
        print(f"[GEMINI_SKIP] {scrub(e)}")
    return None, None


def call_groq(system, user, temperature):
    key = env("GROQ_API_KEY")
    if not key:
        return None, None
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    try:
        lst = requests.get("https://api.groq.com/openai/v1/models", headers=headers, timeout=15)
        if lst.status_code != 200:
            print(f"[GROQ_WARN] model list HTTP {lst.status_code}")
            return None, None
        good = ("llama", "qwen", "gpt-oss")
        bad = ("guard", "whisper", "tts", "orpheus", "safeguard", "distil")
        ids = [
            m["id"] for m in lst.json().get("data", [])
            if any(g in m["id"].lower() for g in good) and not any(b in m["id"].lower() for b in bad)
        ]
        ids.sort(key=lambda i: 0 if any(x in i.lower() for x in ("120b", "70b", "versatile")) else 1)
        for model in ids[:3]:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers=headers,
                json={
                    "model": model,
                    "temperature": temperature,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
                timeout=60,
            )
            if r.status_code == 200:
                text = r.json()["choices"][0]["message"]["content"].strip()
                if text:
                    return text, f"Groq ({model})"
            else:
                print(f"[GROQ_WARN] {model} HTTP {r.status_code}")
    except Exception as e:
        print(f"[GROQ_SKIP] {scrub(e)}")
    return None, None


def call_openrouter(system, user, temperature):
    key = env("OPENROUTER_API_KEY")
    if not key:
        return None, None
    try:
        r = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": "openrouter/free",
                "temperature": temperature,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=90,
        )
        if r.status_code == 200:
            data = r.json()
            text = data["choices"][0]["message"]["content"].strip()
            if text:
                return text, f"OpenRouter ({data.get('model', 'free')})"
        else:
            print(f"[OPENROUTER_WARN] HTTP {r.status_code}")
    except Exception as e:
        print(f"[OPENROUTER_SKIP] {scrub(e)}")
    return None, None


def ask_ai(system, user, temperature=0.5):
    for fn in (call_gemini, call_groq, call_openrouter):
        text, engine = fn(system, user, temperature)
        if text:
            print(f"[AI_OK] {engine}")
            return text, engine
    return None, None


# =========================
# 6. Write and fact-check the article
# =========================
SYSTEM_PROMPT = """তুমি 'The Daily Insight' বাংলা পোর্টালের অভিজ্ঞ, মানবিক ও নিরপেক্ষ বিজ্ঞান-প্রযুক্তি লেখক।
ভারত ও বাংলাদেশ, দুই অঞ্চলের সাধারণ পাঠকের জন্য সহজ, স্বাভাবিক, প্রাঞ্জল বাংলায় লেখো।

কঠোর নিয়ম:
1. শুধু 'মূল লেখা'-য় থাকা তথ্য ব্যবহার করবে। সেখানে নেই এমন কোনো সংখ্যা, তারিখ, নাম, দাম, উদ্ধৃতি বা দাবি নিজে বানাবে না। নিশ্চিত না হলে সেই অংশ বাদ দেবে।
2. মূল লেখার বাক্য হুবহু বা প্রায় হুবহু টুকবে না। নিজের ভাষায় বুঝিয়ে লিখবে।
3. নতুন বা কঠিন ইংরেজি শব্দ এলে 'বাংলা(English)' ফরম্যাট ব্যবহার করবে। যেমন: কৃত্রিম বুদ্ধিমত্তা(Artificial Intelligence)।
4. কোনো অঞ্চল বা দেশ নিয়ে লিখলে নিরপেক্ষ ও ভদ্র ভাষা ব্যবহার করবে, উসকানিমূলক শব্দ নয়।
5. কাঠামো: ছোট ভূমিকা, ৩-৪টি সাব-হেডিং (<h2>), প্রয়োজনে বুলেট (<ul><li>), শেষে সংক্ষিপ্ত উপসংহার। মোট ৫০০-৮০০ শব্দ।
6. 'আপনি কি জানতেন' ধরনের নিজে বানানো মজার তথ্য দেবে না।
7. আউটপুটে markdown বা ``` ব্লক দেবে না। শুধু নিচের ফরম্যাট:

TITLE: <ছোট, কৌতূহল জাগানো বাংলা শিরোনাম>
IMAGE_PROMPT: <ছবির জন্য ১০-১৫ শব্দের ইংরেজি বর্ণনা, photorealistic, editorial style, no text, no real people>
BODY_HTML:
<শুধু <p>, <h2>, <ul>, <li>, <strong> ট্যাগে লেখা HTML>"""

VERIFY_PROMPT = """তুমি কঠোর ফ্যাক্ট-চেকার ও বাংলা সম্পাদক।
নিচে 'মূল লেখা' আর একটি 'খসড়া' আছে। কাজ:
1. খসড়ার যেসব সংখ্যা, তারিখ, নাম, দাম, দাবি মূল লেখায় নেই বা মূল লেখার সাথে মেলে না, সেগুলো ঠিক করো বা বাদ দাও।
2. মূল লেখা থেকে হুবহু টোকা বাক্য নিজের ভাষায় বদলাও।
3. বাংলা সাবলীল করো, কিন্তু নতুন কোনো তথ্য যোগ করবে না।
4. আউটপুট ঠিক আগের ফরম্যাটে দাও (TITLE:, IMAGE_PROMPT:, BODY_HTML:), বাড়তি কোনো কথা নয়।"""


def strip_fences(text):
    text = re.sub(r"^```(?:html|json|markdown)?\s*", "", text.strip(), flags=re.I)
    text = re.sub(r"\s*```$", "", text.strip())
    return text.strip()


def parse_article(raw):
    raw = strip_fences(raw)
    t = re.search(r"(?im)^TITLE:\s*(.+)$", raw)
    p = re.search(r"(?im)^IMAGE_PROMPT:\s*(.+)$", raw)
    b = re.search(r"(?is)BODY_HTML:\s*(.+)$", raw)
    if not (t and b):
        return None
    body = strip_fences(b.group(1))
    soup = BeautifulSoup(body, "html.parser")
    for tag in soup(["script", "iframe", "style", "link", "object"]):
        tag.decompose()
    plain = " ".join(soup.get_text(" ").split())
    if len(plain) < 700:
        return None
    for h in soup.find_all(["h2", "h3"]):
        h["style"] = ("color:#111827;border-left:4px solid #dc2626;padding-left:10px;"
                      "margin-top:22px;font-size:20px;")
    title = re.sub(r"^[\"'“‘]|[\"'”’]$", "", t.group(1).strip()).strip()
    return {
        "title": title,
        "image_prompt": (p.group(1).strip() if p else "")[:200],
        "body": str(soup),
    }


def write_article(topic):
    if topic["text"]:
        user = (
            f"ক্যাটাগরি: {topic['category']}\n"
            f"মূল শিরোনাম: {topic['title']}\n\n"
            f"মূল লেখা:\n{topic['text']}"
        )
    else:
        user = (
            f"বিষয়: {topic['title']}\n\n"
            "এই বিষয়ে একটি সহজ ব্যাখ্যামূলক লেখা লেখো। শুধু সুপ্রতিষ্ঠিত, সবার জানা তথ্য ব্যবহার করবে। "
            "নির্দিষ্ট সংখ্যা, তারিখ বা দাবি এড়িয়ে চলবে।"
        )
    raw, engine = ask_ai(SYSTEM_PROMPT, user, 0.5)
    article = parse_article(raw) if raw else None
    if not article:
        raise RuntimeError("কোনো AI থেকে ব্যবহারযোগ্য আর্টিকেল পাওয়া যায়নি।")

    verified = False
    if topic["text"]:
        draft_txt = (
            f"TITLE: {article['title']}\nIMAGE_PROMPT: {article['image_prompt']}\n"
            f"BODY_HTML:\n{article['body']}"
        )
        v_user = f"মূল লেখা:\n{topic['text']}\n\nখসড়া:\n{draft_txt}"
        v_raw, v_engine = ask_ai(VERIFY_PROMPT, v_user, 0.2)
        v_article = parse_article(v_raw) if v_raw else None
        if v_article:
            article, engine, verified = v_article, v_engine, True
        else:
            print("[VERIFY_SKIP] fact-check pass failed; using first draft")
    return article, engine, verified


# =========================
# 7. Image (no copied photos: AI image or branded card)
# =========================
def find_font(size):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def frame_16_9(img):
    w, h = 1200, 675
    img = img.convert("RGB")
    bg = img.resize((w, h), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(18))
    img.thumbnail((w, h), Image.Resampling.LANCZOS)
    bg.paste(img, ((w - img.width) // 2, (h - img.height) // 2))
    return bg


def fallback_card(category):
    img = Image.new("RGB", (1200, 675), (17, 24, 39))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1200, 14], fill=(220, 38, 38))
    d.rectangle([0, 661, 1200, 675], fill=(220, 38, 38))
    d.text((80, 270), "THE DAILY INSIGHT", fill=(255, 255, 255), font=find_font(64))
    d.text((80, 360), category.upper(), fill=(248, 113, 113), font=find_font(36))
    return img


def make_image(prompt, category, key):
    os.makedirs(IMAGE_DIR, exist_ok=True)
    img, how = None, "Branded card"
    hf = env("HF_API_KEY")
    if hf and prompt:
        try:
            r = requests.post(
                "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
                headers={"Authorization": f"Bearer {hf}"},
                json={"inputs": f"Editorial photo, realistic, no text: {prompt}"},
                timeout=90,
            )
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                img, how = Image.open(io.BytesIO(r.content)), "HuggingFace FLUX"
            else:
                print(f"[HF_IMG_WARN] HTTP {r.status_code}")
        except Exception as e:
            print(f"[HF_IMG_SKIP] {scrub(e)}")
    if img is None:
        img = fallback_card(category)
    path = os.path.join(IMAGE_DIR, f"{key}.jpg")
    frame_16_9(img).save(path, "JPEG", quality=85, optimize=True)
    repo = env("GITHUB_REPOSITORY") or "quettabrowse/Daily-Insight-pro-V2"
    return f"https://raw.githubusercontent.com/{repo}/main/{path}", how


# =========================
# 8. Main
# ====================
def build_html(article, topic, img_url, verified):
    title_safe = htmlmod.escape(article["title"])
    parts = [
        "<style>"
        ".tdi p, .tdi li { color:#111827 !important; font-size:17px !important; line-height:1.85 !important; }"
        "</style>",
        "<div class='tdi' style='color:#111827;font-size:17px;line-height:1.85;'>",
        f"<div style='text-align:center;margin-bottom:18px;'><img src='{img_url}' alt='{title_safe}' "
        f"style='width:100%;max-width:1200px;height:auto;border-radius:10px;'/></div>",
        article["body"],
    ]
    if topic["category"] == "Health":
        parts.append(
            "<p style='font-size:15px;'><strong>সতর্কতা:</strong> এটি সাধারণ তথ্য, চিকিৎসা পরামর্শ নয়। "
            "স্বাস্থ্য নিয়ে সিদ্ধান্তের আগে চিকিৎসকের সঙ্গে কথা বলুন।</p>"
        )
    if topic["link"]:
        parts.append(
            f"<p style='margin-top:20px;font-size:15px;font-weight:600;'>সূত্র: "
            f"<a href='{htmlmod.escape(topic['link'])}' target='_blank' rel='noopener'>{source_name(topic['link'])}</a></p>"
        )
    parts.append(
        "<p style='font-size:13px;color:#6b7280;'>এই লেখাটি AI-এর সহায়তায় প্রস্তুত।"
        + (" মূল সূত্রের সাথে তথ্য মিলিয়ে নেওয়া হয়েছে।" if verified else "")
        + "</p></div>"
    )
    return "\n".join(parts)


def main():
    blog_id = env("BLOGGER_BLOG_ID")
    step = "start"
    try:
        step = "Blogger login"
        token = blogger_token()

        step = "read blog (duplicate check)"
        known, drafts = collect_known(token, blog_id)

        if drafts >= MAX_PENDING_DRAFTS and PUBLISH_MODE != "live":
            notify(f"⏸️ Daily Insight V2: {drafts}টি Draft জমে আছে, নতুন লেখা বানানো হয়নি। "
                   "আগে Blogger থেকে Draft দেখে প্রকাশ বা মুছে দিন।")
            return

        step = "pick news"
        topic = pick_topic(known)
        if not topic:
            notify("⏭️ Daily Insight V2: এখন নতুন ও পড়ার মতো খবর পাওয়া যায়নি।")
            return

        step = "write article"
        article, engine, verified = write_article(topic)

        step = "make image"
        key = hashlib.sha256((topic["link"] or topic["title"]).encode()).hexdigest()[:16]
        img_url, img_how = make_image(article["image_prompt"], topic["category"], key)

        step = "publish to Blogger"
        draft = (PUBLISH_MODE != "live") or (topic["category"] in ALWAYS_DRAFT)
        content = build_html(article, topic, img_url, verified)
        post_id, post_url = publish_post(token, blog_id, article["title"], content,
                                         [topic["category"]], draft)

        if draft:
            where = f"https://www.blogger.com/blog/post/edit/{blog_id}/{post_id}"
            status = "📝 DRAFT তৈরি হয়েছে (দেখে প্রকাশ করুন)"
        else:
            where = post_url
            status = "✅ প্রকাশিত"
        notify(
            f"{status} | Daily Insight V2\n"
            f"শিরোনাম: {article['title']}\n"
            f"ক্যাটাগরি: {topic['category']}\n"
            f"AI: {engine}\n"
            f"তথ্য-যাচাই: {'হয়েছে' if verified else 'হয়নি (সূত্র ছাড়া বা ব্যর্থ)'}\n"
            f"ছবি: {img_how}\n"
            f"লিংক: {where}"
        )
    except Exception as e:
        notify(f"❌ ব্যর্থ | Daily Insight V2\nধাপ: {step}\nকারণ: {scrub(e)[:600]}")
        sys.exit(1)


if __name__ == "__main__":
    main()
        
