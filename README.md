# Telegram OpenAI Bot for VPS

Готовый Telegram-бот под VPS.

## Что умеет
- обычный чат
- ответы по фото
- генерация изображений через `/image`
- очистка истории через `/new`

## Файлы
- `bot.py` — основной бот
- `config.py` — сюда вставляешь токены
- `requirements.txt` — зависимости

## Настройка
Открой `config.py` и вставь:
- `TELEGRAM_BOT_TOKEN`
- `OPENAI_API_KEY`

## Запуск на VPS
```bash
sudo apt update
sudo apt install -y python3 python3-pip
pip3 install -r requirements.txt
python3 bot.py
```

## Как пользоваться
- просто пиши боту текст
- отправь фото — бот ответит по фото
- `/image кот в космосе` — бот сгенерирует картинку
- `/new` — очистить историю диалога

## Важно
Если будешь выкладывать проект на GitHub, не коммить свои реальные токены.
