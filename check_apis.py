import os
import requests

def check_blogger():
    cid = os.environ.get("BLOGGER_CLIENT_ID", "").strip()
    csec = os.environ.get("BLOGGER_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("BLOGGER_REFRESH_TOKEN", "").strip()
    bid = os.environ.get("BLOGGER_BLOG_ID", "").strip()

    if not all([cid, csec, rtok, bid]):
        return "❌ Blogger: কোনো একটি Secret ফাঁকা আছে"

    try:
        r = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": cid,
                "client_secret": csec,
                "refresh_token": rtok,
                "grant_type": "refresh_token",
            },
            timeout=20,
        )
        if r.status_code != 200:
            return f"❌ Blogger OAuth Failed (HTTP {r.status_code}): {r.text[:120]}"

        access_token = r.json().get("access_token")
        b = requests.get(
            f"https://www.googleapis.com/blogger/v3/blogs/{bid}",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=20,
        )
        if b.status_code == 200:
            blog_name = b.json().get("name", "Unknown")
            return f"✅ Blogger OK (Blog: {blog_name})"
        return f"❌ Blogger Blog ID Error (HTTP {b.status_code}): {b.text[:120]}"
    except Exception as e:
        return f"❌ Blogger Error: {e}"

def check_gemini():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return "❌ Gemini: Key ফাঁকা আছে"

    models = ["gemini-4-hydrogen", "gemini-2.5-flash", "gemini-2.0-flash"]
    last_err = ""
    for m in models:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={key}"
            r = requests.post(
                url,
                json={"contents": [{"parts": [{"text": "Say OK"}]}]},
                timeout=20,
            )
            if r.status_code == 200:
                return f"✅ Gemini OK (Working Model: {m})"
            last_err = f"{m} -> HTTP {r.status_code}"
        except Exception as e:
            last_err = f"{m} -> {e}"
    return f"❌ Gemini Failed ({last_err})"

def check_groq():
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        return "❌ Groq: Key ফাঁকা আছে"

    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": "Say OK"}],
                "max_tokens": 5,
            },
            timeout=20,
        )
        if r.status_code == 200:
            return "✅ Groq OK (llama-3.3-70b-versatile)"
        return f"❌ Groq Failed (HTTP {r.status_code}): {r.text[:120]}"
    except Exception as e:
        return f"❌ Groq Error: {e}"

def check_openrouter():
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        return "❌ OpenRouter: Key ফাঁকা আছে"

    try:
        r = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": "openrouter/free",
                "messages": [{"role": "user", "content": "Say OK"}],
                "max_tokens": 5,
            },
            timeout=25,
        )
        if r.status_code == 200:
            used_model = r.json().get("model", "openrouter/free")
            return f"✅ OpenRouter OK (Model: {used_model})"
        return f"❌ OpenRouter Failed (HTTP {r.status_code}): {r.text[:120]}"
    except Exception as e:
        return f"❌ OpenRouter Error: {e}"

def check_huggingface():
    key = os.environ.get("HF_API_KEY", "").strip()
    if not key:
        return "❌ Hugging Face: Key ফাঁকা আছে"

    try:
        r = requests.get(
            "https://huggingface.co/api/whoami-v2",
            headers={"Authorization": f"Bearer {key}"},
            timeout=20,
        )
        if r.status_code == 200:
            user = r.json().get("name", "Valid User")
            return f"✅ Hugging Face Token OK (User: {user})"
        return f"❌ Hugging Face Token Invalid (HTTP {r.status_code})"
    except Exception as e:
        return f"❌ Hugging Face Error: {e}"

def check_telegram(report_text):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not cid:
        return "❌ Telegram: Token বা Chat ID ফাঁকা আছে"

    try:
        r = requests.post(
            f"https://api.telegram.org/bot{tok}/sendMessage",
            json={"chat_id": cid, "text": report_text},
            timeout=20,
        )
        if r.status_code == 200:
            return "✅ Telegram OK (মেসেজ পাঠানো হয়েছে!)"
        return f"❌ Telegram Failed (HTTP {r.status_code}): {r.text[:120]}"
    except Exception as e:
        return f"❌ Telegram Error: {e}"

def main():
    print("====== API CHECK REPORT ======")
    results = [
        check_blogger(),
        check_gemini(),
        check_groq(),
        check_openrouter(),
        check_huggingface(),
    ]
    report = "🔍 Daily-Insight-pro-V2 API টেস্ট রিপোর্ট:\n\n" + "\n".join(results)
    tg_status = check_telegram(report)
    results.append(tg_status)

    for line in results:
        print(line)
    print("==============================")

if __name__ == "__main__":
    main()
            
