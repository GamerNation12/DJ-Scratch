import asyncio
import datetime
import hashlib
import hmac
import json
import logging
import os
import random
import re
import time
import urllib.parse
import aiohttp
import discord
from discord.ext import commands

intents = discord.Intents.all()
bot = commands.Bot(command_prefix=",", intents=intents)

logger = logging.getLogger("discord")

# ============================================================================
# STATS.FM CONFIG
# ============================================================================

STATSFM_API_BASE = os.getenv("STATSFM_API_BASE", "https://api-v2.stats.fm/api/v1")
STATSFM_AUTH_ACCESS_TOKEN = os.getenv("STATSFM_AUTH_ACCESS_TOKEN", "")

# ============================================================================
# STATS.FM API FUNCTIONS
# ============================================================================

async def statsfm_get(path, params=None, timeout_s=10):
    url = f"{STATSFM_API_BASE}/{path.lstrip('/')}"
    headers = {
        "Authorization": f"Bearer {STATSFM_AUTH_ACCESS_TOKEN}",
        "User-Agent": "DJ Scratch Bot/1.0"
    }
    async with aiohttp.ClientSession() as session:
        async with session.get(url, params=params, headers=headers, timeout=aiohttp.ClientTimeout(total=timeout_s)) as r:
            if r.status == 200:
                return await r.json()
            return None

async def statsfm_user_recent(username: str, limit: int = 10):
    return await statsfm_get(f"users/{username}/streams/recent", {"limit": limit})

async def statsfm_user_currently_streaming(username: str):
    return await statsfm_get(f"users/{username}/streams/current")

async def statsfm_user_top_tracks(username: str, limit: int = 10):
    data = await statsfm_get(f"users/{username}/top/tracks", {"limit": limit})
    if not data:
        return None
    items = data.get("items") if isinstance(data, dict) else None
    if items is None:
        items = data if isinstance(data, list) else []
    return items

async def statsfm_user_top_artists(username: str, limit: int = 10):
    data = await statsfm_get(f"users/{username}/top/artists", {"limit": limit})
    if not data:
        return None
    items = data.get("items") if isinstance(data, dict) else None
    if items is None:
        items = data if isinstance(data, list) else []
    return items

async def statsfm_user_top_tracks_from_artist(username: str, artist_id: int, limit: int = 100):
    data = await statsfm_get(f"users/{username}/top/artists/{artist_id}/tracks", {"limit": limit})
    if not data:
        return None
    items = data.get("items") if isinstance(data, dict) else None
    if items is None:
        items = data if isinstance(data, list) else []
    return items

async def statsfm_search_artists(query: str, limit: int = 10):
    data = await statsfm_get("search", {"query": query, "type": "artist", "limit": limit})
    if not data:
        return None
    items = data.get("items") if isinstance(data, dict) else None
    if items is None:
        items = data if isinstance(data, list) else []
    artists = []
    for item in items:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type", "")
        if item_type and item_type != "artist":
            continue
        artist_data = item.get("item") or item
        artist_id = artist_data.get("id")
        artist_name = artist_data.get("name", "")
        if artist_id and artist_name:
            artists.append({"id": artist_id, "name": artist_name})
    return artists

async def statsfm_user_profile(username: str):
    return await statsfm_get(f"users/{username}")

# ============================================================================
# DATABASE STUBS
# ============================================================================

async def get_statsfm_username(user_id: int):
    try:
        from src.core.database import get_statsfm_username as db_get
        return await db_get(user_id)
    except Exception:
        return None

async def set_statsfm_username(user_id: int, username: str):
    try:
        from src.core.database import set_statsfm_username as db_set
        await db_set(user_id, username)
    except Exception:
        pass

async def get_color(user_id: int):
    try:
        from src.core.database import get_color as db_color
        return await db_color(user_id)
    except Exception:
        return discord.Color.blue()

async def get_user_bundle(user_id: int):
    try:
        from src.core.database import get_user_data_source as db_get
        return await db_get(user_id) or {}
    except Exception:
        return {}

async def get_local_track_playcount(user_id: int, artist: str, track: str, reg_dt=None):
    try:
        from src.core.database import get_local_track_playcount as db_get
        return await db_get(user_id, artist, track)
    except Exception:
        return 0

async def _registered_dt(username: str):
    try:
        from src.core.database import get_registered_dt
        return await get_registered_dt(username)
    except Exception:
        return None

async def get_all_valid_users(guild_id: int):
    try:
        from src.core.database import get_all_linked_users
        return await get_all_linked_users(guild_id)
    except Exception:
        return {}

async def np_session_alive(user_id: int, artist: str, song: str) -> bool:
    return True

