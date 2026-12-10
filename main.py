"""Telegram-бот: шукає вакансії на DOU і надсилає нові. Тільки стандартна бібліотека."""
import html
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

FEEDS = ["https://jobs.dou.ua/vacancies/feeds/?exp=0-1"]  # досвід до 1 року
CHECK_EVERY = 30 * 60  # секунд між перевірками
MAX_PER_CHECK = 10
LOCATIONS = ("віддалено", "львів")

# Які посади шукаємо (регулярні вирази, регістр не важливий)
KEYWORDS = [
    r"copywriter", r"копірайтер",
    r"chat[ -]?bot", r"чат[ -]?бот",
    r"no[ -]?code", r"n8n", r"zapier",
    r"python",
    r"wordpress", r"tilda", r"webflow", r"верстальник",
    r"\bqa\b", r"tester", r"тестувальник",
    r"support", r"help[ -]?desk", r"підтримк",
    r"sys(tem)?[ -]?admin", r"системн\w+ адмін",
    r"project coordinator", r"junior (pm\b|project manager)",
    r"assistant", r"асистент",
    r"data (entry|analyst)", r"excel",
    r"marketplace", r"маркетплейс",
    r"таргетолог", r"targetolog", r"media buyer",
    r"chat (operator|manager)", r"оператор чат",
]
# Що відкидаємо, навіть якщо слово вище збіглося
STOP_WORDS = [r"senior", r"\blead\b", r"\bhead\b", r"architect", r"content", r"контент", r"\bsmm\b"]

TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")
DATA_DIR = Path(os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "."))
SEEN_FILE = DATA_DIR / "seen.json"


def matches(title):
    position, sep, rest = title.rpartition(" в ")
    if not sep:
        return False
    places = [p.strip().lower() for p in rest.split(",")[1:]]
    if not any(loc in place for place in places for loc in LOCATIONS):
        return False
    if any(re.search(w, position, re.IGNORECASE) for w in STOP_WORDS):
        return False
    return any(re.search(w, position, re.IGNORECASE) for w in KEYWORDS)


def parse_feed(xml_bytes):
    jobs = []
    for item in ET.fromstring(xml_bytes).iter("item"):
        title = html.unescape(item.findtext("title", "")).replace("\xa0", " ").strip()
        link = item.findtext("link", "").split("?")[0].strip()
        if title and link:
            jobs.append((title, link))
    return jobs


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (job-bot)"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def api(method, **params):
    data = urllib.parse.urlencode(params).encode()
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    with urllib.request.urlopen(url, data=data, timeout=70) as response:
        return json.load(response)["result"]


def send(chat_id, text):
    api("sendMessage", chat_id=chat_id, text=text)


def load_seen():
    try:
        return set(json.loads(SEEN_FILE.read_text()))
    except (OSError, ValueError):
        return set()


def check(seen):
    """Надсилає нові вакансії. Повертає, скільки надіслано."""
    sent = 0
    for feed in FEEDS:
        for title, link in parse_feed(fetch(feed)):
            if sent >= MAX_PER_CHECK:
                return sent
            if link in seen or not matches(title):
                continue
            send(CHAT_ID, f"💼 {title}\n{link}")
            seen.add(link)
            SEEN_FILE.write_text(json.dumps(sorted(seen)))
            sent += 1
            time.sleep(1)
    return sent


def handle(update, seen):
    message = update.get("message") or {}
    chat_id = str(message.get("chat", {}).get("id", ""))
    text = message.get("text", "")
    if not chat_id:
        return
    if not CHAT_ID:
        send(chat_id, f"Твій CHAT_ID: {chat_id}\nДодай його у Variables на Railway.")
    elif chat_id != CHAT_ID:
        return  # бот відповідає тільки власнику
    elif text.startswith("/check"):
        if not check(seen):
            send(CHAT_ID, "Нових вакансій поки нема.")
    else:
        send(CHAT_ID, "Я надсилаю нові вакансії з DOU. /check — перевірити зараз.")


def main():
    if not TOKEN:
        raise SystemExit("Нема BOT_TOKEN у змінних середовища")
    seen, offset, next_check = load_seen(), 0, 0.0
    print("Бот запущений", flush=True)
    while True:
        try:
            if CHAT_ID and time.time() >= next_check:
                next_check = time.time() + CHECK_EVERY
                print("Надіслано:", check(seen), flush=True)
            # довге опитування: тримає зв'язок, щоб Railway не приспав бота
            for update in api("getUpdates", offset=offset, timeout=50):
                offset = update["update_id"] + 1
                handle(update, seen)
        except Exception as error:
            print("Помилка:", type(error).__name__, error, flush=True)
            time.sleep(10)


if __name__ == "__main__":
    main()
