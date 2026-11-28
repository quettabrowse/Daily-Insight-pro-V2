import os
import re
import io
import json
import base64
import random
import requests
import feedparser
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFilter

# =========================
# ১. কনফিগারেশন ও ক্যাটাগরি
# =========================
CATEGORIES = {
    "Sports": "https://news.google.com/rss/search?q=cricket+OR+football+sports+India&hl=bn&gl=IN&ceid=IN:bn",
    "Movies": "https://news.google.com/rss/search?q=Bollywood+OR+Tollywood+movie+release&hl=bn&gl=IN&ceid=IN:bn",
    "Gaming": "https://news.google.com/rss/search?q=gaming+BGMI+OR+Free+Fire+OR+GTA+OR+PlayStation&hl=bn&gl=IN&ceid=IN:bn",
    "Health": "https://news.google.com/rss/search?q=health+tips+fitness+medical+science&hl=bn&gl=IN&ceid=IN:bn",
    "Explainers": "https://news.google.com/rss/search?q=explained+why+how+mystery+facts&hl=bn&gl=IN&ceid=IN:bn",
}

# =========================
# ২. Blogger OAuth ও ডুপ্লিকেট চেক
# =========================
def get_blogger_token():
    r = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": os.environ["BLOGGER_CLIENT_ID"].strip(),
            "client_secret": os.environ["BLOGGER_CLIENT_SECRET"].strip(),
            "refresh_token": os.environ["BLOGGER_REFRESH_TOKEN"].strip(),
            "grant_type": "refresh_token",
        },
        timeout=20,
    )
    r.raise_for_status()
    return r.json()["access_token"]

def get_recent_titles(access_token, blog_id):
    try:
        r = requests.get(
            f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts?maxResults=25&fields=items(title)",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=20,
        )
        if r.status_code == 200:
            return [item.get("title", "").lower() for item in r.json().get("items", [])]
    except Exception:
        pass
    return []

# =========================
# ৩. খবর সংগ্রহ (RSS)
# =========================
def pick_fresh_topic(recent_titles):
    cats = list(CATEGORIES.keys())
    random.shuffle(cats)
    for cat in cats:
        feed = feedparser.parse(CATEGORIES[cat])
        for entry in feed.entries[:10]:
            title = entry.get("title", "").split(" - ")[0].strip()
            summary = BeautifulSoup(entry.get("summary", ""), "html.parser").get_text(" ", strip=True)
            if not title:
                continue
            # ডুপ্লিকেট চেক
            words = set(title.lower().split())
            is_dup = any(len(words.intersection(set(rt.split()))) >= 4 for rt in recent_titles)
            if not is_dup:
                return cat, title, summary[:400]
    return "Explainers", "আধুনিক প্রযুক্তির অজানা দিক", "সাধারণ বিজ্ঞান ও জীবনযাত্রার ব্যাখ্যা।"

# =========================
# ৪. স্মার্ট মাল্টি-AI ইঞ্জিন (অটো-মডেল ডিটেক্ট)
# =========================
def build_prompt(category, topic_title, topic_summary):
    return f"""তুমি 'The Daily Insight' বাংলা নিউজ পোর্টালের একজন অভিজ্ঞ ও নিরপেক্ষ সাংবাদিক।
নিচের বিষয়টির ওপর একটি সমৃদ্ধ, পাঠকপ্রিয় ও নির্ভুল বাংলা আর্টিকেল লেখো।

ক্যাটাগরি: {category}
বিষয়: {topic_title}
সংক্ষিপ্ত তথ্য: {topic_summary}

কঠোর নিয়মাবলী:
1. সম্পূর্ণ স্বাভাবিক ও প্রাঞ্জল বাংলায় লিখবে। কোনো রোবটিক ভূমিকা দেবে না।
2. আঞ্চলিক বা প্রতিবেশী দেশ সংক্রান্ত যেকোনো প্রসঙ্গে সম্পূর্ণ নিরপেক্ষ ও ভদ্র ভাষা । ('প্রতিবেশী দেশ' বা স্বাভাবিক নাম) ব্যবহার করবে না; কোনো উসকানিমূলক শব্দ নয়।
3. HTML ফরম্যাটে আর্টিকেল দেবে। প্রতিটি সাব-হেডিংয়ে অবশ্যই এই ডার্ক স্টাইল ব্যবহার করবে:
   <h2 style="color:#111827; border-left:4px solid #dc2626; padding-left:10px; margin-top:22px; font-size:20px;">সাব-হেডিং</h2>
4. ৩-৪টি অনুচ্ছেদ, বুলেট পয়েন্ট এবং শেষে একটি সংক্ষিপ্ত উপসংহার দেবে।

শুধু নিচের JSON ফরম্যাটে উত্তর দাও (বাইরে কোনো টেক্সট নয়):
{{
  "title": "আকর্ষণীয় বাংলা শিরোনাম",
  "html_content": "<p>...</p><h2 style=\\"...\\">...</h2><p>...</p>",
  "entity_name": "খবরের মূল ব্যক্তি, সিনেমা বা গেমের ইংরেজি নাম (না থাকলে ফাঁকা রাখো)",
  "image_prompt": "ছবির জন্য পরিষ্কার ইংরেজি বর্ণনা (10-15 words, photorealistic, editorial style, no text)"
}}"""

