import asyncio
import discord
from discord.ext import commands
from discord import app_commands
import os

from src.core.database import format_name
from src.core.config import OWNER_ID
from src.core.spotify import (
    spotify_play_track, spotify_pause_playback, spotify_skip_to_next,
    spotify_skip_to_previous, spotify_add_to_queue, spotify_like_track,
    spotify_unlike_track, search_spotify_track, search_spotify_tracks,
    search_spotify_album, search_spotify_artist_full, fetch_spotify_by_id,
    parse_spotify_url, get_user_spotify_access_token,
    get_currently_playing_track, get_spotify_queue, is_track_liked
)


def _norm_link_name(s):
    import re
    s = (s or "").lower()
    s = re.sub(r"\(.*?\)|\[.*?]", "", s)  # drop (remastered...), [explicit]
    s = s.replace("&", " and ").replace("+", " and ")
    # "Ghosts 'n' Stuff" vs "Ghosts N Stuff": apostrophes must not veto.
    s = s.replace("'", "").replace("’", "").replace("‘", "").replace("`", "")
    s = re.sub(r"[^a-z0-9\s]", " ", s)  # ./-/ etc. so punctuation can't veto a match
    return re.sub(r"\s+", " ", s).strip()


_VERSION_RE = None

def _version_re():
    import re
    global _VERSION_RE
    if _VERSION_RE is None:
        # Trailing version suffixes: "- Extended Mix", "(remastered ...)",
        # "radio edit", "club mix", "sped up", etc. Stripped only for
        # comparison — the display name is untouched.
        _VERSION_RE = re.compile(
            r"\s*[-\u2013\u2014|/]?\s*\(?\s*(extended mix|extended|radio edit|radio mix|"
            r"club mix|original mix|remaster(?:ed)?(?: \d{4})?|\d{4} remaster|"
            r"deluxe(?: edition)?|explicit|clean|sped up|slowed(?: \+ reverb)?|"
            r"nightcore|live|acoustic|demo|instrumental|karaoke|remix|mix|"
            r"version|edit|single version|album version)\)?\s*$",
            re.IGNORECASE,
        )
    return _VERSION_RE


def _base_title(s):
    """Title with version suffixes/features stripped for fuzzy matching."""
    import re
    t = _norm_link_name(s)
    # Drop "feat. X" / "ft. X" / "featuring X" tails first.
    t = re.sub(r"\s+(feat|ft|featuring)\.?\s+.*$", "", t).strip()
    # Strip one version suffix, then re-check (e.g. "X - Remastered 2011").
    for _ in range(2):
        nt = _version_re().sub("", t).strip()
        nt = re.sub(r"\s+", " ", nt)
        if nt == t or len(nt) < 3:
            break
        t = nt
    return t


def _tokens(s):
    stop = {"the", "a", "an", "and", "feat", "ft", "featuring", "vs", "x"}
    return [w for w in _norm_link_name(s).split() if w and w not in stop and len(w) > 1]


def _titles_overlap(a, b):
    na, nb = _norm_link_name(a), _norm_link_name(b)
    if not na or not nb or len(na) < 3 or len(nb) < 3:
        return False
    if na == nb or na in nb or nb in na:
        return True
    # Version-tolerant: "Ghosts n Stuff - Extended Mix" vs "Ghosts n Stuff".
    ba, bb = _base_title(a), _base_title(b)
    if ba and bb and len(ba) >= 3 and len(bb) >= 3:
        if ba == bb or ba in bb or bb in ba:
            return True
    # Token overlap fallback: "ghosts n stuff extended mix" shares 3/4
    # meaningful tokens with "ghosts n stuff" — same song, extra suffix.
    ta, tb = set(_tokens(a)), set(_tokens(b))
    if ta and tb:
        inter = ta & tb
        if inter:
            # All tokens of the shorter title present in the longer one.
            if len(inter) == min(len(ta), len(tb)):
                return True
            # High Jaccard similarity (typo/version tolerant).
            union = ta | tb
            if len(inter) / max(1, len(union)) >= 0.5 and len(inter) >= 2:
                return True
    return False


def _artist_agrees(want_artist, got_artists):
    import re
    wa = _norm_link_name(want_artist)
    if not wa:
        return False
    for g in got_artists or []:
        ng = _norm_link_name(g)
        if not ng:
            continue
        sa, sb = re.sub(r"^the\s+", "", wa), re.sub(r"^the\s+", "", ng)
        if sa and sa == sb:
            return True
        if len(wa) >= 4 and len(ng) >= 4 and (wa in ng or ng in wa):
            return True
    return False


def _match_score(song, artist, info):
    """Higher = better match. -1 means reject (wrong artist)."""
    name = info.get("name") or ""
    artists = info.get("artists") or []
    if not _artist_agrees(artist, artists):
        return -1
    if _norm_link_name(song) == _norm_link_name(name):
        return 100
    if _base_title(song) == _base_title(name):
        return 90
    na, nb = _norm_link_name(song), _norm_link_name(name)
    if na and nb and (na in nb or nb in na):
        return 80
    ba, bb = _base_title(song), _base_title(name)
    if ba and bb and (ba in bb or bb in ba):
        return 70
    ta, tb = set(_tokens(song)), set(_tokens(name))
    if ta and tb:
        inter = ta & tb
        if inter and len(inter) == min(len(ta), len(tb)):
            return 60
        union = ta | tb
        if union and len(inter) / len(union) >= 0.5 and len(inter) >= 2:
            return 50 + len(inter)
    return -1


