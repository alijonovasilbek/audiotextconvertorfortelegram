"""
Telegram ovozli xabar -> matn (userbot).

Sizning akkauntingiz nomidan ishlaydi:
  1) Shaxsiy chatlarga kelgan har bir ovozli / dumaloq video xabarni avtomatik
     matnga aylantirib, TARGET_CHAT ga (standart: Saved Messages) yuboradi.
  2) Saved Messages ga o'zingiz forward qilgan ovozli xabarga javob (reply)
     qilib matnini yozadi.
  3) Istalgan chatda (guruhda ham) ovozli xabarga ".t" deb reply qilsangiz,
     ".t" darhol o'chiriladi va matn Saved Messages ga keladi.

Hech kim (yuboruvchi ham) bu jarayonni ko'rmaydi - natija faqat sizga boradi.
"""

import asyncio
import html
import io
import logging
import os

import httpx
from dotenv import load_dotenv
from telethon import TelegramClient, events, utils

load_dotenv()

# ---------------------------------------------------------------- sozlamalar
API_ID = int(os.environ["TG_API_ID"])
API_HASH = os.environ["TG_API_HASH"]
SESSION = os.getenv("TG_SESSION", "transcriber")

STT_BACKEND = os.getenv("STT_BACKEND", "groq").strip().lower()  # groq | elevenlabs | local
LANGUAGE = os.getenv("STT_LANGUAGE", "uz").strip()  # bo'sh qoldirilsa - avtomatik aniqlash

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "whisper-large-v3")

ELEVEN_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVEN_MODEL = os.getenv("ELEVENLABS_MODEL", "scribe_v1")

LOCAL_MODEL = os.getenv("LOCAL_MODEL", "medium")
LOCAL_DEVICE = os.getenv("LOCAL_DEVICE", "cpu")

TARGET_CHAT = os.getenv("TARGET_CHAT", "me")  # "me" = Saved Messages
INCLUDE_GROUPS = os.getenv("INCLUDE_GROUPS", "false").lower() in ("1", "true", "yes")
IGNORE_BOTS = os.getenv("IGNORE_BOTS", "true").lower() in ("1", "true", "yes")
MAX_DURATION_SEC = int(os.getenv("MAX_DURATION_SEC", "900"))
PARALLEL = int(os.getenv("PARALLEL", "2"))

TG_LIMIT = 4000  # Telegram xabar limiti 4096, biroz zaxira bilan

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("voice2text")


# ------------------------------------------------------------ STT backendlar
async def stt_groq(data: bytes, filename: str) -> str:
    form = {"model": GROQ_MODEL, "response_format": "json", "temperature": "0"}
    if LANGUAGE:
        form["language"] = LANGUAGE
    async with httpx.AsyncClient(timeout=180) as http:
        r = await http.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            data=form,
            files={"file": (filename, data)},
        )
    r.raise_for_status()
    return r.json().get("text", "").strip()


async def stt_elevenlabs(data: bytes, filename: str) -> str:
    form = {"model_id": ELEVEN_MODEL, "tag_audio_events": "false"}
    if LANGUAGE:
        form["language_code"] = LANGUAGE
    async with httpx.AsyncClient(timeout=180) as http:
        r = await http.post(
            "https://api.elevenlabs.io/v1/speech-to-text",
            headers={"xi-api-key": ELEVEN_API_KEY},
            data=form,
            files={"file": (filename, data)},
        )
    r.raise_for_status()
    return r.json().get("text", "").strip()


_local_model = None


def _local_transcribe_sync(data: bytes) -> str:
    global _local_model
    if _local_model is None:
        from faster_whisper import WhisperModel  # faqat local rejimda kerak

        log.info("Lokal model yuklanmoqda: %s (%s)", LOCAL_MODEL, LOCAL_DEVICE)
        compute = "int8" if LOCAL_DEVICE == "cpu" else "float16"
        _local_model = WhisperModel(LOCAL_MODEL, device=LOCAL_DEVICE, compute_type=compute)
    segments, _info = _local_model.transcribe(
        io.BytesIO(data), language=LANGUAGE or None, vad_filter=True
    )
    return " ".join(s.text.strip() for s in segments).strip()


async def stt_local(data: bytes, filename: str) -> str:
    return await asyncio.to_thread(_local_transcribe_sync, data)


BACKENDS = {"groq": stt_groq, "elevenlabs": stt_elevenlabs, "local": stt_local}


def check_config() -> None:
    if STT_BACKEND not in BACKENDS:
        raise SystemExit(f"STT_BACKEND noto'g'ri: {STT_BACKEND} (groq | elevenlabs | local)")
    if STT_BACKEND == "groq" and not GROQ_API_KEY:
        raise SystemExit("GROQ_API_KEY .env faylida yo'q")
    if STT_BACKEND == "elevenlabs" and not ELEVEN_API_KEY:
        raise SystemExit("ELEVENLABS_API_KEY .env faylida yo'q")


# ------------------------------------------------------------------ yordamchi
def is_voice(msg) -> bool:
    return bool(msg.voice or msg.video_note)


def fmt_duration(sec: int) -> str:
    return f"{sec // 60}:{sec % 60:02d}"


def split_text(text: str, limit: int) -> list[str]:
    """Matnni bo'sh joy/yangi qator bo'yicha bo'laklarga ajratadi."""
    chunks = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        chunks.append(text)
    return chunks or [""]


