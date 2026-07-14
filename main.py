import os
import uuid
from datetime import datetime, timedelta
import threading
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient
import uvicorn
import yt_dlp

# ==========================================
# ⚙️ CONFIGURATION (Apni Details Yahan Dalein)
# ==========================================
BOT_TOKEN = "YOUR_BOT_TOKEN_HERE"          # Telegram Bot Token [@BotFather]
LOGGER_GROUP_ID = -1001234567890           # Logger Group ID (with -100)
OWNER_USERNAME = "tiwariji890"             # Telegram Username (bina @ ke)
SUPPORT_CHANNEL = "https://t.me/your_support"  # Support Group Link
UPDATE_CHANNEL = "https://t.me/your_updates"   # Update Channel Link

# MongoDB URL (Username aur Password sahi se check kar lena)
MONGO_URL = "mongodb+srv://tiwariji:password@cluster0.abcde.mongodb.net/myDatabase?retryWrites=true&w=majority"

# API Host URL (Railway par deploy hone ke baad jo URL milegi)
API_BASE_URL = "https://your-project-name.up.railway.app/api/download?url="

# ==========================================
# 📊 DATABASE & APP INITIALIZATION
# ==========================================
app = FastAPI(title="Media Downloader API & Bot")

# CORS Setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

bot = telebot.TeleBot(BOT_TOKEN)

# MongoDB Connection
client = MongoClient(MONGO_URL)
db = client['downloader_project']
users_collection = db['users']

# ==========================================
# 🛠️ HELPER FUNCTIONS
# ==========================================
def generate_key_string(user_id):
    return f"KEY-{user_id}-{uuid.uuid4().hex[:8].upper()}"

def log_to_group(message_text):
    try:
        bot.send_message(LOGGER_GROUP_ID, message_text, parse_mode="Markdown")
    except Exception as e:
        print(f"Logging Error: {e}")

def main_keyboard():
    markup = InlineKeyboardMarkup(row_width=2)
    btn_owner = InlineKeyboardButton("👑 Owner", url=f"https://t.me/{OWNER_USERNAME}")
    btn_support = InlineKeyboardButton("💬 Support", url=SUPPORT_CHANNEL)
    btn_update = InlineKeyboardButton("📢 Updates", url=UPDATE_CHANNEL)
    markup.add(btn_owner)
    markup.add(btn_support, btn_update)
    return markup

# ==========================================
# 📡 1. BACKEND API ENDPOINTS (FastAPI)
# ==========================================
@app.get("/")
def home():
    return {"status": "API & Bot are running successfully!"}

