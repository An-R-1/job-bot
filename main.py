"""Telegram-бот: шукає вакансії на Robota.ua і надсилає нові. Тільки стандартна бібліотека."""
import html
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

# Пошуки на Robota.ua: (запит, фільтр). scheduleId=3 віддалено, cityId=2 Львів
REMOTE, LVIV = {"scheduleId": 3}, {"cityId": 2}
SEARCHES = [
    ("оператор чату", REMOTE),
    ("менеджер маркетплейсів", REMOTE),
    ("копірайтер", REMOTE),
    ("оператор комп'ютерного набору", REMOTE),
    ("технічна підтримка", REMOTE),
    ("віртуальний асистент", REMOTE),
    ("технічна підтримка", LVIV),
    ("системний адміністратор", LVIV),
    ("тестувальник", LVIV),
    ("маркетплейс", LVIV),
]
CHECK_EVERY = 30 * 60  # секунд між перевірками
MAX_PER_CHECK = 10
MAX_AGE_DAYS = 7  # старіші вакансії не показуємо

# Назва вакансії має містити щось із цього
KEYWORDS = [
    r"копірайт", r"копирайт", r"copywriter",
    r"чат", r"chat",
    r"маркетплейс", r"marketplace",
    r"підтримк", r"поддержк", r"support", r"help[ -]?desk",
    r"сис\w*[ -]?адмін", r"системн\w+ (адмін|админ)", r"sys(tem)?[ -]?admin",
    r"оператор (пк|комп|даних|баз|1[сc])", r"набору", r"data entry", r"excel",
    r"тестувальник", r"тестировщик", r"\bqa\b",
    r"віртуальн\w+ (асистент|помічник)", r"virtual assistant", r"асистент (проє?кт|менеджер)",
]
# Що відкидаємо, навіть якщо слово вище збіглося
STOP_WORDS = [
    r"senior", r"middle", r"\blead\b", r"\bhead\b", r"керівник", r"начальник", r"старш", r"провідн",
    r"таргет", r"target", r"media buy", r"content", r"контент", r"\bsmm\b", r"продаж", r"sales", r"водій",
    r"англ", r"english", r"німец", r"german", r"польськ", r"polish",
]
# Казино, ставки та 18+ не показуємо
BAD_TOPICS = r"gambling|betting|casino|i-?gaming|гемблінг|гемблинг|казино|беттинг|букмекер|18\+|dating|дейтинг|adult|chatter|чатер"
# Явна вимога досвіду від 1 року («досвід від 2 років», «3+ years of experience»)
YEARS = r"(?<![\d.,])[1-9]\+?\s*(?:-х\s*)?(?:рок|рік|р\.|год|лет|year)"
EXPERIENCE = rf"(?:досвід|опыт|experience)[^.;\n]{{0,40}}?{YEARS}|{YEARS}[^.;\n]{{0,40}}?(?:досвід|опыт|experience)"

TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")
DATA_DIR = Path(os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "."))
SEEN_FILE = DATA_DIR / "seen.json"


def matches(title, description):
    both = f"{title} {description}"
    if re.search(BAD_TOPICS, both, re.IGNORECASE) or re.search(EXPERIENCE, description, re.IGNORECASE):
        return False
    if any(re.search(w, title, re.IGNORECASE) for w in STOP_WORDS):
        return False
    return any(re.search(w, title, re.IGNORECASE) for w in KEYWORDS)


def fetch(url):
    headers = {
        "User-Agent": "job-bot/2.0 (+https://github.com/An-R-1/job-bot)",
        "Accept": "application/json",
    }
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def is_fresh(date):
    try:
        return datetime.fromisoformat(date) >= datetime.now() - timedelta(days=MAX_AGE_DAYS)
    except ValueError:
        return False


def search(query, extra):
    params = urllib.parse.urlencode({"keyWords": query, "count": 100, **extra})
    data = json.loads(fetch(f"https://api.rabota.ua/vacancy/search?{params}"))
    jobs = []
    for item in data["documents"]:
        date = str(item.get("date") or "")[:19]
        if not is_fresh(date):
            continue
        company_id = item.get("notebookId") or item.get("companyId") or 0
        title = html.unescape(item.get("name") or "")
        description = re.sub(r"<[^>]+>", " ", html.unescape(item.get("shortDescription") or ""))
        details = [item.get("companyName"), item.get("cityName")]
        if item.get("salary"):
            details.append(f"{item['salary']} грн")
        link = f"https://robota.ua/company{company_id}/vacancy{item['id']}"
        jobs.append((title, link, description, ", ".join(d for d in details if d), date))
    return jobs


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
    """Надсилає нові вакансії, найсвіжіші першими. Повертає (скільки, помилки)."""
    found, errors = {}, []
    for query, extra in SEARCHES:
        try:
            jobs = search(query, extra)
        except Exception as error:  # один пошук не повинен зупиняти інші
            message = f"Robota.ua: {type(error).__name__} {error}"
            if message not in errors:
                errors.append(message)
            print(query, message, flush=True)
            continue
        print(f"{query}: свіжих {len(jobs)}", flush=True)
        for title, link, description, details, date in jobs:
            if link not in seen and matches(title, description):
                place = "віддалено" if extra == REMOTE else "Львів"
                day = f"{date[8:10]}.{date[5:7]}"
                found[link] = (date, f"💼 {title}\n{details}\nФормат: {place} · від {day}\n{link}")
    sent = 0
    for link, (date, text) in sorted(found.items(), key=lambda x: x[1][0], reverse=True)[:MAX_PER_CHECK]:
        send(CHAT_ID, text)
        seen.add(link)
        SEEN_FILE.write_text(json.dumps(sorted(seen)))
        sent += 1
        time.sleep(1)
    return sent, errors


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
        send(CHAT_ID, "Перевіряю…")
        sent, errors = check(seen)
        report = f"Готово. Нових вакансій: {sent}."
        if errors:
            report += "\nНе відповіли:\n" + "\n".join(errors)
        send(CHAT_ID, report)
    else:
        send(CHAT_ID, "Я надсилаю нові вакансії з Robota.ua. /check — перевірити зараз.")


def main():
    if not TOKEN:
        raise SystemExit("Нема BOT_TOKEN у змінних середовища")
    seen, offset, next_check = load_seen(), 0, 0.0
    print("Бот запущений", flush=True)
    while True:
        try:
            if CHAT_ID and time.time() >= next_check:
                next_check = time.time() + CHECK_EVERY
                print("Надіслано:", check(seen)[0], flush=True)
            # довге опитування: тримає зв'язок, щоб Railway не приспав бота
            for update in api("getUpdates", offset=offset, timeout=50):
                offset = update["update_id"] + 1
                handle(update, seen)
        except Exception as error:
            print("Помилка:", type(error).__name__, error, flush=True)
            time.sleep(10)


if __name__ == "__main__":
    main()