def message_link(chat, msg_id: int) -> str | None:
    username = getattr(chat, "username", None)
    if username:
        return f"https://t.me/{username}/{msg_id}"
    if getattr(chat, "megagroup", False) or getattr(chat, "broadcast", False):
        return f"https://t.me/c/{chat.id}/{msg_id}"
    return None


async def build_header(msg) -> str:
    sender = await msg.get_sender()
    name = html.escape(utils.get_display_name(sender) or "Noma'lum") if sender else "Noma'lum"
    who = f'<a href="tg://user?id={sender.id}">{name}</a>' if sender else name
    if getattr(sender, "username", None):
        who += f" (@{html.escape(sender.username)})"

    dur = fmt_duration(int(msg.file.duration or 0)) if msg.file else "?"
    kind = "🎥" if msg.video_note else "🎤"
    header = f"{kind} <b>{who}</b> · {dur}"

    if not msg.is_private:
        chat = await msg.get_chat()
        title = html.escape(utils.get_display_name(chat))
        link = message_link(chat, msg.id)
        header += f"\n💬 <a href=\"{link}\">{title}</a>" if link else f"\n💬 {title}"
    return header


async def send_long(client, chat, header: str | None, text: str, reply_to=None) -> None:
    parts = split_text(text, TG_LIMIT - (len(header) + 2 if header else 0))
    for i, part in enumerate(parts):
        body = html.escape(part)
        if i == 0 and header:
            body = f"{header}\n\n{body}"
        await client.send_message(
            chat, body, parse_mode="html", reply_to=reply_to if i == 0 else None,
            link_preview=False,
        )


# ------------------------------------------------------------------- asosiy
client = TelegramClient(SESSION, API_ID, API_HASH)
sem = asyncio.Semaphore(PARALLEL)
MY_ID: int | None = None


async def transcribe_message(msg) -> str:
    duration = int(msg.file.duration or 0) if msg.file else 0
    if duration > MAX_DURATION_SEC:
        raise ValueError(
            f"Juda uzun ({fmt_duration(duration)}), limit {fmt_duration(MAX_DURATION_SEC)}"
        )
    filename = "video.mp4" if msg.video_note else "voice.ogg"
    async with sem:
        data = await msg.download_media(file=bytes)
        text = await BACKENDS[STT_BACKEND](data, filename)
    return text or "(ovozda nutq topilmadi)"


async def process_to_target(msg) -> None:
    """Matnni TARGET_CHAT ga sarlavha bilan yuboradi."""
    try:
        header = await build_header(msg)
    except Exception:  # sarlavha muhim emas, matn muhim
        header = "🎤"
    try:
        text = await transcribe_message(msg)
        await send_long(client, TARGET_CHAT, header, text)
        log.info("OK: chat=%s msg=%s", msg.chat_id, msg.id)
    except Exception as e:
        log.exception("Xato: chat=%s msg=%s", msg.chat_id, msg.id)
        await client.send_message(
            TARGET_CHAT, f"{header}\n\n⚠️ Matnga aylantirib bo'lmadi: {html.escape(str(e))}",
            parse_mode="html",
        )


# 1) Kiruvchi ovozli xabarlar -> avtomatik
@client.on(events.NewMessage(incoming=True))
async def on_incoming(event):
    msg = event.message
    if not is_voice(msg) or msg.chat_id == MY_ID:
        return
    if msg.post:  # kanallar - o'tkazib yuboramiz
        return
    if not msg.is_private and not INCLUDE_GROUPS:
        return
    if IGNORE_BOTS:
        sender = await msg.get_sender()
        if getattr(sender, "bot", False):
            return
    asyncio.create_task(process_to_target(msg))


# 2) Saved Messages ga forward qilingan ovozli xabar -> reply bilan matn
@client.on(events.NewMessage(chats="me"))
async def on_saved(event):
    msg = event.message
    if not is_voice(msg):
        return

    async def run():
        try:
            text = await transcribe_message(msg)
            await send_long(client, "me", None, text, reply_to=msg.id)
        except Exception as e:
            log.exception("Saved Messages xato")
            await msg.reply(f"⚠️ Matnga aylantirib bo'lmadi: {e}")

    asyncio.create_task(run())


# 3) ".t" buyrug'i - istalgan chatda ovozli xabarga reply qilib yoziladi
@client.on(events.NewMessage(outgoing=True, pattern=r"^\.t$"))
async def on_command(event):
    reply = await event.get_reply_message()
    if event.chat_id != MY_ID:
        await event.delete()  # boshqalar ".t" ni ko'rmasin
    if reply is None or not is_voice(reply):
        return
    if event.chat_id == MY_ID:
        return  # Saved Messages'dagi ovozlar 2-handler orqali allaqachon ishlanadi
    asyncio.create_task(process_to_target(reply))


async def main():
    global MY_ID
    check_config()
    await client.start()  # birinchi marta telefon raqam va kod so'raydi
    me = await client.get_me()
    MY_ID = me.id
    log.info(
        "Ishga tushdi: %s | backend=%s | til=%s | guruhlar=%s",
        utils.get_display_name(me), STT_BACKEND, LANGUAGE or "auto", INCLUDE_GROUPS,
    )
    await client.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(main())
