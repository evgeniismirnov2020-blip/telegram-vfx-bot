import json
import os
import re
from datetime import datetime, timedelta

import gspread
from google.oauth2.service_account import Credentials
from PIL import Image, ImageDraw, ImageFont
from telegram import Update, InputMediaPhoto
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)

TELEGRAM_TOKEN = "8411810559:AAEPYIJr6Ts23OmbjhVKtL0oLvd8m2noj6k"
GOOGLE_TABLE_URL = "https://docs.google.com/spreadsheets/d/13xmiVYLZnlUPRQ2yzHZUHjfDi_ojipuynXAOngJkEL0/edit?usp=sharing"

CHANNEL_ID = -1003057528641
OWNER_ID = 858383198

MESSAGE_FILE = "rating_message.json"
LAST_TEXT_FILE = "last_rating_text.txt"
LAST_PLACES_FILE = "last_places.json"
NEW_USERS_FILE = "new_users.json"
MOVEMENTS_FILE = "movements.json"
LAST_RATING_CORE_FILE = "last_rating_core.txt"

RATING_IMAGE_FILE = "rating.png"

FONT_TITLE = "RFDewiExtended-Ultrabold.ttf"
FONT_SUBTITLE = "RFDewiExtended-LightItalic.ttf"
FONT_ROW = "RFDewiExpanded-Bold.ttf"
FONT_SMALL = "RFDewiCondensed-Regular.ttf"
FONT_SCORE = "RFDewiExtended-Ultrabold.ttf"
FONT_FOOTER = "RFDewiCondensed-Regular.ttf"

NEW_BADGE_HOURS = 24
MOVEMENT_BADGE_HOURS = 24


def parse_place(value):
    text = str(value).strip()
    numbers = re.findall(r"\d+", text)

    if not numbers:
        return 0

    return int(numbers[0])


def parse_score(value):
    text = str(value).strip().replace(",", ".")
    numbers = re.findall(r"\d+(?:\.\d+)?", text)

    if not numbers:
        return 0

    number = float(numbers[0])

    if number.is_integer():
        return int(number)

    return number


def format_score(score):
    if isinstance(score, float) and score.is_integer():
        return str(int(score))

    return str(score)


def get_current_datetime_text():
    return datetime.now().strftime("%d.%m.%Y %H:%M")


def save_json(filename, data):
    with open(filename, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=4)


def load_json(filename, default):
    if not os.path.exists(filename):
        return default

    try:
        with open(filename, "r", encoding="utf-8") as file:
            return json.load(file)
    except Exception:
        return default


def save_text_file(filename, text):
    with open(filename, "w", encoding="utf-8") as file:
        file.write(text)


def load_text_file(filename):
    if not os.path.exists(filename):
        return None

    with open(filename, "r", encoding="utf-8") as file:
        return file.read()


def save_rating_message_id(message_id):
    save_json(MESSAGE_FILE, {"message_id": message_id})


def load_rating_message_id():
    data = load_json(MESSAGE_FILE, {})
    return data.get("message_id")


def save_last_rating_text(text):
    save_text_file(LAST_TEXT_FILE, text)


def load_last_rating_text():
    return load_text_file(LAST_TEXT_FILE)


def save_last_rating_core(text):
    save_text_file(LAST_RATING_CORE_FILE, text)


def load_last_rating_core():
    return load_text_file(LAST_RATING_CORE_FILE)


def save_last_places(places):
    save_json(LAST_PLACES_FILE, places)


def load_last_places():
    return load_json(LAST_PLACES_FILE, {})


def save_new_users(new_users):
    save_json(NEW_USERS_FILE, new_users)


def load_new_users():
    return load_json(NEW_USERS_FILE, {})


def save_movements(movements):
    save_json(MOVEMENTS_FILE, movements)


def load_movements():
    return load_json(MOVEMENTS_FILE, {})


rating_message_id = load_rating_message_id()

scopes = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly"
]

creds = Credentials.from_service_account_file(
    "credentials.json",
    scopes=scopes
)

client = gspread.authorize(creds)
sheet = client.open_by_url(GOOGLE_TABLE_URL).sheet1


