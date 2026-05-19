"""
poster.py — Telegram post message builder
"""

import os

CHANNEL_ID = os.getenv("CHANNEL_ID", "@your_channel")

QUALITY_EMOJI = {
    "480p":  "📱",
    "720p":  "💻",
    "1080p": "🖥️",
    "4K":    "🎯",
    "CAM":   "📷",
    "HQ":    "✨",
}

def stars(rating_str: str) -> str:
    try:
        r = float(str(rating_str).replace(",", "."))
        return "⭐" * int(r / 2)
    except:
        return "⭐"

def build_post(movie: dict) -> str:
    """
    Build the Telegram channel post caption.
    movie dict comes from database.get_movie_by_id() or get_next_pending()
    """
    links: dict = movie.get("links", {})

    # ── Download links block ──────────────────────────────────────────────
    if links:
        dl_lines = []
        order = ["480p", "720p", "1080p", "4K", "CAM", "HQ"]
        shown = []
        for q in order:
            if q in links:
                emoji = QUALITY_EMOJI.get(q, "📥")
                dl_lines.append(f"{emoji} [{q}]({links[q]})")
                shown.append(q)
        # any extra keys not in standard order
        for q, url in links.items():
            if q not in shown:
                dl_lines.append(f"📥 [{q}]({url})")
        dl_block = "\n".join(dl_lines)
    else:
        dl_block = "_Links available soon_"

    # ── Rating stars ──────────────────────────────────────────────────────
    rating     = movie.get("imdb_rating", "N/A")
    star_str   = stars(rating)

    # ── Escape characters that break MarkdownV2 ───────────────────────────
    def esc(s):
        for ch in r"_*[]()~`>#+-=|{}.!":
            s = s.replace(ch, f"\\{ch}")
        return s

    title       = esc(movie.get("title",        "N/A"))
    year        = esc(movie.get("year",          "N/A"))
    release     = esc(movie.get("release_date",  "N/A"))
    genre       = esc(movie.get("genre",         "N/A"))
    language    = esc(movie.get("language",      "N/A"))
    runtime     = esc(movie.get("runtime",       "N/A"))
    director    = esc(movie.get("director",      "N/A"))
    cast        = esc(movie.get("cast",          "N/A"))
    plot        = esc(movie.get("plot",          "N/A"))
    channel_esc = esc(CHANNEL_ID)

    text = (
        f"🎬 *{title}* \\({year}\\)\n\n"
        f"📅 *Release Date:* {release}\n"
        f"🎭 *Genre:* {genre}\n"
        f"🌐 *Language:* {language}\n"
        f"⏱️ *Runtime:* {runtime}\n"
        f"⭐ *IMDB:* {esc(rating)} {star_str}\n"
        f"🎬 *Director:* {director}\n"
        f"👥 *Cast:* {cast}\n\n"
        f"📖 *Story:*\n{plot}\n\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"📥 *Download Links:*\n{dl_block}\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"🔔 *Join:* {channel_esc}"
    )
    return text
