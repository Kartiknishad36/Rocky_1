import asyncio
import logging
import os
import re
import sqlite3
import uuid
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    ChatJoinRequestHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

# Configuration - Token from environment variable (Railway best practice)
TOKEN = os.environ.get("TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise ValueError("TOKEN or TELEGRAM_BOT_TOKEN environment variable is required")

ADMIN_USERNAME = "@APKA_ROCKY1"

# Episodes 1 to 600 channels: (chat_id_or_username, button_label, invite_url)
CHANNELS_1_TO_600 = [
    (-1005671088535, "Join Channel 1", "https://t.me/+MlYLehRRVi4xODVl"),
    (-1003867434444, "Join Channel 2", "https://t.me/+Lx0KAGP9phw1MGNl"),
    ("@The_Beast_Guru_Pocket_FM1", "Join Channel 3",
     "https://t.me/The_Beast_Guru_Pocket_FM1"),
    ("@God_King_Emperor_Pocket_FM38", "Join Channel 4",
     "https://t.me/God_King_Emperor_Pocket_FM38"),
    ("@Primodal_good_24", "Join Channel 5", "https://t.me/Primodal_good_24"),
    (-1003554046727, "Join Channel 6", "https://t.me/+5Y_sn4gpa0ZhZjQ0"),
]

# Episodes 601+ channels: (chat_id_or_username, button_label, invite_url)
CHANNELS_601_PLUS = [
    (-1003554046727, "Join Channel 1", "https://t.me/+5Y_sn4gpa0ZhZjQ0"),
    ("@divine_systam_pocket_fm", "Join Channel 2",
     "https://t.me/divine_systam_pocket_fm"),
    (-1003723674671, "Join Channel 3", "https://t.me/+cO046O-n_3hmMjhl"),
    (-1003984334949, "Join Channel 4", "https://t.me/+TrMf_pnqqHszYWE0"),
    ("@The_Return_Of_Tiger32", "Join Channel 5", "https://t.me/The_Return_Of_Tiger32"),
    ("@King_of_Dregan", "Join Channel 6", "https://t.me/King_of_Dregan"),
]

# Owner details
OWNER_ID = 9262770670
OWNER_USERNAME = "@Romiyo_23"

# Admin details (3 admins)
ADMIN_IDS = [7792793475, 8656542871, 5996741455]
ADMINS = {
    7792793475: "@killer9703",
    8656542871: "@APKA_ROCKY1",
    5996741455: "@Ego_Me",
}

# Stores (user_id, normalized_chat_identifier)
join_request_pending_pairs = set()
active_deliveries = {}
WAITING_FOR_START_LINK = 1
WAITING_FOR_END_LINK = 2


def normalize_chat_key(chat_id):
    return str(chat_id).strip().lower()


async def post_init(application):
    commands = [
        BotCommand("createbatch", "Batch create karne ke liye"),
        BotCommand("announce", "Announcement send karne ke liye"),
        BotCommand("cancel", "Process cancel karne ke liye"),
        BotCommand("help", "Commands ki jaankari ke liye"),
        BotCommand("start", "Start the bot"),
    ]
    await application.bot.set_my_commands(commands)


def init_db():
    conn = sqlite3.connect("batches.db")
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS batches (
            token TEXT PRIMARY KEY,
            source_chat_id INTEGER,
            start_id INTEGER,
            end_id INTEGER
        )
        """
    )
    conn.commit()
    conn.close()


def save_batch_to_db(token, source_chat_id, start_id, end_id):
    conn = sqlite3.connect("batches.db")
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO batches (token, source_chat_id, start_id, end_id) VALUES (?, ?, ?, ?)",
        (token, source_chat_id, start_id, end_id),
    )
    conn.commit()
    conn.close()


def get_batch_from_db(token):
    conn = sqlite3.connect("batches.db")
    cursor = conn.cursor()
    cursor.execute(
        "SELECT source_chat_id, start_id, end_id FROM batches WHERE token = ?",
        (token,),
    )
    result = cursor.fetchone()
    conn.close()
    return result


def get_channels_for_batch(start_id, end_id):
    if end_id <= 600:
        return CHANNELS_1_TO_600
    return CHANNELS_601_PLUS


def build_channel_keyboard(channel_items):
    keyboard = []
    row = []
    for _, label, url in channel_items:
        row.append(InlineKeyboardButton(label, url=url))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    keyboard.append([InlineKeyboardButton("Try Again", callback_data="try_again")])
    return InlineKeyboardMarkup(keyboard)


def parse_telegram_link(link):
    link = link.strip()
    private_match = re.search(r"t\.me/c/(\d+)/(\d+)", link)
    if private_match:
        return (
            int(f"-100{private_match.group(1)}"),
            int(private_match.group(2)),
        )
    public_match = re.search(r"t\.me/([^/]+)/(\d+)", link)
    if public_match:
        return (f"@{public_match.group(1)}", int(public_match.group(2)))
    raise ValueError("Invalid Telegram link format")


def is_authorized(user_id):
    return user_id == OWNER_ID or user_id in ADMIN_IDS


async def track_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    req = update.chat_join_request
    user_id = req.from_user.id
    join_request_pending_pairs.add((user_id, normalize_chat_key(req.chat.id)))
    if req.chat.username:
        join_request_pending_pairs.add(
            (user_id, normalize_chat_key(f"@{req.chat.username}"))
        )


async def get_missing_channels(bot, user_id, channel_items):
    missing = []
    for chat_id, label, url in channel_items:
        if (user_id, normalize_chat_key(chat_id)) in join_request_pending_pairs:
            continue
        try:
            member = await bot.get_chat_member(
                chat_id=chat_id, user_id=user_id
            )
            if member.status in ["left", "kicked"]:
                missing.append((chat_id, label, url))
        except Exception:
            missing.append((chat_id, label, url))
    return missing


async def delete_message_after_delay(bot, chat_id, message_id, delay=2400):
    await asyncio.sleep(delay)
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception as e:
        logging.error(f"Error deleting message {message_id}: {e}")


async def start_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    user_name = update.effective_user.first_name
    await update.message.reply_text(f"Welcome {user_name} to Audio Bot!")


async def start_conversation(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    if not is_authorized(update.effective_user.id):
        await update.message.reply_text(
            "Aapko yeh command use karne ki permission nahi hai."
        )
        return ConversationHandler.END
    await update.message.reply_text("Please provide the link of the FIRST episode.")
    return WAITING_FOR_START_LINK


async def get_start_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    link = update.message.text
    try:
        chat_id, message_id = parse_telegram_link(link)
        context.user_data["start_id"] = message_id
        context.user_data["source_chat_id"] = chat_id
        await update.message.reply_text("Please provide the link of the LAST episode.")
        return WAITING_FOR_END_LINK
    except ValueError:
        await update.message.reply_text(
            "Invalid link format. Please send a valid Telegram message link."
        )
        return WAITING_FOR_START_LINK


async def get_end_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    link = update.message.text
    try:
        end_chat_id, end_id = parse_telegram_link(link)
        start_id = context.user_data.get("start_id")
        source_chat_id = context.user_data.get("source_chat_id")
        if not start_id or not source_chat_id:
            await update.message.reply_text(
                "Session expired. Please start again with '/createbatch'."
            )
            return ConversationHandler.END
        if end_chat_id != source_chat_id:
            await update.message.reply_text(
                "Dono links alag channels ke hain! Kripya same channel ka last link bhejin."
            )
            return WAITING_FOR_END_LINK
        if end_id < start_id:
            await update.message.reply_text(
                "The last episode ID cannot be smaller than the first. Please send the link again."
            )
            return WAITING_FOR_END_LINK
        batch_token = str(uuid.uuid4())[:8]
        save_batch_to_db(batch_token, source_chat_id, start_id, end_id)
        bot_username = (await context.bot.get_me()).username
        deep_link = f"https://t.me/{bot_username}?start={batch_token}"
        await update.message.reply_text(
            f"Batch created successfully! Here is your unique link:\n{deep_link}"
        )
        context.user_data.clear()
        return ConversationHandler.END
    except ValueError:
        await update.message.reply_text(
            "Invalid link format. Please send a valid Telegram message link."
        )
        return WAITING_FOR_END_LINK


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Process cancelled.")
    context.user_data.clear()
    return ConversationHandler.END


async def handle_start_payload(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    user = update.effective_user
    user_name = user.first_name if user.first_name else "User"
    if context.args:
        batch_token = context.args[0]
        context.user_data["batch_token"] = batch_token
        batch_data = get_batch_from_db(batch_token)
        if not batch_data:
            await update.message.reply_text("Invalid or expired batch link.")
            return
        _, start_id, end_id = batch_data
        channel_items = get_channels_for_batch(start_id, end_id)
        reply_markup = build_channel_keyboard(channel_items)
        welcome_text = (
            f"❤️ HEY {user_name.upper()}\n\n"
            f"TO USE THIS BOT, YOU MUST\n"
            f"JOIN ALL [{len(channel_items)}] CHANNELS.\n\n"
            f"JOIN ALL CHANNELS AND PRESS 'TRY AGAIN'"
        )
        await update.message.reply_text(
            welcome_text, reply_markup=reply_markup
        )
    else:
        await update.message.reply_text(f"Welcome {user_name} to Audio Bot!")


async def button_click(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    user_id = query.from_user.id
    user_name = query.from_user.first_name if query.from_user.first_name else "User"
    if query.data == "cancel_delivery":
        active_deliveries[user_id] = False
        await query.answer("Stopping episode delivery...")
        await query.edit_message_text(" delivery cancelled.")
        return
    if query.data == "try_again":
        batch_token = context.user_data.get("batch_token")
        if not batch_token:
            await query.answer(
                "Session expired or link invalid. Please click deep link again.",
                show_alert=True,
            )
            return
        batch_data = get_batch_from_db(batch_token)
        if not batch_data:
            await query.answer(
                "Invalid or expired batch link.", show_alert=True
            )
            return
        source_chat_id, start_id, end_id = batch_data
        required_channels = get_channels_for_batch(start_id, end_id)
        missing_channels = await get_missing_channels(
            context.bot, user_id, required_channels
        )
        if missing_channels:
            missing_count = len(missing_channels)
            reply_markup = build_channel_keyboard(missing_channels)
            missing_text = (
                f"❤️ HEY {user_name.upper()}\n\n"
                f"YOU HAVE NOT JOINED [{missing_count}] CHANNELS YET.\n"
                f"PLEASE JOIN REMAINING CHANNELS AND PRESS 'TRY AGAIN'"
            )
            await query.answer(
                f"Please join the remaining {missing_count} channel(s) first.",
                show_alert=True,
            )
            try:
                await query.edit_message_text(
                    missing_text, reply_markup=reply_markup
                )
            except Exception:
                pass
            return
        active_deliveries[user_id] = True
        cancel_markup = InlineKeyboardMarkup(
            [[InlineKeyboardButton("❌ Cancel Delivery", callback_data="cancel_delivery")]]
        )
        await query.answer("Membership verified! Sending episodes...")
        await query.edit_message_text(
            "Membership verified! Sending episodes...\nPress Cancel below to stop.",
            reply_markup=cancel_markup,
        )
        cancelled = False
        for msg_id in range(start_id, end_id + 1):
            if not active_deliveries.get(user_id, False):
                cancelled = True
                break
            try:
                sent_msg = await context.bot.copy_message(
                    chat_id=user_id,
                    from_chat_id=source_chat_id,
                    message_id=msg_id,
                    protect_content=True,
                )
                asyncio.create_task(
                    delete_message_after_delay(
                        context.bot, user_id, sent_msg.message_id
                    )
                )
                await asyncio.sleep(0.5)
            except Exception as e:
                logging.error(
                    f"Error copying message ID {msg_id} from {source_chat_id}: {e}"
                )
        active_deliveries.pop(user_id, None)
        if not cancelled:
            try:
                await query.edit_message_text("✅ All episodes sent!")
            except Exception:
                pass
        final_text = (
            "Thank you connecting with Story Bot. "
            "Need more help? Contact us @killer9703 😊✨"
        )
        await context.bot.send_message(chat_id=user_id, text=final_text)


async def announce_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
    if not is_authorized(update.effective_user.id):
        await update.message.reply_text(
            "Aapko yeh command use karne ki permission nahi hai."
        )
        return
    if not context.args:
        await update.message.reply_text(
            "Kriya announcement message likhein.\nExample: /announce Hello Users!"
        )
        return
    announcement_text = " ".join(context.args)
    try:
        sent_message = await context.bot.send_message(
            chat_id=update.effective_chat.id, text=announcement_text
        )
        await context.bot.pin_chat_message(
            chat_id=update.effective_chat.id, message_id=sent_message.message_id
        )
    except Exception as e:
        logging.error(f"Error sending or pinning announcement: {e}")
        await update.message.reply_text(
            "Announcement send ya pin karne mein error aaya."
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = (
        f"Bot ke commands:\n"
        f"/createbatch - Batch create karne ke liye (Admins only)\n"
        f"/announce - Announcement send karne ke liye (Admins only)\n"
        f"/cancel - Chal rahi process cancel karne ke liye\n"
        f"/help - Commands ki jaankari ke liye\n"
        f"/start - Start the bot"
    )
    await update.message.reply_text(help_text)


if __name__ == "__main__":
    logging.basicConfig(
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        level=logging.INFO
    )
    init_db()
    application = (
        ApplicationBuilder()
        .token(TOKEN)
        .concurrent_updates(True)
        .post_init(post_init)
        .build()
    )
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("createbatch", start_conversation)],
        states={
            WAITING_FOR_START_LINK: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_start_link)
            ],
            WAITING_FOR_END_LINK: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_end_link)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    application.add_handler(conv_handler)
    application.add_handler(CommandHandler("start", handle_start_payload))
    application.add_handler(CallbackQueryHandler(button_click))
    application.add_handler(ChatJoinRequestHandler(track_join_request))
    application.add_handler(CommandHandler("announce", announce_command))
    application.add_handler(CommandHandler("cancel", cancel))
    application.add_handler(CommandHandler("help", help_command))
    application.run_polling(allowed_updates=Update.ALL_TYPES)
