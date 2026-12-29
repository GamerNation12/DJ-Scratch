import os
from dotenv import load_dotenv

# Load .env from the most likely locations (local CWD first, then repo root).
# This keeps `python main.py` working whether you run it from discord-bot/ or the repo root.
_HERE = os.path.dirname(os.path.abspath(__file__))  # .../discord-bot/src/core
_BOT_DIR = os.path.dirname(os.path.dirname(_HERE))  # .../discord-bot
_ROOT_DIR = os.path.dirname(_BOT_DIR)                # repo root
for _p in (os.path.join(os.getcwd(), ".env"), os.path.join(_BOT_DIR, ".env"), os.path.join(_ROOT_DIR, ".env")):
    if os.path.isfile(_p):
        load_dotenv(_p, override=False)
load_dotenv(override=False)

class Log:
    RESET = '\033[0m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    CYAN = '\033[96m'
    MAGENTA = '\033[95m'

OWNER_ID = int(os.getenv("OWNER_ID", "759433582107426816").strip() or "759433582107426816")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
POSTGRES_URL = os.getenv("POSTGRES_URL", "").strip()

# No hardcoded fallbacks: secrets must come from the environment (.env locally,
# server env vars in production). Fail fast with a clear message instead of
# silently running with someone else's key.
LASTFM_API_KEY = os.getenv("LASTFM_API_KEY", "").strip().strip('"').strip("'")
LASTFM_API_SECRET = os.getenv("LASTFM_API_SECRET", "").strip().strip('"').strip("'")
if not LASTFM_API_KEY or not LASTFM_API_SECRET:
    raise RuntimeError(
        "LASTFM_API_KEY / LASTFM_API_SECRET are not set. "
        "Add them to your .env (see .env.example) or server environment."
    )
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

# Servers where dot-prefixed messages (e.g. .fmbot's `.fm`) from non-bots get
# auto-deleted. Your server is hardcoded; add more via DOT_DELETE_GUILD_IDS
# (comma-separated). Your server only — never turn this on globally.
_HOME_DOT_DELETE_GUILDS = {"1360772594122358834"}
DOT_DELETE_GUILD_IDS = frozenset(
    {g.strip() for g in os.getenv("DOT_DELETE_GUILD_IDS", "").split(",") if g.strip()}
    | _HOME_DOT_DELETE_GUILDS
)

# Servers where the "hee hee" -> Michael Jackson gif auto-reply is turned off.
HEE_HEE_DISABLED_GUILD_IDS = frozenset({"1537331621798088764"})

COOLDOWN_FILE = "cooldowns.json"

CURRENT_UPDATE_VERSION = "v1.4.0"
CURRENT_UPDATE_MESSAGE = """🎉 **DJ Scratch Update `v1.4.0`** 🎉

✨ **New Feature:** Added `.streakhistory` (and `/streakhistory`) commands! You can now view all your past artist streaks across multiple pages. Aliases: `.strs` and `.strh`.

🔧 **Update:** The `.streak` system now perfectly mimics `.fmbot`! Your streak history is now only saved and recorded if you reach a streak of **25 or more consecutive plays**.

*(You can disable these update notifications in `/settings`)*"""

from src.core.theme import Theme

LASTFM_COLOR = Theme.PRIMARY

PERIOD_MAP = {
    '7d': '7day',
    '1m': '1month',
    '3m': '3month',
    '6m': '6month',
    '1y': '12month',
    'all': 'overall'
}

PERIOD_TO_DAYS = {
    '7d': 7, '7day': 7,
    '1m': 30, '1month': 30,
    '3m': 90, '3month': 90,
    '6m': 180, '6month': 180,
    '1y': 365, '12m': 365, '12month': 365,
    'all': 99999, 'overall': 99999
}
