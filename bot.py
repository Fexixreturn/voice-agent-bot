#!/usr/bin/env python3
"""AI Voice Agent — демо для Telegram.
Клиент шлёт голосовое → STT (faster-whisper) → мозг-ресепшн → голосовой ответ (edge-tts).
Демонстрирует авто-приём звонков для бизнеса (салон/клиника/доставка).
Телефония (Twilio/SIP) — апселл клиенту, тут без затрат.

Config (env):
  BOT_TOKEN     — токен Telegram-бота (обязателен)
  OWNER_CHAT_ID — куда слать заявки на запись (твой chat_id)
  BUSINESS_NAME — имя бизнеса (демо: "Студия Лотос")
  TTS_VOICE     — голос edge-tts (по умолч. ru-RU-SvetlanaNeural)
  WHISPER_MODEL — base|small (по умолч. small)
"""
import asyncio
import os
import re
import tempfile
import time

import requests

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
OWNER_CHAT_ID = os.environ.get("OWNER_CHAT_ID", "").strip()
BUSINESS_NAME = os.environ.get("BUSINESS_NAME", "Студия Лотос")
TTS_VOICE = os.environ.get("TTS_VOICE", "en-US-AndrewMultilingualNeural")
TTS_RATE = os.environ.get("TTS_RATE", "+20%")
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small")
# LLM-мозг — опционально (апселл): клиент ставит ANTHROPIC_API_KEY → умные ответы.
# Default — claude-opus-4-8; для меньшей задержки голоса клиент может задать
# LLM_MODEL=claude-haiku-4-5 (быстрее/дешевле, годится для ресепшн-задач).
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-opus-4-8")
USE_LLM = bool(os.environ.get("ANTHROPIC_API_KEY"))
API = f"https://api.telegram.org/bot{BOT_TOKEN}"
FILE_API = f"https://api.telegram.org/file/bot{BOT_TOKEN}"

# ---- данные бизнеса (env-конфиг под нишу: салон/клиника/доставка) ----
HOURS = os.environ.get("BIZ_HOURS", "Пн-Сб с 9:00 до 21:00, воскресенье выходной")
ADDRESS = os.environ.get("BIZ_ADDRESS", "ул. Примерная, 12 (демо-адрес)")
# SERVICES — через env, услуги разделять «|»
SERVICES = os.environ.get(
    "BIZ_SERVICES",
    "Стрижка — от 1500 ₽|Окрашивание — от 3500 ₽|Маникюр — от 1200 ₽|Массаж — от 2000 ₽"
).split("|")

_model = None


def whisper():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    return _model


def transcribe(path):
    segs, _ = whisper().transcribe(path, language="ru", beam_size=1)
    return " ".join(s.text for s in segs).strip()


def tts(text):
    """edge-tts → mp3, путь к файлу."""
    import edge_tts
    fd, path = tempfile.mkstemp(suffix=".mp3")
    os.close(fd)

    async def _go():
        await edge_tts.Communicate(text, TTS_VOICE, rate=TTS_RATE).save(path)
    asyncio.run(_go())
    return path


# ---------------- МОЗГ (rule-based ресепшн) ----------------
state = {}  # chat_id -> {"step":..., "name":..., "service":...}

GREET = re.compile(r"привет|здравств|алло|добрый|здаров|hi|hello", re.I)
HOURS_Q = re.compile(r"час|время|график|когда.*работ|во сколько|открыт|закрыт", re.I)
PRICE_Q = re.compile(r"цен|сколько стоит|прайс|стоимост|почём|услуг|что есть", re.I)
ADDR_Q = re.compile(r"адрес|где.*наход|как.*проехать|где вы|местонах", re.I)
BOOK_Q = re.compile(r"запис|записать|хочу прийти|можно прийти|забронир|свободн|на приём|"
                    r"запиш|хочу на|можно на", re.I)
BYE = re.compile(r"спасибо|пока|до свидан|всё|благодар", re.I)


def notify_owner(text):
    if OWNER_CHAT_ID:
        try:
            requests.post(f"{API}/sendMessage",
                          json={"chat_id": OWNER_CHAT_ID, "text": text}, timeout=15)
        except Exception:
            pass


def brain(chat_id, text):
    t = (text or "").lower().strip()
    st = state.get(chat_id)

    # активный диалог записи
    if st and st.get("step") == "ask_name":
        st["name"] = text.strip()
        st["step"] = "ask_time"
        return f"Приятно, {st['name']}! На какой день и время вас записать?"
    if st and st.get("step") == "ask_time":
        st["time"] = text.strip()
        notify_owner(f"📅 НОВАЯ ЗАПИСЬ ({BUSINESS_NAME})\n"
                     f"Имя: {st.get('name','?')}\n"
                     f"Услуга: {st.get('service','не указана')}\n"
                     f"Когда: {st.get('time','?')}")
        state.pop(chat_id, None)
        return (f"Готово! Записала вас на {st['time']}. "
                f"Администратор перезвонит для подтверждения. Хорошего дня!")

    if not t:
        return "Извините, не расслышала. Повторите, пожалуйста?"
    if BOOK_Q.search(t):
        svc = next((s for s in ["стрижк", "окрашив", "маникюр", "массаж"] if s in t), None)
        state[chat_id] = {"step": "ask_name",
                          "service": {"стрижк": "Стрижка", "окрашив": "Окрашивание",
                                      "маникюр": "Маникюр", "массаж": "Массаж"}.get(svc, "")}
        return f"Конечно, запишу вас в {BUSINESS_NAME}! Подскажите, как вас зовут?"
    if HOURS_Q.search(t):
        return f"{BUSINESS_NAME} работает {HOURS}. Хотите записаться?"
    if PRICE_Q.search(t):
        return "Наши услуги: " + "; ".join(SERVICES) + ". Записать вас?"
    if ADDR_Q.search(t):
        return f"Мы находимся: {ADDRESS}. Ждём вас!"
    if GREET.search(t):
        return (f"Здравствуйте! Это {BUSINESS_NAME}, виртуальный администратор. "
                f"Могу рассказать про услуги, цены, часы работы или записать вас. Чем помочь?")
    if BYE.search(t):
        return "Спасибо за обращение! Будем рады видеть вас. До свидания!"
    return (f"Я виртуальный администратор {BUSINESS_NAME}. Могу подсказать услуги и цены, "
            f"часы работы, адрес или записать на приём. Что вас интересует?")


