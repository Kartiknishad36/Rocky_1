# Rocky Audio Bot (Telegram)

Railway-ready Telegram Audio/Story Bot.

## Features
- Batch create episodes (`/createbatch`)
- Force join channels before delivering content
- Auto delete messages after delay
- Admin commands: `/announce`, `/help`

## Railway Deploy Steps

1. Go to [Railway.app](https://railway.app) → **New Project** → **Deploy from GitHub repo**
2. Select this repository: `Kartiknishad36/Rocky_1`
3. Add Environment Variable:
   - **Name:** `TOKEN`
   - **Value:** Your Telegram Bot Token (from @BotFather)
4. Railway will automatically detect Python and run `python main.py`
5. Deploy!

### Optional
You can also set the variable as `TELEGRAM_BOT_TOKEN` (both work).

## Local Run
```bash
pip install -r requirements.txt
export TOKEN="your_bot_token_here"
python main.py
```

## Notes
- SQLite (`batches.db`) is used. On Railway the filesystem is ephemeral — data resets on redeploy/restart.
- Keep the bot always running (Railway Hobby plan recommended for always-on).