@app.get("/api/download")
def download_video(
    url: str = Query(..., description="Social Media Video URL"),
    key: str = Query(..., description="Your 30-Day API Key")
):
    # Key validation check in MongoDB
    user = users_collection.find_one({"api_key": key})
    if not user:
        raise HTTPException(status_code=403, detail="Invalid API Key! Please get a valid key from the bot.")
    
    # Check Expiry
    expiry_str = user.get("expiry_date")
    expiry_dt = datetime.strptime(expiry_str, "%Y-%m-%d %H:%M:%S")
    if datetime.now() > expiry_dt:
        raise HTTPException(status_code=403, detail="API Key Expired! Please renew it using /key command in the bot.")

    # Core yt-dlp downloading logic
    ydl_opts = {'format': 'best', 'quiet': True, 'no_warnings': True}
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return {
                "success": True,
                "title": info.get("title"),
                "thumbnail": info.get("thumbnail"),
                "duration": info.get("duration"),
                "platform": info.get("extractor_key"),
                "download_url": info.get("url") # Direct stream link for bot playback
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Streaming Error: {str(e)}")


# ==========================================
# 🤖 2. TELEGRAM BOT LOGIC (PyTelegramBotAPI)
# ==========================================
@bot.message_handler(commands=['start'])
def start_command(message):
    user_id = message.from_user.id
    first_name = message.from_user.first_name
    username = message.from_user.username or "No_Username"

    user = users_collection.find_one({"user_id": user_id})
    if not user:
        users_collection.insert_one({
            "user_id": user_id, "username": username, "first_name": first_name, "api_key": None, "expiry_date": None
        })
        log_text = f"🆕 *New User Started Bot!*\n\n👤 *Name:* {first_name}\n🆔 *ID:* `{user_id}`\n🔗 *Username:* @{username}"
        log_to_group(log_text)
    
    welcome_text = (
        f"👋 *Hello, {first_name}!*\n\n"
        f"Welcome to the *Media Downloader API System*.\n\n"
        f"💡 *Commands Available:*\n"
        f"🔑 `/key` - Generate or renew your 30 days API Key.\n"
        f"📊 `/status` - Check your active API status & key details."
    )
    bot.reply_to(message, welcome_text, reply_markup=main_keyboard(), parse_mode="Markdown")

@bot.message_handler(commands=['key'])
def key_command(message):
    user_id = message.from_user.id
    first_name = message.from_user.first_name
    username = message.from_user.username or "No_Username"

    user = users_collection.find_one({"user_id": user_id})
    if not user:
        users_collection.insert_one({"user_id": user_id, "username": username, "first_name": first_name, "api_key": None, "expiry_date": None})
        user = {"api_key": None, "expiry_date": None}

    current_key = user.get("api_key")
    expiry_str = user.get("expiry_date")
    now = datetime.now()
    renewed = False

    if not current_key or not expiry_str:
        new_key = generate_key_string(user_id)
        expiry_date = (now + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        users_collection.update_one({"user_id": user_id}, {"$set": {"api_key": new_key, "expiry_date": expiry_date}})
        current_key = new_key
        expiry_str = expiry_date
    else:
        expiry_dt = datetime.strptime(expiry_str, "%Y-%m-%d %H:%M:%S")
        if now > expiry_dt:
            new_key = generate_key_string(user_id)
            expiry_date = (now + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
            users_collection.update_one({"user_id": user_id}, {"$set": {"api_key": new_key, "expiry_date": expiry_date}})
            current_key = new_key
            expiry_str = expiry_date
            renewed = True

    api_example_url = f"`{API_BASE_URL}VIDEO_URL&key={current_key}`"
    response_msg = (
        f"🔑 *Your 30 Days API Key is Ready!*\n\n"
        f"👤 *User:* {first_name}\n"
        f"🔑 *API Key:* `{current_key}`\n"
        f"📅 *Expiry Date:* `{expiry_str}` (Auto-renews after 30 days)\n\n"
        f"📡 *Your API URL Structure:*\n"
        f"{api_example_url}"
    )
    bot.reply_to(message, response_msg, parse_mode="Markdown")

    log_status = "Renewed Key" if renewed else "Generated New Key"
    log_msg = f"🔑 *Key Action Alert!*\n\n👤 *User:* {first_name} (@{username})\n🆔 *ID:* `{user_id}`\n⚡ *Action:* {log_status}\n🔑 *Key:* `{current_key}`"
    log_to_group(log_msg)

@bot.message_handler(commands=['status'])
def status_command(message):
    user_id = message.from_user.id
    first_name = message.from_user.first_name

    user = users_collection.find_one({"user_id": user_id})
    if user and user.get("api_key"):
        api_key = user.get("api_key")
        expiry_str = user.get("expiry_date")
        expiry_dt = datetime.strptime(expiry_str, "%Y-%m-%d %H:%M:%S")
        
        if datetime.now() > expiry_dt:
            status_text = "🔴 *Expired* (Use `/key` to renew)"
        else:
            days_left = (expiry_dt - datetime.now()).days
            status_text = f"🟢 *Active* ({days_left} Days Remaining)"

        response = (
            f"📊 *User System Status*\n\n"
            f"👤 *Name:* {first_name}\n"
            f"🆔 *User ID:* `{user_id}`\n"
            f"🔑 *API Key:* `{api_key}`\n"
            f"⚡ *Status:* {status_text}\n"
            f"📆 *Expiry:* `{expiry_str}`"
        )
    else:
        response = "❌ Aapke paas abhi koi active API Key nahi hai. `/key` type karein."
    bot.reply_to(message, response, parse_mode="Markdown")


# ==========================================
# 🚀 3. MULTI-THREADING SERVER RUNNER
# ==========================================
def run_bot():
    print("Telegram Bot starting...")
    bot.infinity_polling()

if __name__ == "__main__":
    # Bot ko background thread mein start karein
    bot_thread = threading.Thread(target=run_bot)
    bot_thread.daemon = True
    bot_thread.start()

    # Web Server (FastAPI) ko main thread mein run karein (Railway port detect karega)
    port = int(os.environ.get("PORT", 5000))
    print(f"FastAPI Server starting on port {port}...")
    uvicorn.run(app, host="0.0.0.0", port=port)
