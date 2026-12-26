# BGMI Telegram Auto-Reposter (Userbot)

Dost ke Telegram channel (private invite link se, bina Admin bane) ke naye posts monitor karke:
- **Stickers** (static, animated, video) ko skip karta hai.
- **Purane DM / `@username` / `t.me/` links** ko aapke `@username` se replace karta hai.
- **Price** ko fixed amount ya percentage se badha kar aapke channel par upload karta hai (single posts + multi-photo albums dono).

## Local Setup & Test

```bash
pip install -r requirements.txt
cp .env.example .env
# .env me API_ID, API_HASH, TARGET_CHANNEL, YOUR_DM, ADD_FIXED_PRICE bharein
python bot.py
```

Pehli baar run karne par Telegram OTP maangega aur `bgmi_auto_poster.session` file banayega.

## GitHub + Auto-Deploy (Render / Railway)

1. Apne GitHub account par ek **Private** repository banayein (e.g., `bgmi-telegram-reposter`).
2. Is folder ke files wahan push karein (`.env` aur `*.session` automatically `.gitignore` se exclude honge).
3. [Render](https://render.com) ya [Railway](https://railway.app) par GitHub repo connect karein — jab bhi aap GitHub par code update push karenge, bot automatically redeploy/update ho jayega.
4. Hosting dashboard ke **Environment Variables** me `API_ID`, `API_HASH`, `SOURCE_CHANNEL`, `TARGET_CHANNEL`, `YOUR_DM`, aur `ADD_FIXED_PRICE` / `ADD_PERCENT_PRICE` add karein.