def _best_track_match(results, song, artist):
    """Best Spotify result that is actually the same song by the same artist.

    Bare ,sp resolves your current track via search — without this, a fuzzy
    top hit for a different song gets embedded as if it were yours.
    Scored (exact > version-stripped > substring > token overlap) so
    "Ghosts 'n' Stuff - Extended Mix" matches Spotify's "Ghosts 'n' Stuff"
    instead of erroring out.
    """
    best, best_score = None, -1
    for info in results or []:
        try:
            s = _match_score(song, artist, info)
        except Exception:
            continue
        if s > best_score:
            best, best_score = info, s
    return best if best_score >= 0 else None


def _link_query_variants(song, artist):
    """Search strings to try in order. Spotify treats "-" as NOT, so the
    raw "Title - Extended Mix artist" query can exclude the very mix we
    want — the stripped/base variants recover it."""
    import re
    song = (song or "").strip()
    artist = (artist or "").strip()
    base = _base_title(song) or _norm_link_name(song) or song
    # "track:/artist:" field query avoids the "-" exclusion behaviour.
    field_q = None
    if base and artist:
        field_q = f"track:{base} artist:{artist}"
    seen, out = set(), []
    for q in (
        f"{song} {artist}".strip(),
        f"{base} {artist}".strip() if base != song else None,
        field_q,
        f"{base}".strip() if base else None,
    ):
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return [q for q in out if q]


def _link_required_embed(user_id):
    app_url = os.getenv("NEXT_PUBLIC_APP_URL", "https://dj-scratch.is-a-fullstack.dev")
    return discord.Embed(color=0xFF0000, description=f"❌ You need to link your Spotify account first! [Connect here]({app_url}/api/auth/spotify?user_id={user_id})")


def _pretty_spotify_error(res):
    """Turn raw Spotify API failures into human messages (fmbot tells you why)."""
    s = str(res)
    if s == "no_token":
        return "❌ You need to link your Spotify account first! Use `,login` to connect."
    if "PREMIUM_REQUIRED" in s:
        return "❌ Spotify Premium is required for playback control."
    if "NO_ACTIVE_DEVICE" in s:
        return "❌ No active Spotify device. Open Spotify on your phone or computer first."
    if "Permissions missing" in s or "PERMISSION" in s.upper():
        return "❌ Spotify didn't grant that permission. Disconnect and link Spotify again with `,login`."
    return f"❌ Failed: {s[:200]}"


def _is_owner(user_id) -> bool:
    """Spotify app is in dev mode -> only the owner can authorize."""
    try:
        return int(user_id) == int(OWNER_ID)
    except Exception:
        return False


async def _deny_interaction(interaction: discord.Interaction):
    """Owner-gate reply that tolerates expired interactions (404/10062).

    Non-owner slash uses can arrive after the 3s interaction window (slow
    loop, client retries). Swallow Unknown-interaction instead of traceback.
    """
    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=_owner_only_embed(), ephemeral=True)
        else:
            await interaction.response.send_message(embed=_owner_only_embed(), ephemeral=True)
    except discord.errors.NotFound:
        pass


async def _safe_defer(interaction: discord.Interaction, *, ephemeral: bool = False) -> bool:
    """Defer tolerating expired interactions. False = token dead, caller must return."""
    try:
        if interaction.response.is_done():
            return True
        await interaction.response.defer(ephemeral=ephemeral)
        return True
    except discord.errors.NotFound:
        return False


def _owner_only_embed():
    from src.core.theme import Theme
    return Theme.get_premium_embed(
        title="Spotify Owner-Only",
        description=(
            "Spotify playback controls are **owner-only** — and it's Spotify's "
            "rules, not ours.\n\n"
            "Our app is stuck in **Development Mode**: that means a max of 5 "
            "authorized users, Premium required, and limited endpoints "
            "([Feb 2026 changes](https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security)). "
            "Escaping dev mode needs **Extended Quota**, which Spotify only grants "
            "to registered businesses with 250k+ monthly users "
            "([quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes)) "
            "— so a hobby bot like this can't qualify.\n\n"
            "*Heads up: `,sp` / `,spa` / `,spab` search still works for everyone.*"
        ),
    )


