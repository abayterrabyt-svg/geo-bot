import telebot
import requests
import time
import os
import uuid
from bs4 import BeautifulSoup
from ddgs import DDGS

def _require_env(key):
    value = os.environ.get(key)
    if not value:
        raise EnvironmentError(f"\n\n❌ Переменная окружения '{key}' не найдена в Secrets!\n")
    return value

TELEGRAM_TOKEN = _require_env("TELEGRAM_TOKEN")
DIFY_API_KEY = _require_env("DIFY_API_KEY")
SERPER_API_KEY = os.environ.get("SERPER_API_KEY")
DIFY_API_URL = "https://api.dify.ai/v1/workflows/run"
YOUR_CHAT_ID = "408197020"

bot = telebot.TeleBot(TELEGRAM_TOKEN)

if not hasattr(bot, 'global_history'):
    bot.global_history = set()
bot.last_check_time = None
bot.last_found_url = None

# === ТЕПЕРЬ МЕНЮ НАМЕРТВО ЗАКРЕПЛЕНО ВНИЗУ ЭКРАНА ===
def main_keyboard():
    markup = telebot.types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn_search = telebot.types.KeyboardButton("🔍 Искать новости")
    btn_status = telebot.types.KeyboardButton("📊 Статус")
    btn_clear = telebot.types.KeyboardButton("🗑 Сбросить историю")
    markup.add(btn_search, btn_status)
    markup.add(btn_clear)
    return markup

SEARCH_QUERIES = [
    "геологоразведка ТПИ Казахстан новости 2026",
    "подземное колонковое бурение скважин РК",
    "стандарты KAZRC запасы золото медь",
    "горнорудная промышленность недра Казахстан"
]

SKIP_DOMAINS = ["youtube.com", "instagram.com", "facebook.com", "wikipedia.org", "tiktok.com"]
TARGET_WORDS = ["геолог", "бурен", "скважин", "месторожден", "рудник", "шахта", "тпи", "kazrc", "золото", "медь"]
STOP_WORDS  = ["нефть", "газ", "нефтян", "газов", "кашаган", "тенгиз", "бензин"]
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

def _check_article(url):
    if url in bot.global_history:
        return False
    if any(d in url for d in SKIP_DOMAINS):
        return False
    try:
        res = requests.get(url, headers=HEADERS, timeout=6)
        if res.status_code != 200:
            return False
        text = BeautifulSoup(res.text, 'html.parser').get_text().lower()
        if any(w in text for w in STOP_WORDS):
            return False
        if any(w in text for w in TARGET_WORDS):
            bot.global_history.add(url)
            return True
    except:
        pass
    return False

def _serper_search():
    if not SERPER_API_KEY:
        return None
    print("🔎 Ищу через Serper (Google)...")
    headers = {"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"}
    for query in SEARCH_QUERIES:
        try:
            res = requests.post(
                "https://google.serper.dev/search",
                headers=headers,
                json={"q": query, "num": 10, "gl": "kz", "hl": "ru"},
                timeout=10
            )
            items = res.json().get("organic", [])
            for item in items:
                url = item.get("link", "")
                if url and _check_article(url):
                    print(f"✅ Serper нашёл: {url}")
                    return url
        except Exception as e:
            print(f"Ошибка Serper: {e}")
    return None

def _ddg_search():
    print("🔎 Ищу через DuckDuckGo (резерв)...")
    with DDGS() as ddgs:
        for query in SEARCH_QUERIES:
            try:
                results = ddgs.text(query, max_results=10) or []
                for r in results:
                    url = r.get('href', '')
                    if url and _check_article(url):
                        print(f"✅ DDG нашёл: {url}")
                        return url
            except:
                continue
    return None

def global_internet_search():
    return _serper_search() or _ddg_search()

def send_to_dify(news_url):
    headers = {"Authorization": f"Bearer {DIFY_API_KEY}", "Content-Type": "application/json"}
    data = {"inputs": {"url": news_url}, "response_mode": "blocking", "user": "replit_server"}
    try:
        response = requests.post(DIFY_API_URL, headers=headers, json=data, timeout=60)
        return response.json().get('data', {}).get('outputs', {}).get('text', 'Ошибка генерации')
    except Exception as e:
        return f"Ошибка связи с Dify: {e}"

def do_search(chat_id):
    bot.send_message(chat_id, "🔍 Проверяю мировые источники (без нефти и газа)...", reply_markup=main_keyboard())
    bot.last_check_time = time.strftime("%d.%m.%Y %H:%M:%S")
    news_url = global_internet_search()
    salt = str(uuid.uuid4())[:6]

    if news_url:
        bot.last_found_url = news_url
        bot.send_message(chat_id, f"🌍 Нашел свежий материал!\n{news_url}\n\nСвязываюсь с Dify для сборки поста...")
        ready_post = send_to_dify(news_url)
        bot.send_message(chat_id, f"{ready_post}\n\n⚡ _id: {salt}_", parse_mode="Markdown", reply_markup=main_keyboard())
    else:
        bot.send_message(chat_id, f"🔎 Новых материалов по ТПИ во всем интернете пока не найдено. Поищу еще раз позже.\n\n_id: {salt}_", reply_markup=main_keyboard())

def do_status(chat_id):
    last_check = bot.last_check_time or "ещё не было"
    last_url = bot.last_found_url or "ничего не найдено"
    processed = len(bot.global_history)
    text = (
        f"📊 *Статус бота*\n\n"
        f"🕒 Последняя проверка: `{last_check}`\n"
        f"🔗 В базе истории: `{processed} ссылок`\n"
        f"📰 Из них обработано ТПИ-статей: `{processed}`\n"
        f" Последняя находка:\n{last_url}"
    )
    bot.send_message(chat_id, text, parse_mode="Markdown", reply_markup=main_keyboard())

# Реакция на текстовые команды с кнопок нижней панели
@bot.message_handler(func=lambda msg: msg.text in ["🔍 Искать новости", "📊 Статус", "🗑 Сбросить историю"])
def handle_menu_buttons(message):
    if message.text == "🔍 Искать новости":
        do_search(message.chat.id)
    elif message.text == "📊 Статус":
        do_status(message.chat.id)
    elif message.text == "🗑 Сбросить историю":
        bot.global_history.clear()
        bot.last_found_url = None
        bot.send_message(message.chat.id, "🗑 История полностью очищена. База пуста.", reply_markup=main_keyboard())

@bot.message_handler(commands=['start', 'search', 'status'])
def cmd_handlers(message):
    if message.text == '/start':
        bot.send_message(message.chat.id, "👋 Бот запущен глобально. Панель управления прикреплена внизу экрана:", reply_markup=main_keyboard())
    elif message.text == '/search':
        do_search(message.chat.id)
    elif message.text == '/status':
        do_status(message.chat.id)

if __name__ == "__main__":
    import threading
    try:
        me = bot.get_me()
        print(f"✅ Бот подключён: @{me.username}")
    except Exception as e:
        print(f"❌ Ошибка токена: {e}")
        exit(1)

    t = threading.Thread(target=lambda: bot.infinity_polling())
    t.daemon = True
    t.start()

    while True:
        time.sleep(14400)
        try:
            print("⏰ Автоматический поиск по расписанию...")
            do_search(YOUR_CHAT_ID)
        except Exception as e:
            print(f"Ошибка автопроверки: {e}")