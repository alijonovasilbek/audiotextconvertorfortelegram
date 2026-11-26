# Voice2Text — Telegram ovozli xabarlarni matnga aylantirish

Majlisda yoki ishda o'tirganingizda kelgan ovozli xabarlarni o'qish uchun.
Dastur sizning Telegram akkauntingizga ulanadi (userbot) va:

| Holat | Nima bo'ladi |
|---|---|
| Shaxsiy chatga ovozli yoki dumaloq video xabar keldi | Avtomatik matnga aylanadi va **Saved Messages**'ga keladi (kim yuborgani va davomiyligi bilan) |
| Ovozli xabarni **Saved Messages**'ga forward qildingiz | Shu xabarning tagiga reply qilib matnini yozadi |
| Guruhdagi ovozga `.t` deb reply qildingiz | `.t` darhol o'chiriladi, matn Saved Messages'ga keladi |

Yuboruvchi hech narsani sezmaydi: hammasi faqat sizga ko'rinadi.

---

## 1. Kerakli kalitlarni olish

**Telegram API (bepul):**
1. https://my.telegram.org ga kiring (telefon raqamingiz bilan).
2. **API development tools** → istalgan nom bilan ilova yarating.
3. `api_id` va `api_hash` ni nusxalab oling.

**Groq API (bepul, karta shart emas):**
1. https://console.groq.com/keys → **Create API Key**.

## 2. O'rnatish

```bash
git clone ... yoki papkani ko'chiring
cd voice2text
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
```

`.env` faylini oching va `TG_API_ID`, `TG_API_HASH`, `GROQ_API_KEY` ni to'ldiring.

## 3. Ishga tushirish

```bash
python transcriber.py
```

Birinchi marta telefon raqam, Telegram yuborgan kod (va 2FA parol, agar bo'lsa) so'raladi.
Shundan keyin `transcriber.session` fayli yaratiladi va boshqa so'ramaydi.

> ⚠️ `transcriber.session` fayli — akkauntingizga to'liq kirish huquqi.
> Hech kimga bermang, git'ga qo'shmang.

## 4. Doim ishlab turishi uchun (24/7)

Dastur ishlab turgan paytdagina ovozlarni ushlaydi. Kompyuter o'chsa, ishlamaydi.
Eng qulayi — arzon VPS (Linux) yoki uyda doim yoqiq turadigan kompyuter.

**Linux (systemd):** `/etc/systemd/system/voice2text.service`

```ini
[Unit]
Description=Telegram voice to text
After=network-online.target

[Service]
WorkingDirectory=/home/USER/voice2text
ExecStart=/home/USER/voice2text/.venv/bin/python transcriber.py
Restart=always
RestartSec=10
User=USER

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now voice2text
journalctl -u voice2text -f      # loglarni ko'rish
```

(Avval bir marta qo'lda `python transcriber.py` qilib login qiling, keyin service'ni yoqing.)

**Windows:** Task Scheduler → "At log on" trigger → `.venv\Scripts\pythonw.exe transcriber.py`.

## 5. Qaysi xizmatni tanlash (`STT_BACKEND`)

| Backend | Narxi | O'zbekcha sifati | Izoh |
|---|---|---|---|
| `groq` | Bepul (kunlik limit bor) | Zaif–o'rtacha (xatolar bo'ladi) | Whisper large-v3, juda tez. Standart. |
| `elevenlabs` | Pullik / kichik bepul limit | Eng yaxshisi | Scribe modeli o'zbek tilida ancha aniq |
| `local` | Bepul | O'rtacha | Internetsiz, ovoz hech qayerga ketmaydi. `pip install faster-whisper`. CPU'da sekin, GPU tavsiya |

Agar suhbatlar rus tilida ham bo'lsa, `STT_LANGUAGE=` (bo'sh) qilib qo'ying, til avtomatik aniqlanadi.
Faqat o'zbekcha bo'lsa, `uz` qolsin: bu sifatni oshiradi.

**Maxfiylik:** `groq` va `elevenlabs` rejimida ovoz ularning serveriga yuboriladi.
Ishga oid maxfiy (bank) ma'lumotlar bo'lsa, `local` rejimdan foydalaning.

## 6. Boshqa sozlamalar (`.env`)

- `TARGET_CHAT` — matn qayerga borsin. `me` = Saved Messages. Alohida shaxsiy kanal ochib, uning ID sini (`-100...`) yozsangiz ham bo'ladi.
- `INCLUDE_GROUPS=true` — guruhlardagi barcha ovozlar ham avtomatik aylansin (ko'p guruh bo'lsa, limit tez tugaydi; `.t` buyrug'i qulayroq).
- `MAX_DURATION_SEC` — bundan uzun ovozlar o'tkazib yuboriladi (standart 15 daqiqa).