async def _reference_query(ctx):
    """Usable query from the replied-to message.

    Prefers a Spotify link (message, embed url/author/fields — e.g. replying
    ,play/,q to a ,sp result queues THAT track), then an fm-style
    "listening to **Title** by **Artist**" extraction, else the raw text.
    Returns None when there's nothing usable.
    """
    import re
    try:
        ref = getattr(ctx.message, "reference", None)
        if not ref:
            return None
        if isinstance(getattr(ref, "resolved", None), discord.Message):
            msg = ref.resolved
        elif getattr(ref, "cached_message", None):
            msg = ref.cached_message
        else:
            msg = await ctx.channel.fetch_message(ref.message_id)
        texts = [msg.content or ""]
        urls = []
        for e in (msg.embeds or []):
            texts.append(getattr(e, "description", None) or "")
            texts.append(getattr(e, "title", None) or "")
            for u in (getattr(e, "url", None), getattr(getattr(e, "author", None), "url", None)):
                if u:
                    urls.append(u)
            try:
                for f in (e.fields or []):
                    texts.append(getattr(f, "value", None) or "")
                    texts.append(getattr(f, "name", None) or "")
            except Exception:
                pass
        for u in urls:
            parsed = parse_spotify_url(u)
            if parsed and parsed[0] in ("track", "album", "artist"):
                kind, sid = parsed
                return f"https://open.spotify.com/{kind}/{sid}"
        blob = "\n".join(t for t in texts if t)
        if not blob.strip():
            return None
        m = re.search(r"listening to \*\*(.+?)\*\*\s+by\s+\*\*(.+?)\*\*",
                      blob, re.IGNORECASE | re.DOTALL)
        if m:
            title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m.group(1)).strip()
            artist = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", m.group(2)).strip()
            if title and artist:
                return f"{title} {artist}"
        parsed = parse_spotify_url(blob)
        if parsed:
            kind, sid = parsed
            if kind in ("track", "album", "artist"):
                return f"https://open.spotify.com/{kind}/{sid}"
        return blob.strip() or None
    except Exception:
        return None


async def _resolve_spotify_input(session, query):
    """Turn free text (or a pasted Spotify link) into playable content.

    Returns {"kind": "track"|"album"|"artist", "info": {...}} or {"error": msg}.
    Searches track first, then album, then artist — like fmbot.
    """
    if not query or not query.strip():
        return {"error": "❌ Give me something to look up — a track name or a Spotify link."}
    query = query.strip()

    parsed = parse_spotify_url(query)
    if parsed:
        kind, sid = parsed
        info = await fetch_spotify_by_id(session, kind, sid)
        if info:
            return {"kind": kind, "info": info}
        return {"error": "❌ Could not load that Spotify link."}

    track = await search_spotify_track(session, query)
    if track:
        return {"kind": "track", "info": track}
    album = await search_spotify_album(session, query)
    if album:
        return {"kind": "album", "info": album}
    artist = await search_spotify_artist_full(session, query)
    if artist:
        return {"kind": "artist", "info": artist}
    return {"error": "❌ Could not find that on Spotify."}

def get_spotify_remote_layout(track, user_id, action="Now playing", queue=None, liked=None):
    """Spotify remote panel (fmbot-style): header, track, up-next queue, controls.

    queue: list of {name, artists, spotify_url} (or None to hide Up next).
    liked: True/False colors the heart by state; None keeps the default look.
    """
    view = discord.ui.LayoutView(timeout=None)

    spotify_icon = "https://upload.wikimedia.org/wikipedia/commons/thumb/1/19/Spotify_logo_without_text.svg/240px-Spotify_logo_without_text.svg.png"

    user_id = str(user_id)

    # Not linked: show a Connect button instead of dead controls (like fmbot).
    if track == "no_token":
        import os
        app_url = os.getenv("NEXT_PUBLIC_APP_URL", "https://dj-scratch.is-a-fullstack.dev")
        section = discord.ui.Section(
            discord.ui.TextDisplay("**Spotify Remote**\nLink your Spotify account to control playback straight from Discord."),
            accessory=discord.ui.Thumbnail(spotify_icon)
        )
        row = discord.ui.ActionRow(
            discord.ui.Button(label="Connect Spotify", url=f"{app_url}/api/auth/spotify?user_id={user_id}", style=discord.ButtonStyle.link),
        )
        container = discord.ui.Container(section, row, accent_color=discord.Color.from_rgb(29, 185, 84))
        view.add_item(container)
        return view

    parts = [discord.ui.TextDisplay(f"Spotify remote - {action}")]

    if track:
        artists = ", ".join(track.get('artists') or []) or "Unknown Artist"
        album = track.get('album_name') or "Unknown Album"
        title = track.get('name') or "Unknown Track"
        images = track.get('album_images') or []
        thumbnail_url = images[0]['url'] if images and images[0].get('url') else spotify_icon
        track_url = track.get('spotify_url')
        title_md = f"[{title}]({track_url})" if track_url else title

        parts.append(discord.ui.Separator())
        parts.append(discord.ui.Section(
            discord.ui.TextDisplay(title_md),
            discord.ui.TextDisplay(f"**{artists}** • *{album}*"),
            accessory=discord.ui.Thumbnail(thumbnail_url)
        ))

        clean_queue = [q for q in (queue or []) if q and q.get("name")]
        if clean_queue:
            lines = []
            for i, q in enumerate(clean_queue[:4], 1):
                qname = f"[{q['name']}]({q['spotify_url']})" if q.get("spotify_url") else q["name"]
                qartists = ", ".join(q.get("artists") or []) or "Unknown Artist"
                lines.append(f"{i}. {qname} by {qartists}")
            parts.append(discord.ui.TextDisplay("Up next\n" + "\n".join(lines)))

    if liked is True:
        like_btn = discord.ui.Button(emoji="❤️", style=discord.ButtonStyle.danger, custom_id=f"spotify_like:{user_id}")
    elif liked is False:
        like_btn = discord.ui.Button(emoji="🤍", style=discord.ButtonStyle.secondary, custom_id=f"spotify_like:{user_id}")
    else:
        like_btn = discord.ui.Button(emoji="❤️", style=discord.ButtonStyle.success, custom_id=f"spotify_like:{user_id}")

    parts.append(discord.ui.ActionRow(
        discord.ui.Button(emoji="⏮️", style=discord.ButtonStyle.secondary, custom_id=f"spotify_prev:{user_id}"),
        discord.ui.Button(emoji="⏸️", style=discord.ButtonStyle.secondary, custom_id=f"spotify_pause:{user_id}"),
        discord.ui.Button(emoji="⏭️", style=discord.ButtonStyle.secondary, custom_id=f"spotify_next:{user_id}"),
        like_btn,
        discord.ui.Button(emoji="🔄", style=discord.ButtonStyle.secondary, custom_id=f"spotify_refresh:{user_id}"),
    ))

    container = discord.ui.Container(*parts, accent_color=discord.Color.from_rgb(29, 185, 84))
    view.add_item(container)
    return view

