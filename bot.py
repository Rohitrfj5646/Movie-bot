"""
bot.py — Main Telegram Movie Bot

Commands (Admin only):
  /start       — Welcome
  /addmovie    — OMDB se search → links add → queue mein save
  /queue       — Pending movies list
  /posted      — Recently posted movies
  /delete <id> — Queue se movie hatao
  /postnow     — Abhi ek movie manually post karo
  /schedule    — Post timings dekhein / set karein
  /cancel      — Current action cancel

Flow:
  1. /addmovie → movie name type karo
  2. OMDB se results aate hain → choose karo
  3. Bot auto-fill: title, year, genre, language, rating, plot, poster
  4. Tum apni website ke download links daalo (480p, 720p etc.)
  5. Preview dekho → confirm karo → queue mein save
  6. Scheduler automatically channel pe post karta hai
"""

import os, logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ConversationHandler, filters, ContextTypes
)
import database as db
import omdb as omdb_api
import poster as p
import scheduler as sched

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
BOT_TOKEN     = os.getenv("BOT_TOKEN", "")
CHANNEL_ID    = os.getenv("CHANNEL_ID", "")
ADMIN_IDS_STR = os.getenv("ADMIN_IDS", "")
ADMIN_IDS     = [int(x.strip()) for x in ADMIN_IDS_STR.split(",") if x.strip()]

# ── Conversation states ───────────────────────────────────────────────────────
(
    SEARCH_QUERY,       # user types movie name
    PICK_RESULT,        # user picks from OMDB results
    ADD_LINKS,          # user adds download links one by one
    SCHEDULE_INPUT,     # user types new schedule times
) = range(4)

QUALITIES = ["480p", "720p", "1080p", "4K", "CAM", "HQ"]

# ── Helpers ───────────────────────────────────────────────────────────────────
def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS

def links_text(links: dict) -> str:
    if not links:
        return "  _(abhi koi link nahi)_"
    lines = []
    for q in ["480p", "720p", "1080p", "4K", "CAM", "HQ"]:
        if q in links:
            lines.append(f"  ✅ {q}: {links[q]}")
    for q, u in links.items():
        if q not in ["480p", "720p", "1080p", "4K", "CAM", "HQ"]:
            lines.append(f"  ✅ {q}: {u}")
    return "\n".join(lines)

def quality_keyboard(existing: dict) -> InlineKeyboardMarkup:
    """Buttons for each quality + Done."""
    rows = []
    row = []
    for i, q in enumerate(QUALITIES):
        tick = "✅ " if q in existing else ""
        row.append(InlineKeyboardButton(f"{tick}{q}", callback_data=f"ql_{q}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([
        InlineKeyboardButton("🗑 Remove a link", callback_data="ql_remove"),
        InlineKeyboardButton("✅ Done", callback_data="ql_done"),
    ])
    return InlineKeyboardMarkup(rows)

# ═════════════════════════════════════════════════════════════════════════════
# /start
# ═════════════════════════════════════════════════════════════════════════════
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("🚫 Private bot. Only admins.")
        return
    await update.message.reply_text(
        "👋 *Movie Bot Admin Panel*\n\n"
        "🎬 /addmovie — OMDB se movie search karke queue mein add karo\n"
        "📋 /queue — Pending movies list\n"
        "📢 /postnow — Abhi ek movie post karo\n"
        "🕐 /schedule — Auto-post timing set karo\n"
        "📜 /posted — Posted movies history\n"
        "🗑 /delete `<id>` — Queue se hatao\n"
        "❌ /cancel — Koi bhi action cancel karo",
        parse_mode="Markdown"
    )

