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

BASE_SCHEDULE = """
БАЗОВИЙ ГРАФІК РУХУ ПО СТАНЦІЇ ВЕРХІВЦЕВЕ (чинний з 26.12.2026):

Напрямок Дніпро / Горяїнове (через Кам'янське):
- №6008 П'ятихатки — Дніпро-Головний: приб. 05:56, відпр. 05:57 (щоденно)
- №6018 П'ятихатки — Горяїнове: приб. 09:31, відпр. 09:33 (щоденно)
- №6022 Кривий Ріг-Головний — Дніпро-Головний: приб. 13:24, відпр. 13:29 (щоденно)
- №6038 П'ятихатки — Дніпро-Головний: приб. 17:37, відпр. 17:39 (щоденно)

Напрямок П'ятихатки:
- №6005 Дніпро-Головний — П'ятихатки: приб. 06:31, відпр. 06:33 (щоденно)
- №6015 Дніпро-Головний — П'ятихатки: приб. 10:21, відпр. 10:22 (щоденно)
- №6037 Дніпро-Головний — П'ятихатки: приб. 19:16, відпр. 19:18 (щоденно)

Напрямок Кривий Ріг:
- №6027 Горяїнове (Дніпро) — Кривий Ріг-Головний: приб. 14:47, відпр. 14:50 (щоденно)

ЧИННІ ПОСТІЙНІ ОБМЕЖЕННЯ (з 26.12.2026 до відміни):
- №6016 П'ятихатки — Горяїнове (раніше 06:45) — тимчасово скасовано.
- №6043 Дніпро-Головний — П'ятихатки (раніше 22:03) — обмежено маршрут до станції Кам'янське-Пасажирське (до Верхівцевого не курсує).
"""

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

def fetch_url(url, timeout=15):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")

def get_uz_channel_updates(limit=30):
    url = "https://" + "t.me" + "/s/UZprymisky"
    try:
        html = fetch_url(url, timeout=12)
        blocks = re.findall(
            r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
            html,
            re.DOTALL
        )
        keywords = ["верхівцев", "дніпр", "п'ятихат", "пятихат", "крив", "кам'янськ", "камянськ", "придніпров", "6005", "6008", "6015", "6016", "6018", "6022", "6027", "6037", "6038", "6043"]
        relevant = []
        for b in blocks[-limit:]:
            clean = re.sub(r"<br\s*/?>", "\n", b)
            clean = re.sub(r"<[^>]+>", "", clean).strip()
            low = clean.lower()
            if any(k in low for k in keywords):
                relevant.append(clean[:700])
        return "\n---\n".join(relevant[-10:])
    except Exception as e:
        print("UZ channel fetch error:", e)
        return ""

def find_fast_model():
    host = "generativelanguage" + ".googleapis.com"
    list_url = "https://" + host + "/v1beta/models?key=" + GEMINI_API_KEY
    bad_words = ["tts", "audio", "image", "vision", "embedding", "aqa", "learnlm", "2.5-pro", "omni"]
    try:
        raw = fetch_url(list_url, timeout=12)
        data = json.loads(raw)
        lite_models = []
        flash_models = []
        for m in data.get("models", []):
            name = m.get("name", "").replace("models/", "")
            low = name.lower()
            methods = m.get("supportedGenerationMethods", [])
            if "generateContent" in methods and "flash" in low:
                if not any(b in low for b in bad_words):
                    if "lite" in low:
                        lite_models.append(name)
                    else:
                        flash_models.append(name)
        chosen = lite_models[0] if lite_models else (flash_models[0] if flash_models else "gemini-2.5-flash-lite")
        print("Selected fast model:", chosen)
        return chosen
    except Exception as e:
        print("Model list error:", e)
    return "gemini-2.5-flash-lite"

def ask_gemini(prompt):
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is empty!")
    model_name = find_fast_model()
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
        with urllib.request.urlopen(req, timeout=60) as resp:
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
    updates = get_uz_channel_updates(limit=30)
    channel_link = "https://" + "t.me" + "/nashe_verkhivtsevo"

    prompt = f"""Ти адміністратор міського Telegram-каналу міста Верхівцеве (Дніпропетровська область) «НАШЕ ВЕРХІВЦЕВЕ».
Склади точний, структурований пост із розкладом приміських електричок по станції Верхівцеве на завтра, {tomorrow_display}.

ІНСТРУКЦІЯ:
1. Візьми за основу ПОВНИЙ БАЗОВИЙ ГРАФІК нижче (всі 8 діючих поїздів по 3 напрямках).
2. Уважно звір його зі свіжими повідомленнями каналу «Укрзалізниця: приміські поїзди» нижче. Якщо у свіжих повідомленнях є нове скасування, затримка або зміна маршруту саме на {tomorrow_display} — обов'язково познач це біля відповідного поїзда та додай у блок «⚠️ Важливі зміни та скасування:».
3. Почни із заголовка: «🚆 Актуальний розклад руху приміських електричок по станції Верхівцеве на завтра, {tomorrow_display}»
4. Оформи 3 напрямки з емодзі (кожен поїзд з нового рядка через символ ▪):
   ➡️ Напрямок Дніпро / Горяїнове (через Кам'янське):
   ⬅️ Напрямок П'ятихатки:
   ↙️ Напрямок Кривий Ріг:
5. Окремим блоком «⚠️ Важливі зміни та скасування:» перелічи чинні постійні скасування/обмеження (№6016, №6043) та будь-які нові зміни на завтра з повідомлень УЗ.
6. СУВОРО ЗАБОРОНЕНО вживати звертання типу «рідні», «любі», «дорогі», «землячки»!
7. СУВОРО ЗАБОРОНЕНО ставити питання підписникам у кінці посту!
8. Не використовуй Markdown-зірочки (**) чи решітки (#), пиши чистим текстом з емодзі.
9. В самому кінці обов'язково додай рівно цей рядок:
👉 Підписатися на НАШЕ ВЕРХІВЦЕВЕ: {channel_link}

{BASE_SCHEDULE}

Свіжі офіційні повідомлення «Укрзалізниця: приміські поїзди»:
{updates if updates else "Додаткових оперативних скасувань у стрічці УЗ немає."}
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
