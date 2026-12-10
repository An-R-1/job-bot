# Бот вакансій

Надсилає в Telegram нові вакансії з DOU (досвід до 1 року, віддалено або Львів).

## Запуск на Railway
1. У Telegram: @BotFather → /newbot → скопіюй токен.
2. Залий `main.py`, `requirements.txt`, `README.md` у новий репозиторій на GitHub.
3. railway.com → увійди через GitHub → New Project → Deploy from GitHub repo.
4. Variables → `BOT_TOKEN` = токен.
5. Settings → Custom Start Command: `python main.py`
6. Напиши боту /start, він покаже твій ID → додай змінну `CHAT_ID`.
7. Додай Volume до сервісу (шлях `/data`), щоб після перезапуску не було повторів.

Токен не можна писати в код чи коміти.

## Налаштування
Списки `KEYWORDS`, `STOP_WORDS`, `LOCATIONS` на початку `main.py`.