def is_owner(update: Update):
    return update.effective_user and update.effective_user.id == OWNER_ID


def get_rating_rows():
    rows = sheet.get_all_records(
        expected_headers=["Место", "Имя", "Рейтинг"]
    )

    prepared_rows = []

    for row in rows:
        name = str(row["Имя"]).strip()

        if not name:
            continue

        score = parse_score(row["Рейтинг"])

        prepared_rows.append({
            "Имя": name,
            "Рейтинг": score,
            "Старое место": row["Место"]
        })

    prepared_rows.sort(
        key=lambda item: item["Рейтинг"],
        reverse=True
    )

    previous_score = None
    current_place = 0

    for index, row in enumerate(prepared_rows):
        score = row["Рейтинг"]

        if score != previous_score:
            current_place = index + 1

        row["Место"] = current_place
        previous_score = score

    return prepared_rows


def make_current_places():
    rows = get_rating_rows()
    places = {}

    for row in rows:
        name = str(row["Имя"]).strip()
        place = parse_place(row["Место"])

        if name:
            places[name] = place

    return places


def is_badge_active(saved_time, hours):
    try:
        first_seen = datetime.fromisoformat(saved_time)
    except Exception:
        return False

    now = datetime.now()
    return now - first_seen < timedelta(hours=hours)


def update_new_users(rows, old_places):
    new_users = load_new_users()
    now = datetime.now()
    current_names = []

    for row in rows:
        name = str(row["Имя"]).strip()
        current_names.append(name)

        if name not in old_places and name not in new_users:
            new_users[name] = now.isoformat()

    for name in list(new_users.keys()):
        if name not in current_names:
            del new_users[name]
            continue

        if not is_badge_active(new_users[name], NEW_BADGE_HOURS):
            del new_users[name]

    save_new_users(new_users)
    return new_users


def update_movements(rows, old_places):
    movements = load_movements()
    now = datetime.now()
    current_names = []

    for row in rows:
        name = str(row["Имя"]).strip()
        current_place = parse_place(row["Место"])
        current_names.append(name)

        if name not in old_places:
            continue

        old_place = parse_place(old_places[name])
        difference = old_place - current_place

        if difference > 0:
            movements[name] = {
                "text": f"⬆️ +{difference}",
                "time": now.isoformat()
            }

        elif difference < 0:
            movements[name] = {
                "text": f"⬇️ {difference}",
                "time": now.isoformat()
            }

    for name in list(movements.keys()):
        if name not in current_names:
            del movements[name]
            continue

        if not is_badge_active(movements[name]["time"], MOVEMENT_BADGE_HOURS):
            del movements[name]

    save_movements(movements)
    return movements


def get_change_icon(name, new_users, movements):
    if name in new_users:
        return "NEW"

    if name in movements:
        return movements[name]["text"]

    return ""


def get_place_icon(place):
    medals = {
        1: "🥇",
        2: "🥈",
        3: "🥉"
    }

    return medals.get(place, "▫️")


def get_place_label(place):
    return str(place)


def make_rating_core_text():
    rows = get_rating_rows()
    old_places = load_last_places()

    new_users = update_new_users(rows, old_places)
    movements = update_movements(rows, old_places)

    text = "🎬 VFX RATING\n\n"

    top_block_finished = False

    for i, row in enumerate(rows):
        place = parse_place(row["Место"])
        name = str(row["Имя"]).strip()
        score = row["Рейтинг"]

        icon = get_place_icon(place)
        change = get_change_icon(name, new_users, movements)

        if change:
            text += f"{icon} {place}. {name} — {format_score(score)} {change}\n"
        else:
            text += f"{icon} {place}. {name} — {format_score(score)}\n"

        next_place = None

        if i + 1 < len(rows):
            next_place = parse_place(rows[i + 1]["Место"])

        if not top_block_finished and place <= 3 and next_place and next_place > 3:
            text += "\n"
            top_block_finished = True

    return text


def make_rating_caption():
    return (
        f"🕒 Актуально на: {get_current_datetime_text()}\n"
        "🔄 Обновляется автоматически"
    )


def make_rating_text():
    return make_rating_core_text() + "\n" + make_rating_caption()