class SpotifyRemote(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        
        self.ctx_menu_play = app_commands.ContextMenu(
            name="Play on Spotify",
            callback=self.play_context_menu,
        )
        self.ctx_menu_queue = app_commands.ContextMenu(
            name="Queue on Spotify",
            callback=self.queue_context_menu,
        )
        self.bot.tree.add_command(self.ctx_menu_play)
        self.bot.tree.add_command(self.ctx_menu_queue)

    # Removed format_embed because we use get_spotify_remote_layout instead

    # --- Shared cores: each returns ("view", view) or ("embed", embed) so
    # prefix and slash commands can't drift apart. ---
    async def _act_result(self, user_id, query, action="play"):
        session = self.bot.session
        uid = str(user_id)
        token = await get_user_spotify_access_token(session, uid)
        if not token:
            return ("embed", _link_required_embed(user_id))

        resolved = await _resolve_spotify_input(session, query)
        if "error" in resolved:
            return ("embed", discord.Embed(color=0xFF0000, description=resolved["error"]))

        kind, info = resolved["kind"], resolved["info"]
        if action == "play":
            if kind == "track":
                res = await spotify_play_track(session, uid, info['uri'])
            else:
                res = await spotify_play_track(session, uid, context_uri=info['uri'])
            if res is True:
                return ("view", get_spotify_remote_layout(info, user_id, "Now playing"))
            return ("embed", discord.Embed(color=0xFF0000, description=_pretty_spotify_error(res)))
        if kind != "track":
            return ("embed", discord.Embed(color=0xFF0000, description=f"❌ Spotify only lets you queue individual tracks — use `,play` to play the full {kind}."))
        res = await spotify_add_to_queue(session, uid, info['uri'])
        if res is True:
            return ("view", get_spotify_remote_layout(info, user_id, "Added to queue"))
        return ("embed", discord.Embed(color=0xFF0000, description=_pretty_spotify_error(res)))

    async def _handle_track_command(self, ctx, query, action="play"):
        kind, payload = await self._act_result(ctx.author.id, query, action)
        if kind == "view":
            await ctx.send(view=payload)
        else:
            await ctx.send(embed=payload)

    async def _remote_result(self, user_id):
        session = self.bot.session
        uid = str(user_id)
        track = await get_currently_playing_track(session, uid)
        queue, liked = [], None
        if track and track != "no_token":
            queue, liked = await asyncio.gather(
                get_spotify_queue(session, uid),
                is_track_liked(session, uid, track.get("id")),
            )
            if queue == "no_token":
                queue = []
        return ("view", get_spotify_remote_layout(track, user_id, "Now playing", queue=queue, liked=liked))

    async def _resume_result(self, user_id):
        session = self.bot.session
        uid = str(user_id)
        res = await spotify_play_track(session, uid)
        if res is True:
            track = await get_currently_playing_track(session, uid)
            return ("view", get_spotify_remote_layout(track, user_id, "Now playing"))
        if res == "no_token":
            return ("embed", _link_required_embed(user_id))
        return ("embed", discord.Embed(color=0xFF0000, description=_pretty_spotify_error(res)))

    async def _queue_current_result(self, user_id):
        session = self.bot.session
        uid = str(user_id)
        current = await get_currently_playing_track(session, uid)
        if current == "no_token":
            return ("embed", _link_required_embed(user_id))
        if not current:
            return ("embed", discord.Embed(color=0xFF0000, description="❌ Nothing is playing — give me a track to queue."))
        res = await spotify_add_to_queue(session, uid, current['uri'])
        if res is True:
            return ("view", get_spotify_remote_layout(current, user_id, "Added to queue"))
        return ("embed", discord.Embed(color=0xFF0000, description=_pretty_spotify_error(res)))

    async def _control_result(self, user_id, op):
        session = self.bot.session
        uid = str(user_id)
        labels = {"pause": "Paused", "skip": "Skipped", "previous": "Previous track"}
        fns = {"pause": spotify_pause_playback, "skip": spotify_skip_to_next, "previous": spotify_skip_to_previous}
        res = await fns[op](session, uid)
        if res is True:
            track = await get_currently_playing_track(session, uid)
            return ("view", get_spotify_remote_layout(track, user_id, labels[op]))
        if res == "no_token":
            return ("embed", _link_required_embed(user_id))
        return ("embed", discord.Embed(color=0xFF0000, description=_pretty_spotify_error(res)))

    async def _like_result(self, user_id, query, like: bool):
        session = self.bot.session
        uid = str(user_id)
        verb = "like" if like else "unlike"
        past = "Liked" if like else "Unliked"
        if not query:
            current = await get_currently_playing_track(session, uid)
            if current == "no_token":
                return ("embed", _link_required_embed(user_id))
            if not current:
                return ("embed", discord.Embed(color=0xFF0000, description=f"❌ Nothing is playing — give me a track to {verb}."))
            track = current
        else:
            resolved = await _resolve_spotify_input(session, query)
            if "error" in resolved:
                return ("embed", discord.Embed(color=0xFF0000, description=resolved["error"]))
            if resolved["kind"] != "track":
                return ("embed", discord.Embed(color=0xFF0000, description=f"❌ Only individual tracks can be {verb}d — pick a track, not a {resolved['kind']}."))
            track = resolved["info"]
        fn = spotify_like_track if like else spotify_unlike_track
        res = await fn(session, uid, track["id"])
        if res is True:
            return ("view", get_spotify_remote_layout(track, user_id, past))
        if res == "no_token":
            return ("embed", _link_required_embed(user_id))
        return ("embed", discord.Embed(color=0xFF0000, description=_pretty_spotify_error(res)))

    async def _send_result(self, interaction, result):
        kind, payload = result
        if kind == "view":
            await interaction.followup.send(view=payload)
        else:
            await interaction.followup.send(embed=payload)

    @commands.command(aliases=['rc'])
    async def remote(self, ctx, *, args: str = None):
        if not _is_owner(ctx.author.id):
            return await ctx.send(embed=_owner_only_embed())
        # `,rc disconnect` unlinks Spotify (fmbot parity).
        if args and args.strip().lower() in ("disconnect", "logout", "unlink", "dc"):
            from src.core.database import clear_user_spotify, get_user_spotify_refresh_token
            try:
                linked = bool(await get_user_spotify_refresh_token(str(ctx.author.id)))
            except Exception:
                linked = True  # fall through to the clear attempt
            if not linked:
                embed = discord.Embed(color=0xFF0000, description="❌ Your Spotify account isn't linked — nothing to disconnect.")
                return await ctx.send(embed=embed)
            ok = await clear_user_spotify(str(ctx.author.id))
            if ok:
                embed = discord.Embed(color=0x1DB954, description="✅ Spotify disconnected. Link it again anytime with `,login`.")
            else:
                embed = discord.Embed(color=0xFF0000, description="❌ Could not disconnect Spotify. Please try again later.")
            return await ctx.send(embed=embed)

        kind, payload = await self._remote_result(ctx.author.id)
        if kind == "view":
            await ctx.send(view=payload)
        else:
            await ctx.send(embed=payload)

    @commands.command(aliases=['p', 'resume'])
    async def play(self, ctx, *, query: str = None):
        if not _is_owner(ctx.author.id):
            return await ctx.send(embed=_owner_only_embed())
        if not query:
            query = await _reference_query(ctx)
            if not query:
                kind, payload = await self._resume_result(ctx.author.id)
                if kind == "view":
                    return await ctx.send(view=payload)
                return await ctx.send(embed=payload)

        await self._handle_track_command(ctx, query, "play")

    @commands.command(aliases=['q', 'rq'])
    async def queue(self, ctx, *, query: str = None):
        if not _is_owner(ctx.author.id):
            return await ctx.send(embed=_owner_only_embed())
        if not query:
            query = await _reference_query(ctx)
            if not query:
                # fmbot parity: default to the track currently playing.
                kind, payload = await self._queue_current_result(ctx.author.id)
                if kind == "view":
                    return await ctx.send(view=payload)
                return await ctx.send(embed=payload)
        await self._handle_track_command(ctx, query, "queue")

    @commands.command(aliases=['ps', 'pa'])
    async def pause(self, ctx):
        if not _is_owner(ctx.author.id):
            return await ctx.send(embed=_owner_only_embed())
        kind, payload = await self._control_result(ctx.author.id, "pause")
        if kind == "view":
            await ctx.send(view=payload)
        else:
            await ctx.send(embed=payload)

    @commands.command(aliases=['sk', 'next'])
    async def skip(self, ctx):
        if not _is_owner(ctx.author.id):
            return await ctx.send(embed=_owner_only_embed())
        kind, payload = await self._control_result(ctx.author.id, "skip")
        if kind == "view":
            await ctx.send(view=payload)
        else:
            await ctx.send(embed=payload)

    @commands.command(name="previous", aliases=['prev'])
    async def previous(self, ctx):
        if not _is_owner(ctx.author.id):
            return await ctx.send(embed=_owner_only_embed())
        kind, payload = await self._control_result(ctx.author.id, "previous")
        if kind == "view":
            await ctx.send(view=payload)
        else:
            await ctx.send(embed=payload)

    @commands.command(aliases=['rl', 'spotifylike'])
    async def rclike(self, ctx, *, query: str = None):
        if not _is_owner(ctx.author.id):
            return await ctx.send(embed=_owner_only_embed())
        kind, payload = await self._like_result(ctx.author.id, query, like=True)
        if kind == "view":
            await ctx.send(view=payload)
        else:
            await ctx.send(embed=payload)

    @commands.command(aliases=['ru', 'rcul', 'spotifyunlike'])
    async def rcunlike(self, ctx, *, query: str = None):
        if not _is_owner(ctx.author.id):
            return await ctx.send(embed=_owner_only_embed())
        kind, payload = await self._like_result(ctx.author.id, query, like=False)
        if kind == "view":
            await ctx.send(view=payload)
        else:
            await ctx.send(embed=payload)

    async def _current_ids(self, user_id):
        """(artist, song, album, current) for what's playing now, via Spotify or stats.fm.

        No Spotify link required — like fmbot, this works off stats.fm alone.
        """
        session = self.bot.session
        uid = str(user_id)
        try:
            current = await get_currently_playing_track(session, uid)
            if current and current != "no_token":
                artists = current.get("artists") or []
                return (artists[0] if artists else None, current.get("name"), current.get("album_name"), current)
        except Exception:
            pass
        try:
            from src.core.events import get_statsfm_username
            from src.utils.api import fetch_now_playing
            username = await get_statsfm_username(user_id)
            if username:
                data = await fetch_now_playing(username, 1)
                tracks = (data or {}).get("recenttracks", {}).get("track") or []
                if tracks:
                    t = tracks[0]
                    artist = (t.get("artist") or {}).get("#text")
                    album = (t.get("album") or {}).get("#text")
                    return (artist, t.get("name"), album, None)
        except Exception:
            pass
        return (None, None, None, None)

    def _link_embed(self, kind, info):
        url = (info or {}).get("spotify_url")
        if not url:
            return discord.Embed(color=0xFF0000, description=f"❌ Could not find that {kind} on Spotify.")
        name = info.get("name") or "Unknown"
        artists = ", ".join(info.get("artists") or []) or "Unknown Artist"
        release_date = info.get("release_date") or (info.get("album") or {}).get("release_date")
        if release_date:
            try:
                parts = release_date.split("-")
                if len(parts) == 3:
                    y, m, d = parts
                    release_date = f"{m}-{d}-{y}"
                elif len(parts) == 2:
                    y, m = parts
                    release_date = f"{m}-01-{y}"
            except Exception:
                pass
        if kind == "track":
            desc = f"🎵 **{name}** by **{artists}**"
            if release_date: desc += f"\n📅 Released: **{release_date}**"
            desc += f"\n[Open in Spotify]({url})"
        elif kind == "album":
            desc = f"💽 **{name}** by **{artists}**"
            if release_date: desc += f"\n📅 Released: **{release_date}**"
            desc += f"\n[Open in Spotify]({url})"
        else:
            desc = f"🎤 **{name}**\n[Open in Spotify]({url})"
        embed = discord.Embed(color=0x1DB954, description=desc)
        images = info.get("album_images") or []
        if images and images[0].get("url"):
            embed.set_thumbnail(url=images[0]["url"])
        return embed

    async def _link_result(self, user_id, query, want):
        """Shared sp/spab/spa core. want in track/album/artist. Returns embed."""
        session = self.bot.session
        if not query:
            artist, song, album, current = await self._current_ids(user_id)
            if want == "track":
                if current and current.get("spotify_url"):
                    return self._link_embed("track", current)
                if not song:
                    return discord.Embed(color=0xFF0000, description="❌ Nothing is playing — give me a track to look up. (Link stats.fm with `,login` for automatic detection.)")
                # Resolve via search, but only accept a result that is actually
                # the same song by the same artist — blind top hits embed
                # never-played tracks as if they were yours. Tries stripped
                # + field queries as fallbacks (Spotify treats "-" as NOT,
                # so "X - Extended Mix" can exclude the mix itself).
                info = None
                seen_ids: set = set()
                for q in _link_query_variants(song, artist):
                    try:
                        results = await search_spotify_tracks(session, q, limit=10)
                    except Exception:
                        continue
                    fresh = [r for r in (results or []) if (r.get("id") or r.get("uri")) not in seen_ids]
                    for r in fresh:
                        seen_ids.add(r.get("id") or r.get("uri"))
                    cand = _best_track_match(fresh or results, song, artist)
                    if cand:
                        info = cand
                        break
                if not info:
                    return discord.Embed(color=0xFF0000, description=f"❌ Couldn't find **{song}** by **{artist or 'Unknown Artist'}** on Spotify — closest results didn't match.")
                return self._link_embed("track", info)
            if want == "album":
                if not album:
                    return discord.Embed(color=0xFF0000, description="❌ Nothing is playing — give me an album to look up.")
                info = await search_spotify_album(session, f"{album} {artist or ''}".strip())
                if not info:
                    return discord.Embed(color=0xFF0000, description="❌ Could not find that album on Spotify.")
                return self._link_embed("album", info)
            if not artist:
                return discord.Embed(color=0xFF0000, description="❌ Nothing is playing — give me an artist to look up.")
            info = await search_spotify_artist_full(session, artist)
            if not info:
                return discord.Embed(color=0xFF0000, description="❌ Could not find that artist on Spotify.")
            return self._link_embed("artist", info)

        resolved = await _resolve_spotify_input(session, query)
        if "error" in resolved:
            return discord.Embed(color=0xFF0000, description=resolved["error"])
        kind, info = resolved["kind"], resolved["info"]
        if kind == want:
            return self._link_embed(want, info)
        if want == "track":
            hint = "`,spab`" if kind == "album" else "`,spa`"
            return discord.Embed(color=0xFF0000, description=f"That's an {kind} — use {hint} for {kind} links.")
        if want == "album":
            # A track resolves to its album; an artist needs a specific album name.
            if kind == "track" and info.get("album_name"):
                artists = info.get("artists") or []
                album_info = await search_spotify_album(session, f"{info['album_name']} {artists[0] if artists else ''}".strip())
                if album_info:
                    return self._link_embed("album", album_info)
                return discord.Embed(color=0xFF0000, description="❌ Could not find that album on Spotify.")
            return discord.Embed(color=0xFF0000, description="That's an artist — which album? Try `,spab <album>.")
        # want == "artist": a track/album resolves to its first artist.
        artists = info.get("artists") or []
        if not artists:
            return discord.Embed(color=0xFF0000, description="❌ Could not find that artist on Spotify.")
        artist_info = await search_spotify_artist_full(session, artists[0])
        if not artist_info:
            return discord.Embed(color=0xFF0000, description="❌ Could not find that artist on Spotify.")
        return self._link_embed("artist", artist_info)

    async def _maybe_add_sp_reactions(self, msg, embed):
        """Mirror the fm commands: 🔥/jamming reactions on successful lookups."""
        try:
            if msg is None or embed is None:
                return
            if (embed.description or "").startswith("❌"):
                return  # error embed — no reactions
            add_rx = getattr(self.bot, "add_custom_reactions", None)
            if add_rx:
                await add_rx(msg)
        except Exception:
            pass

    @commands.command(name="spotify", aliases=['sp'])
    async def spotify_link(self, ctx, *, query: str = None):
        """Spotify link for your current track, or search. No link required."""
        embed = await self._link_result(ctx.author.id, query, "track")
        msg = await ctx.send(embed=embed)
        await self._maybe_add_sp_reactions(msg, embed)

    @commands.command(name="spotifyalbum", aliases=['spab'])
    async def spotify_album_link(self, ctx, *, query: str = None):
        """Spotify link for your current album, or search. No link required."""
        embed = await self._link_result(ctx.author.id, query, "album")
        msg = await ctx.send(embed=embed)
        await self._maybe_add_sp_reactions(msg, embed)

    @commands.command(name="spotifyartist", aliases=['spa'])
    async def spotify_artist_link(self, ctx, *, query: str = None):
        """Spotify link for your current artist, or search. No link required."""
        embed = await self._link_result(ctx.author.id, query, "artist")
        msg = await ctx.send(embed=embed)
        await self._maybe_add_sp_reactions(msg, embed)

    # --- SLASH COMMANDS (same cores as prefix above) ---
    @app_commands.command(name="remote", description="Open the Spotify remote panel with live controls (Owner only)")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def remote_slash(self, interaction: discord.Interaction):
        if not _is_owner(interaction.user.id):
            return await _deny_interaction(interaction)
        if not await _safe_defer(interaction): return
        await self._send_result(interaction, await self._remote_result(interaction.user.id))

    @app_commands.command(name="play", description="Play a track, album or artist on Spotify (empty = resume) (Owner only)")
    @app_commands.describe(query="Track, album, artist, or Spotify link")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def play_slash(self, interaction: discord.Interaction, query: str = None):
        if not _is_owner(interaction.user.id):
            return await _deny_interaction(interaction)
        if not await _safe_defer(interaction): return
        if not query:
            await self._send_result(interaction, await self._resume_result(interaction.user.id))
        else:
            await self._send_result(interaction, await self._act_result(interaction.user.id, query, "play"))

    @app_commands.command(name="queue", description="Queue a track on Spotify (empty = current track) (Owner only)")
    @app_commands.describe(query="Track or Spotify track link")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def queue_slash(self, interaction: discord.Interaction, query: str = None):
        if not _is_owner(interaction.user.id):
            return await _deny_interaction(interaction)
        if not await _safe_defer(interaction): return
        if not query:
            await self._send_result(interaction, await self._queue_current_result(interaction.user.id))
        else:
            await self._send_result(interaction, await self._act_result(interaction.user.id, query, "queue"))

    @app_commands.command(name="pause", description="Pause Spotify playback (Owner only)")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def pause_slash(self, interaction: discord.Interaction):
        if not _is_owner(interaction.user.id):
            return await _deny_interaction(interaction)
        if not await _safe_defer(interaction): return
        await self._send_result(interaction, await self._control_result(interaction.user.id, "pause"))

    @app_commands.command(name="skip", description="Skip to the next Spotify track (Owner only)")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def skip_slash(self, interaction: discord.Interaction):
        if not _is_owner(interaction.user.id):
            return await _deny_interaction(interaction)
        if not await _safe_defer(interaction): return
        await self._send_result(interaction, await self._control_result(interaction.user.id, "skip"))

    @app_commands.command(name="previous", description="Go back to the previous Spotify track (Owner only)")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def previous_slash(self, interaction: discord.Interaction):
        if not _is_owner(interaction.user.id):
            return await _deny_interaction(interaction)
        if not await _safe_defer(interaction): return
        await self._send_result(interaction, await self._control_result(interaction.user.id, "previous"))

    @app_commands.command(name="rclike", description="Like a track on Spotify (empty = current track) (Owner only)")
    @app_commands.describe(query="Track or Spotify track link")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def rclike_slash(self, interaction: discord.Interaction, query: str = None):
        if not _is_owner(interaction.user.id):
            return await _deny_interaction(interaction)
        if not await _safe_defer(interaction): return
        await self._send_result(interaction, await self._like_result(interaction.user.id, query, like=True))

    @app_commands.command(name="rcunlike", description="Unlike a track on Spotify (empty = current track) (Owner only)")
    @app_commands.describe(query="Track or Spotify track link")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def rcunlike_slash(self, interaction: discord.Interaction, query: str = None):
        if not _is_owner(interaction.user.id):
            return await _deny_interaction(interaction)
        if not await _safe_defer(interaction): return
        await self._send_result(interaction, await self._like_result(interaction.user.id, query, like=False))

    @app_commands.command(name="spotify", description="Spotify link for your current track, or search")
    @app_commands.describe(query="Track or Spotify link (empty = current track)")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def spotify_slash(self, interaction: discord.Interaction, query: str = None):
        if not await _safe_defer(interaction): return
        embed = await self._link_result(interaction.user.id, query, "track")
        msg = await interaction.followup.send(embed=embed, wait=True)
        await self._maybe_add_sp_reactions(msg, embed)

    @app_commands.command(name="spotifyalbum", description="Spotify link for your current album, or search")
    @app_commands.describe(query="Album or Spotify link (empty = current album)")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def spotifyalbum_slash(self, interaction: discord.Interaction, query: str = None):
        if not await _safe_defer(interaction): return
        embed = await self._link_result(interaction.user.id, query, "album")
        msg = await interaction.followup.send(embed=embed, wait=True)
        await self._maybe_add_sp_reactions(msg, embed)

    @app_commands.command(name="spotifyartist", description="Spotify link for your current artist, or search")
    @app_commands.describe(query="Artist or Spotify link (empty = current artist)")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def spotifyartist_slash(self, interaction: discord.Interaction, query: str = None):
        if not await _safe_defer(interaction): return
        embed = await self._link_result(interaction.user.id, query, "artist")
        msg = await interaction.followup.send(embed=embed, wait=True)
        await self._maybe_add_sp_reactions(msg, embed)

    async def play_context_menu(self, interaction: discord.Interaction, message: discord.Message):
        if not _is_owner(interaction.user.id):
            return await _deny_interaction(interaction)
        if not await _safe_defer(interaction, ephemeral=True): return
        query = message.content
        session = self.bot.session
        track = await search_spotify_track(session, query)
        if not track: 
            embed = discord.Embed(color=0xFF0000, description="❌ Could not find track.")
            return await interaction.followup.send(embed=embed)
            
        res = await spotify_play_track(session, str(interaction.user.id), track['uri'])
        if res is True:
            view = get_spotify_remote_layout(track, interaction.user.id, "Now playing")
            await interaction.followup.send(view=view)
        elif res == "no_token":
            embed = discord.Embed(color=0xFF0000, description="❌ You need to link your Spotify account first.")
            await interaction.followup.send(embed=embed)
        else:
            embed = discord.Embed(color=0xFF0000, description=_pretty_spotify_error(res))
            await interaction.followup.send(embed=embed)

    async def queue_context_menu(self, interaction: discord.Interaction, message: discord.Message):
        if not _is_owner(interaction.user.id):
            return await _deny_interaction(interaction)
        if not await _safe_defer(interaction, ephemeral=True): return
        query = message.content
        session = self.bot.session
        track = await search_spotify_track(session, query)
        if not track: 
            embed = discord.Embed(color=0xFF0000, description="❌ Could not find track.")
            return await interaction.followup.send(embed=embed)
            
        res = await spotify_add_to_queue(session, str(interaction.user.id), track['uri'])
        if res is True:
            view = get_spotify_remote_layout(track, interaction.user.id, "Added to queue")
            await interaction.followup.send(view=view)
        elif res == "no_token":
            embed = discord.Embed(color=0xFF0000, description="❌ You need to link your Spotify account first.")
            await interaction.followup.send(embed=embed)
        else:
            embed = discord.Embed(color=0xFF0000, description=_pretty_spotify_error(res))
            await interaction.followup.send(embed=embed)

async def setup(bot):
    await bot.add_cog(SpotifyRemote(bot))
