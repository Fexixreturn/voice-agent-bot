# AI Voice Agent (Telegram)

A voice-driven AI receptionist for small businesses (salons, clinics, delivery, services).
The caller sends a **voice message**; the bot transcribes it, decides a reply, and answers
**back in a natural voice** — telling services, prices and hours, and booking appointments
while notifying the owner instantly.

## Pipeline

```
Telegram voice → STT (faster-whisper) → brain (rules, optional Claude LLM) → TTS (edge-tts) → voice reply
```

- **STT** — `faster-whisper` (local, CPU, free)
- **Brain** — rule-based receptionist (greeting, services/prices, hours, address, booking
  flow: name → time → confirm → owner notification). Optional **Claude LLM** brain for
  natural conversation (set `ANTHROPIC_API_KEY`).
- **TTS** — `edge-tts` natural neural voice (free)

Entirely free stack — no paid APIs required. Upsell path: connect to a real phone line
(Twilio / SIP) and/or enable the LLM brain.

## Configure (env)

| Var | Purpose |
|-----|---------|
| `BOT_TOKEN` | Telegram bot token (required) |
| `OWNER_CHAT_ID` | where booking requests are sent |
| `BUSINESS_NAME` | business name |
| `BIZ_HOURS` / `BIZ_ADDRESS` / `BIZ_SERVICES` | per-niche content (`BIZ_SERVICES` items split by `\|`) |
| `TTS_VOICE` / `TTS_RATE` | edge-tts voice + speed (default `en-US-AndrewMultilingualNeural`, `+20%`) |
| `WHISPER_MODEL` | `base` or `small` (default `small`) |
| `ANTHROPIC_API_KEY` | optional — enables the Claude LLM brain |
| `LLM_MODEL` | optional — default `claude-opus-4-8`; set `claude-haiku-4-5` for lower latency |

## Run

```bash
pip install -r requirements.txt
BOT_TOKEN=... OWNER_CHAT_ID=... BUSINESS_NAME="My Salon" python bot.py
```

## Stack

Python · faster-whisper · edge-tts · Telegram Bot API · (optional) Anthropic SDK