async def spotify_refutes_now_playing(session, user_id: int, artist: str, song: str) -> bool:
    return False

async def fetch_spotify_user_access_token(session, user_id: int):
    return None

async def fetch_spotify_track_info(session, artist: str, song: str, user_token=None):
    return None

async def fetch_deezer_track_image(session, track_name: str, artist_name: str):
    return None

async def get_album_image_url(artist: str, album: str):
    return None

async def apply_features(session, artist: str, song: str, artists=None, track_name=None):
    return artist, song

async def fetch_artist_info(username: str, artist_name: str):
    return None

async def fetch_artist_playcount(username: str, artist: str) -> int:
    return 0

async def fetch_track_info(u, a, t):
    return None

async def fetch_album_info(u, artist: str, album: str):
    return None

async def fetch_album_playcount(session, u, artist, album):
    return 0

async def fetch_track_playcount(session, u, artist: str, track: str):
    return 0

async def fetch_artist_top_tracks_global(artist: str, limit: int = 50):
    return []

async def fetch_user_top_tracks(u: str, l: int = 1):
    return await statsfm_user_recent(u, limit=l)

async def fetch_now_playing(u: str, l: int = 1, user_id=None):
    return await statsfm_user_currently_streaming(u)

async def fetch_recent_tracks(u: str, l: int = 200, page: int = 1, from_uts=None):
    return await statsfm_user_recent(username=u, limit=l)

async def fetch_top_artists(u: str, p: str = 'overall', l: int = 10):
    return await statsfm_user_top_tracks(u, limit=l)

async def fetch_top_albums(u: str, p: str = 'overall', l: int = 10):
    return []

async def fetch_top_tracks(u: str, p: str = 'overall', l: int = 10):
    return await statsfm_user_top_tracks(u, limit=l)

async def _registered_dt(username: str):
    try:
        from src.core.database import get_registered_dt
        return await get_registered_dt(username)
    except Exception:
        return None

async def run_inactive_purge():
    try:
        from src.core.database import run_inactive_purge as db_run
        await db_run()
    except Exception:
        pass

# ============================================================================
# PROCESS_FM
# ============================================================================