# ---------------- LLM-мозг (опционально, апселл) ----------------
LLM_HIST = {}  # chat_id -> [{role, content}]
_llm = None

LLM_SYSTEM = (
    f"Ты — голосовой администратор бизнеса «{BUSINESS_NAME}». Отвечай тепло и коротко "
    f"(1-3 предложения — текст зачитывается вслух). Помогай: услуги и цены, часы работы, "
    f"адрес, запись на приём.\n"
    f"Услуги: {'; '.join(SERVICES)}.\n"
    f"Часы работы: {HOURS}. Адрес: {ADDRESS}.\n"
    f"Когда клиент подтвердил запись (известны имя и желаемое время), добавь В КОНЦЕ ответа "
    f"скрытый маркер [[BOOKING|имя|услуга|время]] — он не зачитывается, по нему уведомляется "
    f"владелец. Если данных не хватает — переспроси имя или время. "
    f"Не придумывай услуги или цены вне списка."
)


def _client():
    global _llm
    if _llm is None:
        import anthropic
        _llm = anthropic.Anthropic()  # читает ANTHROPIC_API_KEY
    return _llm


def llm_reply(chat_id, text):
    hist = LLM_HIST.setdefault(chat_id, [])
    hist.append({"role": "user", "content": text})
    try:
        msg = _client().messages.create(
            model=LLM_MODEL, max_tokens=300, system=LLM_SYSTEM, messages=hist[-12:])
        reply = "".join(b.text for b in msg.content if b.type == "text").strip()
    except Exception as e:
        print("LLM err", e)
        return brain(chat_id, text)  # фоллбэк на правила
    m = re.search(r"\[\[BOOKING\|(.*?)\]\]", reply)
    if m:
        notify_owner(f"📅 НОВАЯ ЗАПИСЬ ({BUSINESS_NAME})\n"
                     + " / ".join(p.strip() for p in m.group(1).split("|")))
        reply = re.sub(r"\s*\[\[BOOKING\|.*?\]\]", "", reply).strip()
    hist.append({"role": "assistant", "content": reply})
    return reply


def respond(chat_id, text):
    return llm_reply(chat_id, text) if USE_LLM else brain(chat_id, text)


# ---------------- Telegram I/O ----------------
def send_text(chat_id, text):
    requests.post(f"{API}/sendMessage", json={"chat_id": chat_id, "text": text}, timeout=20)


def send_voice_reply(chat_id, text):
    """Текст + голосовой ответ (mp3 через sendAudio — надёжно, без ffmpeg)."""
    send_text(chat_id, "🗣 " + text)
    try:
        mp3 = tts(text)
        with open(mp3, "rb") as f:
            requests.post(f"{API}/sendAudio",
                          data={"chat_id": chat_id, "title": BUSINESS_NAME,
                                "performer": "AI-администратор"},
                          files={"audio": ("reply.mp3", f, "audio/mpeg")}, timeout=60)
        os.remove(mp3)
    except Exception as e:
        print("TTS err", e)


def download_voice(file_id):
    r = requests.get(f"{API}/getFile", params={"file_id": file_id}, timeout=20).json()
    fp = r["result"]["file_path"]
    audio = requests.get(f"{FILE_API}/{fp}", timeout=60).content
    fd, path = tempfile.mkstemp(suffix=".oga")
    with os.fdopen(fd, "wb") as f:
        f.write(audio)
    return path


def handle(msg):
    chat_id = msg["chat"]["id"]
    if "voice" in msg or "audio" in msg:
        v = msg.get("voice") or msg.get("audio")
        send_text(chat_id, "⏳ Слушаю...")
        try:
            path = download_voice(v["file_id"])
            text = transcribe(path)
            os.remove(path)
        except Exception as e:
            print("STT err", e)
            send_text(chat_id, "Не смогла распознать аудио, попробуйте ещё раз.")
            return
        send_text(chat_id, f"📝 Вы сказали: «{text}»")
        send_voice_reply(chat_id, respond(chat_id, text))
        return
    t = msg.get("text", "")
    if t.startswith("/start"):
        send_voice_reply(chat_id, respond(chat_id, "привет"))
        send_text(chat_id, "🎤 Пришлите голосовое сообщение — отвечу голосом, как телефонный администратор. "
                           "Спросите про услуги, цены, часы или попросите записать.")
        return
    if t:
        send_voice_reply(chat_id, respond(chat_id, t))


def main():
    assert BOT_TOKEN, "set BOT_TOKEN"
    print("voice agent up. preloading whisper...")
    whisper()
    print("ready.")
    offset = None
    while True:
        try:
            r = requests.get(f"{API}/getUpdates",
                             params={"timeout": 50, "offset": offset}, timeout=60).json()
            for u in r.get("result", []):
                offset = u["update_id"] + 1
                m = u.get("message") or u.get("edited_message")
                if m:
                    try:
                        handle(m)
                    except Exception as e:
                        print("handle err", e)
        except Exception as e:
            print("loop err", e)
            time.sleep(3)


if __name__ == "__main__":
    main()
