import asyncio
import base64
import logging
from io import BytesIO
from typing import Dict, List

from openai import OpenAI
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import config

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

client = OpenAI(api_key=config.OPENAI_API_KEY)
user_histories: Dict[int, List[dict]] = {}

SYSTEM_PROMPT = (
    "You are a helpful Telegram assistant. "
    "Answer clearly and naturally. "
    "Keep formatting simple for Telegram."
)


def get_history(user_id: int) -> List[dict]:
    if user_id not in user_histories:
        user_histories[user_id] = []
    return user_histories[user_id]


def trim_history(history: List[dict]) -> None:
    max_items = max(2, config.MAX_HISTORY_MESSAGES)
    if len(history) > max_items:
        del history[:-max_items]


def response_to_text(resp) -> str:
    text_parts = []
    if hasattr(resp, "output") and resp.output:
        for item in resp.output:
            contents = getattr(item, "content", None)
            if not contents:
                continue
            for c in contents:
                if getattr(c, "type", "") == "output_text":
                    text_parts.append(getattr(c, "text", ""))
    text = "\n".join(part.strip() for part in text_parts if part and part.strip()).strip()
    return text or "Не получилось получить текстовый ответ."


def build_text_input(history: List[dict], user_text: str):
    items = [{"role": "system", "content": SYSTEM_PROMPT}]
    items.extend(history)
    items.append({"role": "user", "content": user_text})
    return items


def build_image_input(history: List[dict], caption: str, image_bytes: bytes):
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    items = [{"role": "system", "content": SYSTEM_PROMPT}]
    items.extend(history)
    items.append(
        {
            "role": "user",
            "content": [
                {"type": "input_text", "text": caption or "Опиши это фото и помоги по нему."},
                {"type": "input_image", "image_url": f"data:image/jpeg;base64,{b64}"},
            ],
        }
    )
    return items


def ask_openai_text(history: List[dict], user_text: str) -> str:
    resp = client.responses.create(
        model=config.OPENAI_MODEL,
        input=build_text_input(history, user_text),
    )
    return response_to_text(resp)


def ask_openai_vision(history: List[dict], caption: str, image_bytes: bytes) -> str:
    resp = client.responses.create(
        model=config.OPENAI_MODEL,
        input=build_image_input(history, caption, image_bytes),
    )
    return response_to_text(resp)


def generate_image_bytes(prompt: str) -> bytes:
    result = client.images.generate(
        model=config.OPENAI_IMAGE_MODEL,
        prompt=prompt,
        size="1024x1024",
    )
    image_b64 = result.data[0].b64_json
    return base64.b64decode(image_b64)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "Привет. Я Telegram-бот с OpenAI.\n\n"
        "Что умею:\n"
        "- обычный чат\n"
        "- ответы по фото\n"
        "- генерация картинок: /image твой запрос\n"
        "- новый диалог: /new"
    )
    await update.message.reply_text(text)


async def new_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_histories[update.effective_user.id] = []
    await update.message.reply_text("История очищена. Начали новый диалог.")


async def image_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    prompt = " ".join(context.args).strip()
    if not prompt:
        await update.message.reply_text("Напиши так: /image красивый неоновый город ночью")
        return

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.UPLOAD_PHOTO)
    try:
        image_bytes = await asyncio.to_thread(generate_image_bytes, prompt)
        bio = BytesIO(image_bytes)
        bio.name = "generated.png"
        bio.seek(0)
        await update.message.reply_photo(photo=bio, caption=f"Запрос: {prompt}")
    except Exception as e:
        logger.exception("Image generation failed")
        await update.message.reply_text(f"Ошибка генерации изображения: {e}")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    user_id = update.effective_user.id
    user_text = (message.text or "").strip()
    if not user_text:
        return

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)

    history = get_history(user_id)
    try:
        answer = await asyncio.to_thread(ask_openai_text, history, user_text)
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": answer})
        trim_history(history)
        await message.reply_text(answer)
    except Exception as e:
        logger.exception("Text request failed")
        await message.reply_text(f"Ошибка ответа: {e}")


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    user_id = update.effective_user.id
    caption = (message.caption or "").strip()

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)

    try:
        photo = message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        bio = BytesIO()
        await file.download_to_memory(out=bio)
        image_bytes = bio.getvalue()

        history = get_history(user_id)
        answer = await asyncio.to_thread(ask_openai_vision, history, caption, image_bytes)

        history.append({"role": "user", "content": caption or "[photo uploaded]"})
        history.append({"role": "assistant", "content": answer})
        trim_history(history)
        await message.reply_text(answer)
    except Exception as e:
        logger.exception("Photo request failed")
        await message.reply_text(f"Ошибка обработки фото: {e}")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start — запуск\n"
        "/new — новый диалог\n"
        "/image <запрос> — сгенерировать картинку\n\n"
        "Также можешь просто писать текст или отправлять фото с подписью или без."
    )


def main():
    if "PASTE_" in config.TELEGRAM_BOT_TOKEN or "PASTE_" in config.OPENAI_API_KEY:
        raise RuntimeError("Заполни TELEGRAM_BOT_TOKEN и OPENAI_API_KEY в config.py")

    app = Application.builder().token(config.TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("new", new_chat))
    app.add_handler(CommandHandler("image", image_command))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    logger.info("Bot started")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