async def process_fm(ctx_int, user, mode="full", track_data=None):
    bot_instance = getattr(ctx_int, 'client', getattr(ctx_int, 'bot', bot))
    session = getattr(bot_instance, 'session', None)

    username = await get_statsfm_username(user.id)
    if not username:
        return {"embed": Theme.get_error_embed(description=f"**{user.name}** hasn't linked a stats.fm account! Link with `/login`")}, False

    try:
        asyncio.create_task(_maybe_milestone_ping(bot_instance, user.id, username))
    except Exception:
        pass

    track_count = 1
    if isinstance(mode, str) and mode.isdigit():
        track_count = int(mode)
    elif isinstance(mode, int):
        track_count = mode
    track_count = max(1, min(track_count, 5))

    if track_count > 1:
        data = await statsfm_user_recent(username, limit=track_count)
    else:
        data = await sfm_fetch_now_playing(username, 1)

    if isinstance(data, dict) and 'error' in data:
        err_msg = data.get('message', 'Unknown error')
        return {"embed": Theme.get_error_embed(description=f"stats.fm API Error: {err_msg}\\n\\n*Note: This is an issue with stats.fm's servers, not DJ Scratch. Please try again later.*")}, False

    if not data or 'recenttracks' not in data or not data['recenttracks']['track']:
        return {"embed": Theme.get_error_embed(description="Could not find recent tracks.")}, False

    items = data['recenttracks']['track']
    if not isinstance(items, list):
        items = [items]

    if track_count > 1:
        user_color = await get_color(user.id)
        try:
            from src.core.database import badge_suffix
            dname = f"{format_name(user)}{await badge_suffix(user.id)}"
        except Exception:
            dname = format_name(user)

        embed = Theme.get_embed(color=user_color)
        embed.set_author(name=f"{dname}'s recent tracks ({len(items)})", icon_url=user.display_avatar.url)

        desc_lines = []
        for i, t in enumerate(items[:track_count], 1):
            if not isinstance(t, dict):
                continue
            track_obj = t.get("track", t)
            track_name = track_obj.get("name", "") or track_obj.get("track", "") or ""
            artist_raw = track_obj.get("artists") or track_obj.get("artist") or []
            if isinstance(artist_raw, dict):
                artist_raw = [artist_raw]
            if not isinstance(artist_raw, list):
                artist_raw = [str(artist_raw)]
            artist_name = ""
            for a in artist_raw:
                if isinstance(a, dict):
                    a_name = a.get("name", "")
                else:
                    a_name = str(a)
                if a_name:
                    artist_name = a_name
                    break
            if not artist_name:
                artist_name = "Unknown Artist"
            pc = 0
            if isinstance(t.get("streams"), int):
                pc = t["streams"]
            elif isinstance(track_obj.get("playcount"), int):
                pc = track_obj["playcount"]
            desc_lines.append(f"`{i}.` **[{track_name}]({track_obj.get('url', '#')})** by **{artist_name}** — {pc} plays")

        if desc_lines:
            embed.description = chr(10).join(desc_lines)
        else:
            embed.description = "No tracks found."
        embed.set_footer(text="stats.fm • Recent tracks")
        return {"embed": embed}, False

    track_obj = t.get("track", t)
    track_name = track_obj.get("name", "") or track_obj.get("track", "") or ""
    artist_raw = track_obj.get("artists") or track_obj.get("artist") or []
    if isinstance(artist_raw, dict):
        artist_raw = [artist_raw]
    if not isinstance(artist_raw, list):
        artist_raw = [str(artist_raw)]
    artist_name = ""
    for a in artist_raw:
        if isinstance(a, dict):
            a_name = a.get("name", "")
        else:
            a_name = str(a)
        if a_name:
            artist_name = a_name
            break
    artist = artist_name
    album_raw = t.get('album') or {}
    album = album_raw.get('#text') or album_raw.get('name') or ''
    img = ''

    from src.core.database import get_user_bundle
    try:
        _bundle = await get_user_bundle(user.id)
        show_features = _bundle.get('show_features', False)
        show_playcount = _bundle.get('show_track_playcount', True)
        if show_playcount is None:
            show_playcount = True
        _d_source = _bundle.get('data_source') or 'combined'
    except Exception:
        show_features, show_playcount, _d_source = False, True, 'combined'

    spotify_url = None
    track_plays = -1

    async def _get_spotify_data():
        from src.core.spotify import get_spotify_track_info, get_user_spotify_access_token
        u_token = await get_user_spotify_access_token(session, str(user.id))
        s_inf = await get_spotify_track_info(session, artist, song, user_token=u_token)
        if not s_inf and u_token:
            s_inf = await get_spotify_track_info(session, artist, song)
        return s_inf

    async def _get_track_data(show_pc, m):
        if (show_pc or m == "stats") and username:
            return await fetch_track_info(username, raw_artist, raw_song)
        return None

    spotify_task = asyncio.create_task(_get_spotify_data())
    track_info_task = asyncio.create_task(_get_track_data(show_playcount, mode))

    s_info = await spotify_task
    t_info = await track_info_task

    if s_info:
        spotify_url = s_info.get("spotify_url")
        s_img = s_info.get("image_url")
        if s_img and (not img or "2a96cbd8b46e442fc41c2b86b821562f" in img):
            img = s_img

    if not img or "2a96cbd8b46e442fc41c2b86b821562f" in img:
        try:
            from src.utils.api import fetch_deezer_track_image
            deezer_img = await fetch_deezer_track_image(session, song, artist)
            if deezer_img:
                img = deezer_img
        except Exception:
            pass

    if show_features:
        try:
            artist, song = await apply_features(session, artist, song, s_artists, s_track_name)
        except Exception:
            pass

    if not img or "2a96cbd8b46e442fc41c2b86b821562f" in img:
        try:
            itunes_img = await get_album_image_url(raw_artist, album)
            if itunes_img:
                img = itunes_img
        except Exception:
            pass

    if isinstance(img, str):
        img = img.strip()
        if img.startswith("http://"):
            img = "https://" + img[len("http://"):]

    if t_info and 'track' in t_info and 'userplaycount' in t_info['track']:
        try:
            track_plays = int(t_info['track']['userplaycount'])
        except (TypeError, ValueError):
            pass

    if (show_playcount or mode == "stats") and _d_source != 'statsfm_only':
        try:
            from src.core.database import get_local_track_playcount
            _reg_dt = await _registered_dt(username) if username else None
            _local = await get_local_track_playcount(user.id, raw_artist, raw_song, _reg_dt) or 0
            _lastfm = None
            try:
                if 't_info' in locals() and t_info and 'track' in t_info and 'userplaycount' in t_info['track']:
                    _lastfm = int(t_info['track']['userplaycount'])
            except (TypeError, ValueError):
                _lastfm = None
            if _lastfm is None:
                _lastfm = track_plays if track_plays is not None and track_plays >= 0 else 0
            if _d_source == 'imported_only':
                track_plays = int(_local)
            elif _reg_dt is not None:
                track_plays = int(_lastfm + _local)
            else:
                track_plays = int(max(_lastfm, _local))
        except Exception:
            pass

    track_url = t.get('url', f"https://www.last.fm/music/{urllib.parse.quote(raw_artist)}/_/{urllib.parse.quote(raw_song)}")
    is_p = t.get('@attr', {}).get('nowplaying') == 'true'

    live = is_p
    if live and not np_session_alive(user.id, raw_artist, raw_song):
        live = False
    if live and is_p:
        try:
            if await spotify_refutes_now_playing(session, user.id, raw_artist, raw_song):
                live = False
        except Exception:
            pass
    if is_cached and live and username:
        try:
            fresh = await fetch_now_playing(username, 1)
            f_tracks = (fresh.get('recenttracks', {}) or {}).get('track') or []
            ft = f_tracks[0] if f_tracks else {}
            f_is_p = ft.get('@attr', {}).get('nowplaying') == 'true'
            f_artist_raw = ft.get('artist', '')
            f_artist = f_artist_raw.get('#text', '') if isinstance(f_artist_raw, dict) else str(f_artist_raw)
            if (not f_is_p or (ft.get('name') or '').lower() != raw_song.lower()
                    or f_artist.lower() != raw_artist.lower()):
                live = False
        except Exception:
            pass
    status = "Now Playing" if live else "Last Played"

    user_color = await get_color(user.id)
    color = user_color if live else discord.Color.dark_gray()
    try:
        from src.core.database import badge_suffix
        dname = f"{format_name(user)}{await badge_suffix(user.id)}"
    except Exception:
        dname = format_name(user)

    if is_p:
        cd = await get_avatar_cooldown()
    else:
        cd = 0

    if mode == "compact":
        if live:
            content = f"<a:movingnotes:1476084305229910159> **{dname}** is listening to **[{song}](<{track_url}>)** by **{artist}**"
        else:
            content = f"🎧 **{dname}** was listening to **[{song}](<{track_url}>)** by **{artist}**"
            if not is_cached and is_p and not live:
                content += "\n*(⚠️ stats.fm nowplaying frozen? Run `,outofsync`)*"

        desc_lines = [f"**[{song}]({track_url})**", f"by **{artist}**", f"*{album}*"]
        if show_playcount and track_plays != -1:
            if track_plays == 0 and live:
                desc_lines.append("\n🎧 **First time listening!**")
            else:
                desc_lines.append(f"\n🔢 **{track_plays}** plays")

        desc = chr(10).join(desc_lines)
        embed = Theme.get_embed(description=desc, color=color)
        embed.set_author(name=f"{dname}'s {status}", icon_url=user.display_avatar.url)
        if img: embed.set_thumbnail(url=img)

        footer_text = "stats.fm nowplaying frozen? Run ,outofsync"
        if cd > 0:
            m, s = divmod(int(cd), 60)
            footer_text += f" • Avatar CD: {m}m {s}s"

        embed.set_footer(text=footer_text)

        view = FMActionsView(bot_instance, raw_artist, img, is_p=is_p, cd=cd, user=user, spotify_url=spotify_url, song=raw_song, current_mode="compact", track_data={'raw_data': data, 'processed': {'artist': artist, 'song': song, 'img': img, 'spotify_url': spotify_url, 'track_plays': track_plays, 't_info': t_info if 't_info' in locals() else None}})
        return {"content": content, "view": view}, is_p

    desc_lines = [f"**[{song}]({track_url})**", f"**{artist}** • *{album}*"]

    if track_plays == 0 and live:
        desc_lines.append("\n🎧 **First time listening!**")
    elif track_plays > 0:
        desc_lines.append(f"\n🔢 **{track_plays}** plays")

    embed = Theme.get_embed(description=chr(10).join(desc_lines), color=color)
    embed.set_author(name=f"Now playing for {dname}" if live else f"Last played by {dname}")
    if img: embed.set_thumbnail(url=img)

    footer_text = "stats.fm nowplaying frozen? Run ,outofsync"
    if cd > 0:
        m, s = divmod(int(cd), 60)
        footer_text += f" • Avatar CD: {m}m {s}s"

    embed.set_footer(text=footer_text)

    view = FMActionsView(bot_instance, raw_artist, img, is_p=is_p, cd=cd, user=user, spotify_url=spotify_url, song=raw_song, current_mode=mode, track_data={'raw_data': data, 'processed': {'artist': artist, 'song': song, 'img': img, 'spotify_url': spotify_url, 'track_plays': track_plays, 't_info': t_info if 't_info' in locals() else None}})
    return {"embed": embed, "view": view}, is_p