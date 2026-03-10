import os
import random

import pg8000
from dotenv import load_dotenv
from telebot import TeleBot, custom_filters, types
from telebot.handler_backends import State, StatesGroup
from telebot.storage import StateMemoryStorage

from info import Pg_database, Pg_host, Pg_port, Pg_user

load_dotenv()

TOKEN = os.getenv("TOKEN")
password = os.getenv("Pg_password")


# Функция для подключения к БД
def get_db_connection():
    try:
        conn = pg8000.connect(
            host=Pg_host,
            user=Pg_user,
            database=Pg_database,
            port=Pg_port,
        )
        return conn
    except Exception as e:
        print(f"Ошибка подключения к базе данных: {e}")
        return None


# Инициализация базы данных
def init_db():
    conn = get_db_connection()
    if conn is None:
        print("Не удалось подключиться к базе данных")
        return
    try:
        with conn.cursor() as cur:
            # Создание таблиц
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id BIGINT PRIMARY KEY,
                    user_name VARCHAR(50) NOT NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS words (
                    word_id SERIAL PRIMARY KEY,
                    english_word TEXT NOT NULL UNIQUE,
                    translations TEXT[] NOT NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS user_words (
                    user_words_id SERIAL PRIMARY KEY,
                    english_word TEXT NOT NULL,
                    translations TEXT[] NOT NULL,
                    user_id BIGINT REFERENCES users(user_id)
                )
            """)

            # Начальные слова
            initial_words = [
                ("Apple", ["яблоко", "груша", "огурец", "картофель"]),
                ("Banana", ["банан", "лимон", "апельсин", "виноград"]),
                ("Car", ["автомобиль", "велосипед", "автобус", "поезд"]),
                ("Dog", ["собака", "кошка", "лошадь", "корова"]),
                ("Cat", ["кот", "лев", "тигр", "волк"]),
                ("Book", ["книга", "ручка", "тетрадь", "карандаш"]),
                ("Pen", ["ручка", "лампа", "стул", "телефон"]),
                ("Tree", ["дерево", "цветок", "куст", "трава"]),
                ("Sun", ["солнце", "луна", "звезда", "планета"]),
                ("House", ["дом", "квартира", "офис", "магазин"]),
            ]
            for word, translations in initial_words:
                correct = translations[0]
                distractors = translations[1:]
                random.shuffle(distractors)
                final_translations = [correct] + distractors
                cur.execute(
                    """
                    INSERT INTO words (english_word, translations)
                    VALUES (%s, %s)
                    ON CONFLICT (english_word) DO NOTHING
                """,
                    (word, final_translations),
                )
        conn.commit()
    finally:
        if conn is not None:
            conn.close()


init_db()

state_storage = StateMemoryStorage()
bot = TeleBot(TOKEN, state_storage=state_storage)
known_users = []
userStep = {}


class Command:
    ADD_WORD = "Добавить слово ➕"
    DELETE_WORD = "Удалить слово🔙"
    NEXT = "Дальше ⏭"


class MyStates(StatesGroup):
    target_word = State()
    translate_word = State()
    another_words = State()


def add_user_to_db(user_id, username):
    conn = get_db_connection()
    if conn is None:
        print("Не удалось подключиться к базе данных")
        return
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (user_id, user_name)
                VALUES (%s, %s)
                ON CONFLICT (user_id) DO NOTHING
            """,
                (user_id, username),
            )
        conn.commit()
    finally:
        if conn is not None:
            conn.close()


def get_random_word(user_id):
    conn = get_db_connection()
    if conn is None:
        print("Не удалось подключиться к базе данных")
        return None
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT english_word, translations FROM words")
            common_words = cur.fetchall()

            cur.execute(
                """
                SELECT english_word, translations FROM user_words
                WHERE user_id = %s
            """,
                (user_id,),
            )
            user_words = cur.fetchall()

        all_words = common_words + user_words
        if not all_words:
            return None

        target_word, translations = random.choice(all_words)
        correct_translation = translations[0]
        other_translations = translations[1:]

        random.shuffle(other_translations)
        other_translations = other_translations[:3]

        return {
            "target_word": target_word,
            "correct_translation": correct_translation,
            "other_translations": other_translations,
        }
    finally:
        if conn is not None:
            conn.close()


