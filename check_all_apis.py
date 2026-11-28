import os
import requests
import json

print("===== V2 ALL API CHECK START =====")

# 1. TELEGRAM CHECK
print("\n--- 1. TELEGRAM ---")
try:
    bot = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not bot or not chat:
        print("FAILED: Telegram Token / Chat ID Missing")
    else:
        url = f"https://api.telegram.org/bot{bot}/sendMessage"
        r = requests.get(url, params={"chat_id": chat, "text": "V2 Test: Telegram OK ✅"}, timeout=15)
        print("Telegram Status:", r.status_code)
        print("Telegram Result:", "PASS ✅" if r.status_code == 200 else "FAIL ❌")
except Exception as e:
    print("Telegram FAIL ❌:", e)

# 2. GEMINI CHECK
print("\n--- 2. GEMINI ---")
try:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        print("FAILED: Gemini Key Missing")
    else:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}"
        data = {"contents": [{"parts": [{"text": "Say 'Gemini OK' in Bengali"}]}]}
        r = requests.post(url, json=data, timeout=30)
        print("Gemini Status:", r.status_code)
        if r.status_code == 200:
            print("Gemini Result: PASS ✅")
            print("Gemini Reply:", r.json()['candidates'][0]['content']['parts'][0]['text'][:100])
        else:
            print("Gemini Result: FAIL ❌", r.text[:300])
except Exception as e:
    print("Gemini FAIL ❌:", e)

# 3. GROQ CHECK
print("\n--- 3. GROQ ---")
try:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        print("FAILED: Groq Key Missing")
    else:
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        data = {"model": "llama-3.1-8b-instant", "messages": [{"role": "user", "content": "Say Groq OK"}]}
        r = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=data, timeout=30)
        print("Groq Status:", r.status_code)
        print("Groq Result:", "PASS ✅" if r.status_code == 200 else "FAIL ❌ " + r.text[:300])
except Exception as e:
    print("Groq FAIL ❌:", e)

# 4. OPENROUTER CHECK
print("\n--- 4. OPENROUTER ---")
try:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        print("FAILED: OpenRouter Key Missing")
    else:
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        data = {"model": "meta-llama/llama-3.1-8b-instruct", "messages": [{"role": "user", "content": "Say OpenRouter OK"}]}
        r = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=data, timeout=30)
        print("OpenRouter Status:", r.status_code)
        print("OpenRouter Result:", "PASS ✅" if r.status_code == 200 else "FAIL ❌ " + r.text[:300])
except Exception as e:
    print("OpenRouter FAIL ❌:", e)

# 5. BLOGGER CHECK - Only Token Check, No Post
print("\n--- 5. BLOGGER ---")
try:
    cid = os.environ.get("BLOGGER_CLIENT_ID")
    csec = os.environ.get("BLOGGER_CLIENT_SECRET")
    rtoken = os.environ.get("BLOGGER_REFRESH_TOKEN")
    blog_id = os.environ.get("BLOGGER_BLOG_ID")
    print("Blogger Blog ID Present:", "YES" if blog_id else "NO")
    if not cid or not csec or not rtoken:
        print("FAILED: Blogger Secrets Missing")
    else:
        # Get New Access Token
        token_url = "https://oauth2.googleapis.com/token"
        payload = {"client_id": cid, "client_secret": csec, "refresh_token": rtoken, "grant_type": "refresh_token"}
        r = requests.post(token_url, data=payload, timeout=20)
        print("Blogger Token Status:", r.status_code)
        if r.status_code == 200:
            print("Blogger Result: PASS ✅ - Token is Working")
            access = r.json().get("access_token")
            # Check Blog Info
            blog_url = f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}?key={cid}"
            headers = {"Authorization": f"Bearer {access}"}
            br = requests.get(f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}", headers=headers, timeout=20)
            print("Blogger Blog Check:", br.status_code, "PASS ✅" if br.status_code == 200 else "FAIL ❌")
        else:
            print("Blogger Result: FAIL ❌", r.text[:400])
except Exception as e:
    print("Blogger FAIL ❌:", e)

print("\n===== V2 ALL API CHECK FINISH =====")