def call_gemini(prompt):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None, None
    try:
        m_resp = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={key}", timeout=15)
        if m_resp.status_code != 200:
            return None, None
        models = [
            m["name"].replace("models/", "")
            for m in m_resp.json().get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in m["name"].lower()
        ]
        for model in models[:3]:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=35,
            )
            if r.status_code == 200:
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                return text, f"Gemini ({model})"
    except Exception as e:
        print(f"[GEMINI_SKIP] {e}")
    return None, None

def call_groq(prompt):
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        return None, None
    try:
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        m_resp = requests.get("https://api.groq.com/openai/v1/models", headers=headers, timeout=15)
        if m_resp.status_code != 200:
            return None, None
        models = [m["id"] for m in m_resp.json().get("data", []) if "llama" in m["id"].lower() or "qwen" in m["id"].lower()]
        for model in models[:3]:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers=headers,
                json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.6},
                timeout=35,
            )
            if r.status_code == 200:
                return r.json()["choices"][0]["message"]["content"], f"Groq ({model})"
    except Exception as e:
        print(f"[GROQ_SKIP] {e}")
    return None, None

def call_openrouter(prompt):
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        return None, None
    try:
        r = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={"model": "openrouter/free", "messages": [{"role": "user", "content": prompt}]},
            timeout=45,
        )
        if r.status_code == 200:
            data = r.json()
            return data["choices"][0]["message"]["content"], f"OpenRouter ({data.get('model', 'free')})"
    except Exception as e:
        print(f"[OPENROUTER_SKIP] {e}")
    return None, None

def generate_article(category, topic_title, topic_summary):
    prompt = build_prompt(category, topic_title, topic_summary)
    for fn in (call_gemini, call_groq, call_openrouter):
        raw, engine = fn(prompt)
        if raw:
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                try:
                    parsed = json.loads(match.group(0))
                    if parsed.get("title") and parsed.get("html_content"):
                        return parsed, engine
                except Exception:
                    pass
    raise RuntimeError("কোনো AI মডেল থেকে সঠিক আর্টিকেল পাওয়া যায়নি।")

# =========================
# ৫. জিরো-কপিরাইট স্মার্ট ইমেজ ইঞ্জিন
# =========================
def smart_frame_16_9(img_bytes):
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    target_w, target_h = 1200, 675
    bg = img.resize((target_w, target_h), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(18))
    img.thumbnail((target_w, target_h), Image.Resampling.LANCZOS)
    x = (target_w - img.width) // 2
    y = (target_h - img.height) // 2
    bg.paste(img, (x, y))
    out = io.BytesIO()
    bg.save(out, format="JPEG", quality=82, optimize=True)
    return out.getvalue()

def create_branded_fallback(category):
    img = Image.new("RGB", (1200, 675), color=(17, 24, 39))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 1200, 14], fill=(220, 38, 38))
    draw.rectangle([0, 661, 1200, 675], fill=(220, 38, 38))
    draw.text((80, 260), "THE DAILY INSIGHT", fill=(255, 255, 255))
    draw.text((80, 320), f"CATEGORY: {category.upper()}", fill=(248, 113, 113))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)
    return out.getvalue()