@bot.message_handler(commands=["start", "cards"])
def create_cards(message):
    cid = message.chat.id
    uid = message.from_user.id
    username = message.from_user.username
    if cid not in known_users:
        known_users.append(cid)
        userStep[cid] = 0
        add_user_to_db(uid, username)
        bot.send_message(cid, "Привет! Давай изучать английский вместе")

    word_data = get_random_word(uid)
    if not word_data:
        bot.send_message(cid, "Нет доступных слов.")
        return

    markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    buttons = []

    target_word = word_data["target_word"]
    correct_translation = word_data["correct_translation"]
    other_translations = word_data["other_translations"]

    # Добавляем кнопки с вариантами перевода
    all_translations = [correct_translation] + other_translations
    random.shuffle(all_translations)
    for translation in all_translations:
        buttons.append(types.KeyboardButton(translation))

    # Кнопки управления
    next_btn = types.KeyboardButton(Command.NEXT)
    add_word_btn = types.KeyboardButton(Command.ADD_WORD)
    delete_word_btn = types.KeyboardButton(Command.DELETE_WORD)
    buttons.extend([next_btn, add_word_btn, delete_word_btn])
    markup.add(*buttons)

    greeting = f"Выбери перевод слова:{target_word}"
    bot.send_message(cid, greeting, reply_markup=markup, parse_mode="HTML")

    bot.set_state(uid, MyStates.target_word, cid)
    with bot.retrieve_data(uid, cid) as data:
        data["target_word"] = target_word
        data["translate_word"] = correct_translation
        data["other_words"] = other_translations
        data["buttons"] = buttons


@bot.message_handler(func=lambda message: message.text == Command.NEXT)
def next_cards(message):
    create_cards(message)


@bot.message_handler(func=lambda message: message.text == Command.DELETE_WORD)
def delete_word(message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    with bot.retrieve_data(user_id, chat_id) as data:
        target_word = data.get("target_word")
        if not target_word:
            bot.send_message(chat_id, "Нет слова для удаления!")
            return
        conn = get_db_connection()
        if conn is None:
            bot.send_message(chat_id, "Не удалось подключиться к базе данных")
            return
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM user_words
                    WHERE user_id = %s AND english_word = %s
                """,
                    (user_id, target_word),
                )
            conn.commit()
            bot.send_message(chat_id, f"Слово '{target_word}' удалено.")
        finally:
            conn.close()
    create_cards(message)  # сразу возвращаем новую карточку


@bot.message_handler(func=lambda message: message.text == Command.ADD_WORD)
def add_word(message):
    cid = message.chat.id
    userStep[cid] = 1
    bot.send_message(
        cid,
        "Введите новое слово и варианты перевода через запятую (пример: water,вода,жидкость,лед,океан)",
    )


@bot.message_handler(
    func=lambda message: userStep.get(message.chat.id) == 1, content_types=["text"]
)
def add_user_word(message):
    cid = message.chat.id
    user_id = message.from_user.id
    text = message.text.strip()
    try:
        parts = [t.strip() for t in text.split(",") if t.strip()]
        if len(parts) < 2:
            bot.send_message(
                cid,
                "Ошибка! Введите через запятую: английское слово, затем варианты перевода.",
            )
            return
        english_word = parts[0]
        translations = parts[1:]

        conn = get_db_connection()
        if conn is None:
            bot.send_message(cid, "Не удалось подключиться к базе данных")
            return
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT 1 FROM user_words WHERE user_id=%s AND english_word=%s
                """,
                    (user_id, english_word),
                )
                exists = cur.fetchone()
                if exists:
                    bot.send_message(cid, f"Это слово уже есть в ваших словах.")
                else:
                    cur.execute(
                        """
                        INSERT INTO user_words (english_word, translations, user_id)
                        VALUES (%s, %s, %s)
                    """,
                        (english_word, translations, user_id),
                    )
                    conn.commit()
                    bot.send_message(cid, f"Слово '{english_word}' успешно добавлено!")
        finally:
            conn.close()
        userStep[cid] = 0
        bot.send_message(cid, "Нажмите 'Дальше ⏭', чтобы продолжить!")
    except Exception as ex:
        bot.send_message(cid, f"Ошибка добавления слова: {ex}")
        userStep[cid] = 0


@bot.message_handler(
    func=lambda message: userStep.get(message.chat.id, 0) == 0, content_types=["text"]
)
def message_reply(message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    text = message.text.strip()
    with bot.retrieve_data(user_id, chat_id) as data:
        correct_translation = data.get("translate_word")
        buttons = data.get("buttons", [])

        # Проверка (регистр не имеет значения)
        if text.lower() == correct_translation.lower():
            hint = f"Отлично! {data['target_word']} → {correct_translation}"
        elif text in [Command.NEXT, Command.ADD_WORD, Command.DELETE_WORD]:
            # Эти сообщения уже обрабатываются своими хендлерами
            return
        else:
            hint = (
                f"Неправильно! Попробуй еще раз. Перевод слова {data['target_word']}?"
            )

        markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
        markup.add(*buttons)
        bot.send_message(chat_id, hint, reply_markup=markup)


bot.add_custom_filter(custom_filters.StateFilter(bot))

if __name__ == "__main__":
    print('Телеграмм-Бот "Переводчик" запущен')
    bot.infinity_polling(skip_pending=True)
