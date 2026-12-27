import os
import json
import re
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta

BOT_TOKEN = (os.environ.get("BOT_TOKEN") or "").strip()
GEMINI_API_KEY = (os.environ.get("GEMINI_API_KEY") or "").strip()
CHANNEL_ID = "@nashe_verkhivtsevo"
STATE_FILE = "state.json"

KYIV_TZ = timezone(timedelta(hours=2))

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def fetch_url(url, timeout=12, encoding="utf-8"):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode(encoding, errors="ignore")

def get_poezdato_timetable():
    url = "https://" + "poezdato" + ".net/raspisanie-po-stantsii/verhovtsevo/elektrichki/"
    try:
        html = fetch_url(url, timeout=8, encoding="utf-8")
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.DOTALL | re.IGNORECASE)
        parsed = []
        for r in rows:
            cols = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.DOTALL | re.IGNORECASE)
            clean_cols = []
            for c in cols:
                txt = re.sub(r"<[^>]+>", " ", c)
                txt = re.sub(r"\s+", " ", txt).strip()
                if txt:
                    clean_cols.append(txt)
            if len(clean_cols) >= 3 and any(char.isdigit() for char in clean_cols[0]):
                parsed.append(" | ".join(clean_cols))
        return "\n".join(parsed[:40])
    except Exception as e:
        print("Poezdato fetch error:", e)
        return ""

def get_uz_channel_updates(limit=30):
    url = "https://" + "t.me" + "/s/UZprymisky"
    try:
        html = fetch_url(url, timeout=12, encoding="utf-8")
        blocks = re.findall(
            r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
            html,
            re.DOTALL
        )
        keywords = ["верхівцев", "дніпр", "п'ятихат", "пятихат", "крив", "кам'янськ", "камянськ", "придніпров"]
        relevant = []
        for b in blocks[-limit:]:
            clean = re.sub(r"<br\s*/?>", "\n", b)
            clean = re.sub(r"<[^>]+>", "", clean).strip()
            low = clean.lower()
            if any(k in low for k in keywords):
                relevant.append(clean)
        return "\n---\n".join(relevant[-10:])
    except Exception as e:
        print("UZ channel fetch error:", e)
        return ""

def find_working_model():
    host = "generativelanguage" + ".googleapis.com"
    list_url = "https://" + host + "/v1beta/models?key=" + GEMINI_API_KEY
    bad_words = ["tts", "audio", "image", "vision", "embedding", "aqa", "learnlm", "2.5-pro"]
    try:
        raw = fetch_url(list_url, timeout=12)
        data = json.loads(raw)
        candidates = []
        for m in data.get("models", []):
            name = m.get("name", "").replace("models/", "")
            low = name.lower()
            methods = m.get("supportedGenerationMethods", [])
            if "generateContent" in methods and "flash" in low:
                if not any(b in low for b in bad_words):
                    candidates.append(name)
        print("Text flash models:", candidates)
        if candidates:
            return candidates[0]
    except Exception as e:
        print("Model list error:", e)
    return "gemini-2.5-flash"

def ask_gemini(prompt):
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is empty!")
    model_name = find_working_model()
    host = "generativelanguage" + ".googleapis.com"
    path = "/v1beta/models/" + model_name + ":generateContent?key=" + GEMINI_API_KEY
    url = "https://" + host + path
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2}
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            return res["candidates"][0]["content"]["parts"][0]["text"].strip()
    except urllib.error.HTTPError as e:
        print("Gemini HTTP", e.code, e.read().decode("utf-8", errors="ignore"))
        raise

def send_telegram(text):
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is empty!")
    host = "api.telegram" + ".org"
    url = "https://" + host + "/bot" + BOT_TOKEN + "/sendMessage"
    chunks = [text[i:i+3900] for i in range(0, len(text), 3900)]
    for part in chunks:
        payload = {
            "chat_id": CHANNEL_ID,
            "text": part,
            "disable_web_page_preview": True
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            print("Telegram HTTP", e.code, e.read().decode("utf-8", errors="ignore"))
            raise

def build_train_post(tomorrow_display):
    timetable = get_poezdato_timetable()
    updates = get_uz_channel_updates(limit=30)
    channel_link = "https://" + "t.me" + "/nashe_verkhivtsevo"

    prompt = f"""Ти адміністратор міського Telegram-каналу міста Верхівцеве (Дніпропетровська область) «НАШЕ ВЕРХІВЦЕВЕ».
Склади компактний, чіткий та зручний розклад руху приміських електричок по станції Верхівцеве на завтра, {tomorrow_display}, з урахуванням усіх змін та скасувань. Весь текст має вкладатися у 3200 символів!

ПРАВИЛА:
- Жива, природна українська мова.
- Почни із заголовка: «🚆 Розклад електричок по станції Верхівцеве на завтра, {tomorrow_display}»
- Розділи рейси на 3 напрямки з емодзі:
  ➡️ Напрямок Дніпро (через Кам'янське)
  ⬅️ Напрямок П'ятихатки
  ↙️ Напрямок Кривий Ріг
- Для кожного поїзда вкажи: номер, маршрут, час по Верхівцевому та дні курсування.
- Окремим блоком «⚠️ Актуальні зміни та скасування:» винеси всі скасування або зміни маршрутів з офіційних даних нижче (якщо змін немає — напиши, що рейси курсують за плановим графіком).
- СУВОРО ЗАБОРОНЕНО вигадувати номери поїздів або час, яких немає в даних нижче!
- СУВОРО ЗАБОРОНЕНО ставити питання підписникам у кінці посту!
- Не використовуй Markdown-зірочки (**) чи решітки (#), пиши чистим текстом з емодзі.
- В самому кінці обов'язково додай рівно цей рядок:
👉 Підписатися на НАШЕ ВЕРХІВЦЕВЕ: {channel_link}

Таблиця електричок по станції Верхівцеве:
{timetable if timetable else "Таблиця тимчасово не завантажилась, спирайся лише на офіційні повідомлення каналу УЗ нижче."}

Останні офіційні повідомлення «Укрзалізниця: приміські поїзди» по регіону:
{updates if updates else "Свіжих повідомлень про додаткові скасування по напрямку немає."}
"""
    return ask_gemini(prompt)

def main():
    now = datetime.now(KYIV_TZ)
    tomorrow = now + timedelta(days=1)
    today_str = now.strftime("%Y-%m-%d")
    tomorrow_display = tomorrow.strftime("%d.%m.%Y")
    current_minutes = now.hour * 60 + now.minute
    state = load_state()

    is_manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
    train_key = f"train_{today_str}"

    if is_manual or (1200 <= current_minutes <= 1255 and not state.get(train_key)):
        text = build_train_post(tomorrow_display)
        send_telegram(text)
        state[train_key] = True
        save_state(state)
        print("Train schedule sent for", tomorrow_display)
        return

    print(f"No train post needed at {now.strftime('%H:%M')} Kyiv time.")

if __name__ == "__main__":
    main()