def load_font(font_file, size):
    if os.path.exists(font_file):
        try:
            return ImageFont.truetype(font_file, size)
        except Exception:
            pass

    fallback_fonts = [
        "arial.ttf",
        "Arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]

    for fallback in fallback_fonts:
        try:
            return ImageFont.truetype(fallback, size)
        except Exception:
            continue

    return ImageFont.load_default()


def get_image_fonts():
    return {
        "title": load_font(FONT_TITLE, 68),
        "subtitle": load_font(FONT_SUBTITLE, 30),
        "row": load_font(FONT_ROW, 34),
        "small": load_font(FONT_SMALL, 26),
        "score": load_font(FONT_SCORE, 38),
        "footer": load_font(FONT_FOOTER, 28),
        "place": load_font(FONT_SCORE, 24),
        "badge": load_font(FONT_ROW, 22)
    }


def draw_rounded_rectangle(draw, xy, radius, fill, outline=None, width=1):
    draw.rounded_rectangle(
        xy,
        radius=radius,
        fill=fill,
        outline=outline,
        width=width
    )


def fit_text(draw, text, font_file, start_size, max_width, min_size=18):
    size = start_size

    while size >= min_size:
        font = load_font(font_file, size)
        bbox = draw.textbbox((0, 0), text, font=font)
        text_width = bbox[2] - bbox[0]

        if text_width <= max_width:
            return font

        size -= 2

    return load_font(font_file, min_size)


def create_rating_image():
    rows = get_rating_rows()
    old_places = load_last_places()

    new_users = update_new_users(rows, old_places)
    movements = update_movements(rows, old_places)

    width = 1080
    header_height = 240
    row_height = 96
    footer_height = 155
    padding = 60

    visible_rows_count = max(len(rows), 1)
    height = header_height + visible_rows_count * row_height + footer_height

    img = Image.new("RGB", (width, height), (10, 10, 14))
    draw = ImageDraw.Draw(img)

    fonts = get_image_fonts()

    bg_top = (18, 18, 28)
    bg_bottom = (5, 5, 9)

    for y in range(height):
        ratio = y / height
        r = int(bg_top[0] * (1 - ratio) + bg_bottom[0] * ratio)
        g = int(bg_top[1] * (1 - ratio) + bg_bottom[1] * ratio)
        b = int(bg_top[2] * (1 - ratio) + bg_bottom[2] * ratio)
        draw.line((0, y, width, y), fill=(r, g, b))

    for i in range(0, width, 90):
        draw.line((i, 0, i - 220, height), fill=(18, 18, 26), width=1)

    draw.text(
        (padding, 58),
        "VFX RATING",
        fill=(245, 245, 248),
        font=fonts["title"]
    )

    draw.text(
        (padding, 140),
        "Leaderboard отдела визуальных эффектов",
        fill=(165, 165, 178),
        font=fonts["subtitle"]
    )

    actual_text = f"Актуально на: {get_current_datetime_text()}"
    actual_bbox = draw.textbbox((0, 0), actual_text, font=fonts["small"])
    actual_width = actual_bbox[2] - actual_bbox[0]

    draw_rounded_rectangle(
        draw,
        (width - padding - actual_width - 42, 72, width - padding, 126),
        18,
        fill=(35, 35, 48),
        outline=(75, 75, 92),
        width=1
    )

    draw.text(
        (width - padding - actual_width - 21, 86),
        actual_text,
        fill=(215, 215, 225),
        font=fonts["small"]
    )

    max_score = 1

    for row in rows:
        score = row["Рейтинг"]
        if score > max_score:
            max_score = score

    start_y = header_height

    for index, row in enumerate(rows):
        place = parse_place(row["Место"])
        name = str(row["Имя"]).strip()
        score = row["Рейтинг"]

        y = start_y + index * row_height

        if place == 1:
            card_fill = (50, 40, 20)
            border = (222, 185, 83)
            place_fill = (222, 185, 83)
            place_text_fill = (18, 16, 10)
        elif place == 2:
            card_fill = (38, 40, 48)
            border = (185, 190, 200)
            place_fill = (185, 190, 200)
            place_text_fill = (18, 18, 22)
        elif place == 3:
            card_fill = (48, 32, 24)
            border = (190, 120, 72)
            place_fill = (190, 120, 72)
            place_text_fill = (20, 14, 10)
        else:
            card_fill = (24, 24, 34)
            border = (45, 45, 60)
            place_fill = (50, 50, 68)
            place_text_fill = (240, 240, 245)

        draw_rounded_rectangle(
            draw,
            (padding, y, width - padding, y + 76),
            24,
            fill=card_fill,
            outline=border,
            width=2
        )

        draw_rounded_rectangle(
            draw,
            (padding + 22, y + 15, padding + 84, y + 61),
            16,
            fill=place_fill
        )

        place_label = get_place_label(place)
        place_bbox = draw.textbbox((0, 0), place_label, font=fonts["place"])
        place_w = place_bbox[2] - place_bbox[0]
        place_h = place_bbox[3] - place_bbox[1]

        draw.text(
            (padding + 53 - place_w / 2, y + 38 - place_h / 2),
            place_label,
            fill=place_text_fill,
            font=fonts["place"]
        )

        name_x = padding + 115
        name_y = y + 18
        max_name_width = width - padding * 2 - 360

        name_font = fit_text(
            draw=draw,
            text=name,
            font_file=FONT_ROW,
            start_size=34,
            max_width=max_name_width,
            min_size=22
        )

        draw.text(
            (name_x, name_y),
            name,
            fill=(245, 245, 248),
            font=name_font
        )

        change = get_change_icon(name, new_users, movements)

        if change:
            name_bbox = draw.textbbox((name_x, name_y), name, font=name_font)
            badge_x = min(name_bbox[2] + 18, width - padding - 250)

            if change == "NEW":
                badge_text = "NEW"
                badge_fill = (55, 110, 80)
                badge_outline = (95, 190, 130)
            elif "⬆️" in change:
                badge_text = change.replace("⬆️", "UP")
                badge_fill = (38, 90, 55)
                badge_outline = (75, 175, 105)
            else:
                badge_text = change.replace("⬇️", "DOWN")
                badge_fill = (95, 45, 45)
                badge_outline = (180, 80, 80)

            badge_bbox = draw.textbbox((0, 0), badge_text, font=fonts["badge"])
            badge_w = badge_bbox[2] - badge_bbox[0]

            draw_rounded_rectangle(
                draw,
                (badge_x, y + 20, badge_x + badge_w + 28, y + 55),
                14,
                fill=badge_fill,
                outline=badge_outline,
                width=1
            )

            draw.text(
                (badge_x + 14, y + 27),
                badge_text,
                fill=(245, 245, 245),
                font=fonts["badge"]
            )

        score_text = format_score(score)
        score_bbox = draw.textbbox((0, 0), score_text, font=fonts["score"])
        score_w = score_bbox[2] - score_bbox[0]

        draw.text(
            (width - padding - score_w - 20, y + 17),
            score_text,
            fill=(245, 245, 248),
            font=fonts["score"]
        )

        bar_x = padding + 115
        bar_y = y + 65
        bar_width = width - padding * 2 - 270
        bar_height = 6

        draw_rounded_rectangle(
            draw,
            (bar_x, bar_y, bar_x + bar_width, bar_y + bar_height),
            3,
            fill=(45, 45, 58)
        )

        filled_width = int(bar_width * (score / max_score)) if max_score else 0

        draw_rounded_rectangle(
            draw,
            (bar_x, bar_y, bar_x + filled_width, bar_y + bar_height),
            3,
            fill=border
        )

    footer_y = height - footer_height + 35

    draw.text(
        (padding, footer_y),
        "Обновляется автоматически при изменениях в таблице",
        fill=(165, 165, 178),
        font=fonts["footer"]
    )

    draw.text(
        (padding, footer_y + 44),
        f"Участников: {len(rows)}",
        fill=(120, 120, 135),
        font=fonts["small"]
    )

    img.save(RATING_IMAGE_FILE, quality=95)

    return RATING_IMAGE_FILE


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = """
🎬 VFX Rating Bot

Привет! Я бот рейтинга VFX отдела 👾

📌 Доступные команды:

/rating — показать полный рейтинг текстом
/rating_image — показать рейтинг картинкой
/help — помощь и список команд
"""
    await update.message.reply_text(text)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = """
📖 Помощь по командам

/rating — показать рейтинг участников текстом
/rating_image — показать рейтинг картинкой
/post_rating — опубликовать рейтинг-картинку в канал
/start — информация о боте
/help — открыть справку
/id — узнать ID чата и пользователя
"""
    await update.message.reply_text(text)


async def rating(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        await update.message.reply_text(make_rating_text())
    except Exception as e:
        print("Ошибка отправки рейтинга в личный чат:", e)


async def rating_image(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        image_path = create_rating_image()

        with open(image_path, "rb") as photo:
            await update.message.reply_photo(
                photo=photo,
                caption=make_rating_caption()
            )

    except Exception as e:
        print("Ошибка отправки картинки рейтинга:", e)
        await update.message.reply_text("❌ Не удалось создать картинку рейтинга.")


async def post_rating(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global rating_message_id

    if not is_owner(update):
        await update.message.reply_text("❌ У вас нет доступа к этой команде.")
        return

    try:
        image_path = create_rating_image()
        caption = make_rating_caption()
        core_text = make_rating_core_text()

        with open(image_path, "rb") as photo:
            message = await context.bot.send_photo(
                chat_id=CHANNEL_ID,
                photo=photo,
                caption=caption
            )

        rating_message_id = message.message_id

        save_rating_message_id(rating_message_id)
        save_last_rating_text(caption)
        save_last_rating_core(core_text)
        save_last_places(make_current_places())

        await update.message.reply_text(
            "✅ Пост с картинкой рейтинга опубликован.\n"
            "NEW и изменения позиций будут отображаться 24 часа."
        )

    except Exception as e:
        print("Ошибка публикации рейтинга:", e)

        await update.message.reply_text(
            "❌ Не удалось опубликовать рейтинг.\n"
            "Проверь интернет/VPN, права бота в канале и наличие файлов шрифтов."
        )


async def update_channel_rating(context: ContextTypes.DEFAULT_TYPE):
    global rating_message_id

    if rating_message_id is None:
        return

    try:
        new_core_text = make_rating_core_text()
        old_core_text = load_last_rating_core()

        if new_core_text == old_core_text:
            print("Изменений нет.")
            return

        image_path = create_rating_image()
        caption = make_rating_caption()

        with open(image_path, "rb") as photo:
            media = InputMediaPhoto(
                media=photo,
                caption=caption
            )

            await context.bot.edit_message_media(
                chat_id=CHANNEL_ID,
                message_id=rating_message_id,
                media=media
            )

        save_last_rating_text(caption)
        save_last_rating_core(new_core_text)
        save_last_places(make_current_places())

        print("Рейтинг-картинка обновлена.")

    except Exception as e:
        print("Ошибка обновления поста:", e)


async def get_chat_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"🧾 ID этого чата:\n{update.effective_chat.id}\n\n"
        f"👤 Ваш Telegram ID:\n{update.effective_user.id}"
    )


async def forwarded_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message

    if not message.forward_origin:
        await message.reply_text("⚠️ Перешли сообщение ИЗ КАНАЛА.")
        return

    origin = message.forward_origin

    if hasattr(origin, "chat"):
        channel = origin.chat

        await message.reply_text(
            f"📢 ID канала:\n{channel.id}\n\n"
            f"📌 Название:\n{channel.title}"
        )
    else:
        await message.reply_text("⚠️ Не удалось получить ID канала.")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    print("Ошибка:", context.error)


app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()

app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("help", help_command))
app.add_handler(CommandHandler("rating", rating))
app.add_handler(CommandHandler("rating_image", rating_image))
app.add_handler(CommandHandler("post_rating", post_rating))
app.add_handler(CommandHandler("id", get_chat_id))

app.add_handler(MessageHandler(filters.FORWARDED, forwarded_message))

app.add_error_handler(error_handler)

app.job_queue.run_repeating(update_channel_rating, interval=60, first=10)

print("Бот запущен!")

if rating_message_id:
    print(f"Найден сохранённый message_id: {rating_message_id}")
else:
    print("Сохранённый message_id не найден.")

app.run_polling()