# ═════════════════════════════════════════════════════════════════════════════
# /addmovie  conversation
# ═════════════════════════════════════════════════════════════════════════════
async def cmd_addmovie(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END
    ctx.user_data.clear()
    await update.message.reply_text(
        "🔍 *Movie ka naam likhein:*\n\nExample: `Pushpa 2` ya `KGF`",
        parse_mode="Markdown"
    )
    return SEARCH_QUERY

async def do_search(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.message.text.strip()
    msg = await update.message.reply_text("⏳ OMDB se dhundh raha hoon...")
    results = await omdb_api.search_movies(query)

    if not results:
        await msg.edit_text("❌ Koi movie nahi mili. Dusra naam try karein.\n\n/addmovie se dubara shuru karein.")
        return ConversationHandler.END

    ctx.user_data["search_results"] = results
    keyboard = []
    for i, m in enumerate(results):
        label = f"{m['title']} ({m['year']})"
        keyboard.append([InlineKeyboardButton(label, callback_data=f"pick_{i}")])
    keyboard.append([InlineKeyboardButton("❌ Cancel", callback_data="pick_cancel")])

    await msg.edit_text(
        "🎬 *Movie chunein:*",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return PICK_RESULT

async def do_pick(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    if q.data == "pick_cancel":
        await q.edit_message_text("❌ Cancelled.")
        ctx.user_data.clear()
        return ConversationHandler.END

    idx = int(q.data.split("_")[1])
    chosen = ctx.user_data["search_results"][idx]

    await q.edit_message_text(f"⏳ *{chosen['title']}* ki details fetch ho rahi hain...", parse_mode="Markdown")

    detail = await omdb_api.get_movie_detail(chosen["imdb_id"])
    if not detail:
        await q.edit_message_text("❌ Details fetch nahi hui. Dobara try karein.")
        return ConversationHandler.END

    ctx.user_data["movie"] = detail
    ctx.user_data["movie"]["links"] = {}

    await q.edit_message_text(
        f"✅ *{detail['title']}* ({detail['year']}) fetch ho gayi!\n\n"
        f"🎭 Genre: {detail['genre']}\n"
        f"🌐 Language: {detail['language']}\n"
        f"⭐ IMDB: {detail['imdb_rating']}\n"
        f"📅 Release: {detail['release_date']}\n\n"
        f"Ab *Download Links* daalo 👇",
        parse_mode="Markdown",
        reply_markup=quality_keyboard({})
    )
    return ADD_LINKS

# ── Download links step ───────────────────────────────────────────────────────
async def links_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """User taps a quality button."""
    q = update.callback_query
    await q.answer()
    data = q.data
    movie = ctx.user_data.get("movie", {})
    links: dict = movie.get("links", {})

    if data == "ql_done":
        if not links:
            await q.edit_message_text(
                "⚠️ Kam se kam ek download link daalna zaroori hai!\n\nQuality button dabao:",
                reply_markup=quality_keyboard(links)
            )
            return ADD_LINKS

        # Show preview + confirm
        preview = p.build_post(movie)
        await q.edit_message_text(
            f"👀 *Preview:*\n\n{preview}\n\n━━━━━━\nChannel pe post karna hai?",
            parse_mode="MarkdownV2",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("✅ Queue mein Add Karo", callback_data="confirm_add"),
                InlineKeyboardButton("✏️ Links Edit Karo", callback_data="confirm_edit"),
                InlineKeyboardButton("❌ Cancel", callback_data="confirm_cancel"),
            ]])
        )
        return ADD_LINKS

    if data == "ql_remove":
        if not links:
            await q.answer("Koi link nahi hai remove karne ke liye!", show_alert=True)
            return ADD_LINKS
        # Build remove keyboard
        rows = [[InlineKeyboardButton(f"🗑 {q_}", callback_data=f"rm_{q_}")] for q_ in links]
        rows.append([InlineKeyboardButton("⬅️ Back", callback_data="rm_back")])
        await q.edit_message_text("Kaunsa link remove karna hai?", reply_markup=InlineKeyboardMarkup(rows))
        return ADD_LINKS

    if data.startswith("rm_"):
        key = data[3:]
        if key == "back":
            await q.edit_message_text(
                f"*Download Links:*\n{links_text(links)}\n\nAur quality chunein ya Done dabao:",
                parse_mode="Markdown",
                reply_markup=quality_keyboard(links)
            )
            return ADD_LINKS
        links.pop(key, None)
        movie["links"] = links
        ctx.user_data["movie"] = movie
        await q.edit_message_text(
            f"🗑 `{key}` remove ho gaya!\n\n*Links abhi:*\n{links_text(links)}\n\nAur quality chunein ya Done:",
            parse_mode="Markdown",
            reply_markup=quality_keyboard(links)
        )
        return ADD_LINKS

    if data == "confirm_add":
        movie = ctx.user_data["movie"]
        db.add_movie(movie)
        pending_count = len(db.list_pending())
        await q.edit_message_text(
            f"✅ *{movie['title']}* queue mein add ho gayi!\n\n"
            f"📋 Queue mein ab *{pending_count}* movie(s) hain.\n\n"
            f"/queue se dekho | /postnow se abhi post karo",
            parse_mode="Markdown"
        )
        ctx.user_data.clear()
        return ConversationHandler.END

    if data == "confirm_edit":
        await q.edit_message_text(
            f"*Download Links:*\n{links_text(links)}\n\nQuality chunein:",
            parse_mode="Markdown",
            reply_markup=quality_keyboard(links)
        )
        return ADD_LINKS

    if data == "confirm_cancel":
        await q.edit_message_text("❌ Cancelled. Movie queue mein nahi gayi.")
        ctx.user_data.clear()
        return ConversationHandler.END

    # Quality button tapped → ask for URL
    quality = data[3:]  # strip "ql_"
    ctx.user_data["pending_quality"] = quality
    await q.edit_message_text(
        f"🔗 *{quality}* ka download link paste karo:\n\n"
        f"Example: `https://yoursite.com/movie-480p`\n\n"
        f"_/skip likhein agar yeh quality nahi hai_",
        parse_mode="Markdown"
    )
    return ADD_LINKS

async def links_url_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """User typed a URL for the chosen quality."""
    url = update.message.text.strip()
    quality = ctx.user_data.get("pending_quality", "")
    movie = ctx.user_data.get("movie", {})
    links = movie.get("links", {})

    if url.lower() != "/skip":
        if not url.startswith("http"):
            await update.message.reply_text("⚠️ Valid URL chahiye (http/https se shuru ho).\n\nDobara paste karo:")
            return ADD_LINKS
        links[quality] = url
        movie["links"] = links
        ctx.user_data["movie"] = movie

    ctx.user_data.pop("pending_quality", None)
    await update.message.reply_text(
        f"*Download Links abhi:*\n{links_text(links)}\n\nAur quality add karo ya Done karo:",
        parse_mode="Markdown",
        reply_markup=quality_keyboard(links)
    )
    return ADD_LINKS

# ═════════════════════════════════════════════════════════════════════════════
# /queue
# ═════════════════════════════════════════════════════════════════════════════
async def cmd_queue(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    pending = db.list_pending()
    if not pending:
        await update.message.reply_text("📋 Queue khaali hai.\n\n/addmovie se movie add karo.")
        return
    lines = [f"📋 *Pending Queue ({len(pending)} movies):*\n"]
    for m in pending:
        qualities = list(m["links"].keys())
        q_str = ", ".join(qualities) if qualities else "no links"
        lines.append(f"🎬 *ID {m['id']}:* {m['title']} ({m['year']})\n"
                      f"   📅 {m['release_date']} | 🔗 {q_str}\n")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

# ═════════════════════════════════════════════════════════════════════════════
# /posted
# ═════════════════════════════════════════════════════════════════════════════
async def cmd_posted(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    movies = db.list_posted(10)
    if not movies:
        await update.message.reply_text("📜 Abhi tak koi movie post nahi hui.")
        return
    lines = [f"📜 *Recently Posted (last 10):*\n"]
    for m in movies:
        posted = m.get("posted_at", "")[:16] if m.get("posted_at") else "N/A"
        lines.append(f"✅ *{m['title']}* ({m['year']}) — {posted}")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

# ═════════════════════════════════════════════════════════════════════════════
# /delete
# ═════════════════════════════════════════════════════════════════════════════
async def cmd_delete(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    args = ctx.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("Usage: `/delete <id>`\n\nID /queue se dekho.", parse_mode="Markdown")
        return
    mid = int(args[0])
    movie = db.get_movie_by_id(mid)
    if not movie:
        await update.message.reply_text(f"❌ ID {mid} nahi mili.")
        return
    db.delete_movie(mid)
    await update.message.reply_text(f"🗑 *{movie['title']}* queue se delete ho gayi.", parse_mode="Markdown")

# ═════════════════════════════════════════════════════════════════════════════
# /postnow  — manual trigger
# ═════════════════════════════════════════════════════════════════════════════
async def cmd_postnow(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    movie = db.get_next_pending()
    if not movie:
        await update.message.reply_text("📋 Queue mein koi movie nahi hai.\n\n/addmovie se add karo.")
        return

    caption = p.build_post(movie)
    try:
        poster_url = movie.get("poster_url", "")
        if poster_url and poster_url != "N/A":
            await ctx.bot.send_photo(
                chat_id=CHANNEL_ID,
                photo=poster_url,
                caption=caption,
                parse_mode="MarkdownV2"
            )
        else:
            await ctx.bot.send_message(
                chat_id=CHANNEL_ID,
                text=caption,
                parse_mode="MarkdownV2"
            )
        db.mark_posted(movie["id"])
        await update.message.reply_text(
            f"✅ *{movie['title']}* abhi channel pe post ho gayi!",
            parse_mode="Markdown"
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Error: `{e}`", parse_mode="Markdown")

# ═════════════════════════════════════════════════════════════════════════════
# /schedule  conversation
# ═════════════════════════════════════════════════════════════════════════════
async def cmd_schedule(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return ConversationHandler.END

    s = db.get_schedule()
    times_str = "  " + "\n  ".join(s["times"]) if s["times"] else "  (koi time set nahi)"
    status = "🟢 ON" if s["enabled"] else "🔴 OFF"

    await update.message.reply_text(
        f"🕐 *Auto-Post Schedule*\n\n"
        f"Status: {status}\n"
        f"Post times (IST):\n{times_str}\n\n"
        f"Kya karna hai?",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("✏️ Times Change Karo", callback_data="sch_edit")],
            [InlineKeyboardButton("🟢 Enable", callback_data="sch_on"),
             InlineKeyboardButton("🔴 Disable", callback_data="sch_off")],
            [InlineKeyboardButton("❌ Close", callback_data="sch_close")],
        ])
    )
    return SCHEDULE_INPUT

async def schedule_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()

    if q.data == "sch_close":
        await q.edit_message_text("✅ Schedule menu band.")
        return ConversationHandler.END

    if q.data == "sch_on":
        s = db.get_schedule()
        db.save_schedule(s["times"], True)
        sched.rebuild_schedule()
        await q.edit_message_text("🟢 Auto-post *enabled*!", parse_mode="Markdown")
        return ConversationHandler.END

    if q.data == "sch_off":
        s = db.get_schedule()
        db.save_schedule(s["times"], False)
        sched.rebuild_schedule()
        await q.edit_message_text("🔴 Auto-post *disabled*.", parse_mode="Markdown")
        return ConversationHandler.END

    if q.data == "sch_edit":
        await q.edit_message_text(
            "🕐 *Naye post times daalo* (IST, 24hr format)\n\n"
            "• Ek line pe ek time (HH:MM)\n"
            "• Max 10 times\n"
            "• Kam se kam 1 time\n\n"
            "*Example:*\n```\n09:00\n13:00\n18:00\n21:00\n```\n\n"
            "Abhi type karo 👇",
            parse_mode="Markdown"
        )
        return SCHEDULE_INPUT

    return SCHEDULE_INPUT

async def schedule_text_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    raw = update.message.text.strip()
    lines = [l.strip() for l in raw.splitlines() if l.strip()]

    valid = []
    errors = []
    for t in lines:
        parts = t.split(":")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            hh, mm = int(parts[0]), int(parts[1])
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                valid.append(f"{hh:02d}:{mm:02d}")
            else:
                errors.append(t)
        else:
            errors.append(t)

    if not valid:
        await update.message.reply_text(
            "❌ Koi valid time nahi mila!\n\n"
            "Format: `HH:MM` (e.g. `09:00`)\nDobara try karo:",
            parse_mode="Markdown"
        )
        return SCHEDULE_INPUT

    if len(valid) > 10:
        valid = valid[:10]
        await update.message.reply_text("⚠️ Max 10 times allowed. Pehle 10 use kar raha hoon.")

    s = db.get_schedule()
    db.save_schedule(valid, bool(s["enabled"]))
    sched.rebuild_schedule()

    summary = "\n".join([f"  🕐 {t}" for t in valid])
    err_msg = f"\n\n⚠️ Ye invalid the (ignore kiye):\n  {', '.join(errors)}" if errors else ""

    await update.message.reply_text(
        f"✅ *Schedule saved!*\n\n{summary}{err_msg}\n\n"
        f"Ab yeh times pe auto-post hoga. /postnow se manually bhi kar sakte ho.",
        parse_mode="Markdown"
    )
    return ConversationHandler.END

# ═════════════════════════════════════════════════════════════════════════════
# /cancel
# ═════════════════════════════════════════════════════════════════════════════
async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text("❌ Action cancel kar diya.")
    return ConversationHandler.END

# ═════════════════════════════════════════════════════════════════════════════
# Main
# ═════════════════════════════════════════════════════════════════════════════
def main():
    db.init_db()

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )
    app.bot_data["channel_id"] = CHANNEL_ID

    # ── addmovie conversation ──────────────────────────────────────────────
    addmovie_conv = ConversationHandler(
        entry_points=[CommandHandler("addmovie", cmd_addmovie)],
        states={
            SEARCH_QUERY: [MessageHandler(filters.TEXT & ~filters.COMMAND, do_search)],
            PICK_RESULT:  [CallbackQueryHandler(do_pick, pattern=r"^pick_")],
            ADD_LINKS: [
                CallbackQueryHandler(links_callback, pattern=r"^(ql_|rm_|confirm_)"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, links_url_input),
            ],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
        allow_reentry=True,
    )

    # ── schedule conversation ──────────────────────────────────────────────
    schedule_conv = ConversationHandler(
        entry_points=[CommandHandler("schedule", cmd_schedule)],
        states={
            SCHEDULE_INPUT: [
                CallbackQueryHandler(schedule_callback, pattern=r"^sch_"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, schedule_text_input),
            ],
        },
        fallbacks=[CommandHandler("cancel", cmd_cancel)],
    )

    app.add_handler(CommandHandler("start",   cmd_start))
    app.add_handler(CommandHandler("queue",   cmd_queue))
    app.add_handler(CommandHandler("posted",  cmd_posted))
    app.add_handler(CommandHandler("delete",  cmd_delete))
    app.add_handler(CommandHandler("postnow", cmd_postnow))
    app.add_handler(addmovie_conv)
    app.add_handler(schedule_conv)

    # Start scheduler
    sched.start_scheduler(app)

    logger.info("🤖 Bot polling shuru ho gaya...")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