def get_article_image(category, entity_name, image_prompt):
    # ধাপ ১: Sports বা Movies-এ নির্দিষ্ট ব্যক্তি/নাম থাকলে Wikipedia আসল ছবি
    if entity_name and category in ("Sports", "Movies"):
        try:
            r = requests.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "titles": entity_name,
                    "prop": "pageimages",
                    "format": "json",
                    "pithumbsize": 1000,
                    "redirects": 1,
                },
                headers={"User-Agent": "TheDailyInsightBot/2.0"},
                timeout=15,
            )
            pages = r.json().get("query", {}).get("pages", {})
            for p in pages.values():
                src = p.get("thumbnail", {}).get("source")
                if src:
                    return f'<div style="text-align:center;margin-bottom:18px;"><img src="{src}" alt="{entity_name}" style="max-width:100%;border-radius:10px;"/><p style="font-size:12px;color:#6b7280;margin-top:4px;">ছবি: Wikimedia Commons</p></div>', "Wikipedia"
        except Exception as e:
            print(f"[WIKI_IMG_SKIP] {e}")

    # ধাপ ২: Hugging Face Router (FLUX.1-schnell)
    hf_key = os.environ.get("HF_API_KEY", "").strip()
    if hf_key and image_prompt:
        try:
            r = requests.post(
                "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
                headers={"Authorization": f"Bearer {hf_key}"},
                json={"inputs": image_prompt},
                timeout=45,
            )
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                framed = smart_frame_16_9(r.content)
                b64 = base64.b64encode(framed).decode("utf-8")
                return f'<div style="text-align:center;margin-bottom:18px;"><img src="data:image/jpeg;base64,{b64}" alt="{category}" style="width:100%;border-radius:10px;"/></div>', "HuggingFace FLUX"
        except Exception as e:
            print(f"[HF_IMG_SKIP] {e}")

    # ধাপ ৩: নিরাপদ ব্র্যান্ডেড ফলব্যাক কার্ড
    fb = create_branded_fallback(category)
    b64 = base64.b64encode(fb).decode("utf-8")
    return f'<div style="text-align:center;margin-bottom:18px;"><img src="data:image/jpeg;base64,{b64}" alt="The Daily Insight" style="width:100%;border-radius:10px;"/></div>', "Branded Fallback"

# =========================
# ৬. ব্লগার পাবলিশ ও টেলিগ্রাম
# =========================
def publish_to_blogger(access_token, blog_id, title, content_html, category):
    r = requests.post(
        f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts/",
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
        json={"kind": "blogger#post", "title": title, "content": content_html, "labels": [category]},
        timeout=30,
    )
    r.raise_for_status()
    return r.json().get("url", "")

def notify_telegram(msg):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tok and cid:
        requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", json={"chat_id": cid, "text": msg}, timeout=15)

def main():
    blog_id = os.environ["BLOGGER_BLOG_ID"].strip()
    token = get_blogger_token()
    recent = get_recent_titles(token, blog_id)

    category, topic_title, topic_summary = pick_fresh_topic(recent)
    print(f"[TOPIC] {category} | {topic_title}")

    article, ai_engine = generate_article(category, topic_title, topic_summary)
    print(f"[AI_OK] {ai_engine}")

    img_html, img_source = get_article_image(category, article.get("entity_name", ""), article.get("image_prompt", ""))
    print(f"[IMG_OK] {img_source}")

    full_html = img_html + article["html_content"]
    post_url = publish_to_blogger(token, blog_id, article["title"], full_html, category)
    print(f"[PUBLISHED] {post_url}")

    notify_telegram(
        f"🚀 Daily-Insight-pro-V2 নতুন পোস্ট!\n\n"
        f"📌 শিরোনাম: {article['title']}\n"
        f"📂 ক্যাটাগরি: {category}\n"
        f"🤖 AI: {ai_engine}\n"
        f"🖼️ ছবি: {img_source}\n"
        f"🔗 লিংক: {post_url}"
    )

if __name__ == "__main__":
    main()
            
