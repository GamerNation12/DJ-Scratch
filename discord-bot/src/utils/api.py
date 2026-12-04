import aiohttp
import asyncio
import re
import time
import unicodedata
import urllib.parse
import logging
from datetime import datetime
from typing import Dict, List, Optional, Any
from ..core.config import OWNER_ID

from src.core.database import format_name

# --- Shared speed helpers ---
# Limit concurrent Last.fm calls so we don't get rate-limited (429s = slow).
_LASTFM_SEM = asyncio.Semaphore(8)
# Tiny in-memory TTL cache for idempotent GETs (track/artist info, etc.)
_API_CACHE: dict = {}  # url -> (data, expires_monotonic)


def _cache_get(url):
    entry = _API_CACHE.get(url)
    if entry and entry[1] > time.monotonic():
        return entry[0]
    if entry:
        _API_CACHE.pop(url, None)
    return None


def _cache_set(url, data, ttl=300):
    _API_CACHE[url] = (data, time.monotonic() + ttl)
    if len(_API_CACHE) > 300:
        # evict oldest-ish entries
        for k in list(_API_CACHE.keys())[:60]:
            _API_CACHE.pop(k, None)


def _fast_url(url: str) -> str:
    # https avoids an http->https redirect on Last.fm and is required by some hosts.
    if url.startswith("http://ws.audioscrobbler.com"):
        return "https://" + url[len("http://"):]
    return url


async def api_get(url, max_retries=2, timeout_s=5, cache_ttl=0):
    import aiohttp
    import asyncio
    from ..core.events import bot

    url = _fast_url(url)
    if cache_ttl > 0:
        cached = _cache_get(url)
        if cached is not None:
            return cached

    for attempt in range(max_retries):
        try:
            async with _LASTFM_SEM:
                async with bot.session.get(url, timeout=aiohttp.ClientTimeout(total=timeout_s)) as r:
                    try:
                        data = await r.json()
                    except Exception:
                        data = None
                        logging.error(f"Failed to parse JSON from Last.fm API. Status: {r.status}")

                    if r.status != 200 or (isinstance(data, dict) and 'error' in data):
                        logging.error(f"stats.fm API Error (Attempt {attempt+1}/{max_retries}): {data} for url: {url.replace('api_key=', 'api_key=HIDDEN')}")
                        if attempt < max_retries - 1:
                            await asyncio.sleep(0.3 * (attempt + 1))
                            continue

                    if cache_ttl > 0 and data is not None:
                        _cache_set(url, data, cache_ttl)
                    return data
        except Exception as e:
            logging.error(f"API get failed (Attempt {attempt+1}/{max_retries}): {e}")
            if attempt < max_retries - 1:
                await asyncio.sleep(0.3 * (attempt + 1))
                continue
            return None
    return None
async def fetch_now_playing(u, l=1, user_id=None):
    """Get now playing tracks from stats.fm."""
    d = await sfm_fetch_now_playing(u, l)
    return d

async def fetch_recent_tracks(u, l=200, page=1, from_uts=None):
    """Get recent tracks from stats.fm."""
    d = await statsfm_user_recent(u, limit=l)
    return d

async def fetch_top_artists(u, p='overall', l=10, user_id=None):
    """Get top artists from stats.fm."""
    d = await sfm_fetch_top_artists(u, p, l)
    return d

async def fetch_top_albums(u, p='overall', l=10):
    """Get top albums from stats.fm."""
    d = await sfm_fetch_top_albums(u, p, l)
    return d

async def fetch_top_tracks(u, p='overall', l=10, user_id=None):
    """Get top tracks from stats.fm."""
    d = await sfm_fetch_top_tracks(u, p, l)
    return d

async def fetch_user_profile(u, user_id=None):
    """Get user profile from stats.fm."""
    return await sfm_fetch_user_profile(u)
async def fetch_track_info(u, a, t):
    """Get track info from stats.fm: search artist by name, get top tracks for that artist, find the specific track."""
    # Step 1: Search for artist by name
    artists = await statsfm_search_artists(a, limit=10)
    if not artists:
        return None
    artist_norm = _normalize_artist_name(a)
    best_artist_id = None
    best_artist_name = a
    for art in artists:
        an = art.get("name", "")
        if _normalize_artist_name(an) == artist_norm:
            best_artist_id = art.get("id")
            best_artist_name = an
            break
    if best_artist_id is None:
        best_artist_id = artists[0].get("id")
        best_artist_name = artists[0].get("name", a)
    if best_artist_id is None:
        return None
    # Step 2: Get user's top tracks for that artist
    data = await statsfm_user_top_tracks_from_artist(u, best_artist_id, limit=500)
    if not data:
        return None
    # Step 3: Find the specific track
    for track in data:
        if not isinstance(track, dict):
            continue
        # TopTrack wraps track in "track" field: {"track": {...}, "streams": N}
        track_obj = track.get("track", track)
        track_name = track_obj.get("name", "")
        if track_name.lower() != t.lower():
            continue
        # Get artist name from the track
        artist_raw = track_obj.get("artists") or track_obj.get("artist") or []
        if isinstance(artist_raw, dict):
            artist_raw = [artist_raw]
        if not isinstance(artist_raw, list):
            artist_raw = [str(artist_raw)]
        track_artist_name = ""
        for ar in artist_raw:
            if isinstance(ar, dict):
                ar_name = ar.get("name", "")
            else:
                ar_name = str(ar)
            if _normalize_artist_name(ar_name) == artist_norm:
                track_artist_name = ar_name
                break
        if not track_artist_name:
            track_artist_name = best_artist_name
        album_raw = track_obj.get("album", "")
        album_name = album_raw.get("name", "") if isinstance(album_raw, dict) else str(album_raw)
        image = track_obj.get("image", "")
        if isinstance(image, list) and image:
            img0 = image[0]
            image = img0.get("url", "") if isinstance(img0, dict) else str(img0)
        pc = 0
        if isinstance(track.get("streams"), int):
            pc = track["streams"]
        elif isinstance(track_obj.get("playcount"), int):
            pc = track_obj["playcount"]
        return {
            "track": {
                "name": track_name,
                "artist": {"#text": track_artist_name, "name": track_artist_name},
                "album": {"title": album_name, "image": [{"#text": image, "size": "large"}] if image else []},
                "listeners": "0",
                "playcount": str(pc),
                "userplaycount": str(pc),
                "url": f"https://www.last.fm/music/{urllib.parse.quote(track_artist_name)}/_/{urllib.parse.quote(track_name)}",
                "toptags": {"tag": []}
            }
        }
    return None


async def fetch_artist_info(u, artist):
    """Get artist info from stats.fm (user playcount from /top/artists). Returns Last.fm-compatible shape."""
    data = await statsfm_user_top_artists(u, limit=100)
    if not data:
        return None
    for art in data:
        if not isinstance(art, dict):
            continue
        if art.get("name", "").lower() != artist.lower():
            continue
        image = art.get("image") or ""
        if isinstance(image, list) and image:
            img0 = image[0]
            image = img0.get("url", "") if isinstance(img0, dict) else str(img0)
        pc = int(art.get("playcount", 0))
        return {
            "artist": {
                "name": art.get("name", artist),
                "stats": {
                    "userplaycount": str(pc),
                    "playcount": "0",
                    "listeners": "0"
                },
                "image": [{"#text": image, "size": "large"}] if image else [],
                "url": f"https://www.last.fm/music/{urllib.parse.quote(art.get('name', artist))}",
                "similar": {"artist": []},
                "toptags": {"tag": []}
            }
        }
    return None


async def fetch_album_info(u, artist, album):
    """Get album info from stats.fm (derive user playcount from /top/tracks matching album)."""
    data = await statsfm_user_top_tracks(u, limit=100)
    if not data:
        return None
    total_user_plays = 0
    image_url = ""
    for track in data:
        if not isinstance(track, dict):
            continue
        track_album = track.get("album", "")
        if isinstance(track_album, dict):
            track_album = track_album.get("name", "")
        else:
            track_album = str(track_album)
        if track_album.lower() != album.lower():
            continue
        total_user_plays += int(track.get("playcount", 0))
        if not image_url and track.get("image"):
            img = track.get("image")
            if isinstance(img, str):
                image_url = img
            elif isinstance(img, list) and img:
                img0 = img[0]
                image_url = img0.get("url", "") if isinstance(img0, dict) else str(img0)
    if total_user_plays == 0:
        return None
    return {
        "album": {
            "name": album,
            "artist": artist,
            "listeners": "0",
            "playcount": str(total_user_plays),
            "userplaycount": str(total_user_plays),
            "url": "",
            "image": [{"#text": image_url, "size": "large"}] if image_url else [],
            "toptags": {"tag": []}
        }
    }
async def fetch_artist_playcount(session, u, artist):
    """Get user's total plays for an artist from stats.fm: search artist by name, then get top tracks for that artist ID."""
    try:
        artists = await statsfm_search_artists(artist, limit=10)
        if not artists:
            return 0
        artist_norm = _normalize_artist_name(artist)
        best_artist_id = None
        for a in artists:
            a_name = a.get("name", "")
            if _normalize_artist_name(a_name) == artist_norm:
                best_artist_id = a.get("id")
                break
        if best_artist_id is None:
            best_artist_id = artists[0].get("id")
        if best_artist_id is None:
            return 0
        data = await statsfm_user_top_tracks_from_artist(u, best_artist_id, limit=500)
        if not data:
            return 0
        total = 0
        for track in data:
            if not isinstance(track, dict):
                continue
            # TopTrack wraps track in "track" field: {"track": {...}, "streams": N}
            if isinstance(track.get("streams"), int):
                total += track["streams"]
        return total
    except Exception:
        pass
    return 0

async def fetch_album_playcount(session, u, artist, album):
    return 0

async def fetch_track_playcount(session, u, artist, track):
    return 0

async def fetch_artist_top_tracks_global(artist, limit=50):
    return []
    return []

async def fetch_user_artist_tracks_lastfm(u, artist):
    """Get user's tracks by artist from stats.fm: search artist by name, then get top tracks for that artist ID."""
    print(f"[DEBUG fetch_user_artist_tracks_lastfm] user={u} artist={artist!r}")
    # Step 1: Search for artist by name to get artist ID
    artists = await statsfm_search_artists(artist, limit=10)
    print(f"[DEBUG fetch_user_artist_tracks_lastfm] search result: {artists}")
    if not artists:
        print(f"[DEBUG fetch_user_artist_tracks_lastfm] no artist found for '{artist}'")
        return []
    # Find best match (exact normalized name first, then first result)
    artist_norm = _normalize_artist_name(artist)
    best_artist_id = None
    best_artist_name = None
    for a in artists:
        a_name = a.get("name", "")
        if _normalize_artist_name(a_name) == artist_norm:
            best_artist_id = a.get("id")
            best_artist_name = a_name
            break
    if best_artist_id is None:
        # Fall back to first search result
        best_artist_id = artists[0].get("id")
        best_artist_name = artists[0].get("name", "")
    print(f"[DEBUG fetch_user_artist_tracks_lastfm] using artist_id={best_artist_id} name={best_artist_name!r}")
    if best_artist_id is None:
        return []
    # Step 2: Get user's top tracks for that artist ID
    data = await statsfm_user_top_tracks_from_artist(u, best_artist_id, limit=500)
    print(f"[DEBUG fetch_user_artist_tracks_lastfm] top tracks data type={type(data).__name__} len={len(data) if isinstance(data, list) else 'n/a'}")
    if not data:
        print(f"[DEBUG fetch_user_artist_tracks_lastfm] no tracks for artist {best_artist_id}")
        return []
    user_tracks = []
    for track in data:
        if not isinstance(track, dict):
            continue
        # TopTrack wraps track in "track" field: {"track": {...}, "streams": N}
        track_obj = track.get("track", track)
        track_name = track_obj.get("name", "") or track_obj.get("trackName", "") or track_obj.get("title", "") or track_obj.get("titleRaw", "")
        artist_raw = track_obj.get("artists") or track_obj.get("artist") or []
        if isinstance(artist_raw, dict):
            artist_raw = [artist_raw]
        if not isinstance(artist_raw, list):
            artist_raw = [str(artist_raw)]
        matched = False
        for a in artist_raw:
            if isinstance(a, dict):
                a_name = a.get("name", "")
            else:
                a_name = str(a)
            if _normalize_artist_name(a_name) == artist_norm:
                matched = True
                break
        if not matched:
            continue
        pc = 0
        if isinstance(track.get("streams"), int):
            pc = track["streams"]
        elif isinstance(track.get("plays"), int):
            pc = track["plays"]
        elif isinstance(track_obj.get("playcount"), int):
            pc = track_obj["playcount"]
        if track_name and pc > 0:
            user_tracks.append((track_name, pc))
    user_tracks.sort(key=lambda x: x[1], reverse=True)
    print(f"[DEBUG fetch_user_artist_tracks_lastfm] returning {len(user_tracks)} tracks: {user_tracks[:5]}")
    return user_tracks

def _normalize_artist_name(name):
    """Lowercase, strip accents/punctuation so 'NF', 'NF!' and 'N.F.' compare equal."""
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", s.lower())


async def fetch_deezer_artist_image(session, artist_name):
    # Ask for a batch of results: Deezer's top hit is often a similarly named
    # artist (e.g. "NF!" for "NF"), so only accept an exact name match and
    # break ties by popularity.
    url = f"https://api.deezer.com/search/artist?q={urllib.parse.quote(artist_name)}&limit=25"
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status == 200:
                data = await r.json()
                artists = data.get('data') if isinstance(data, dict) else None
                target = _normalize_artist_name(artist_name)
                if not artists or not target:
                    return None
                matches = [a for a in artists if _normalize_artist_name(a.get('name')) == target]
                if not matches:
                    return None
                artist = max(matches, key=lambda a: a.get('nb_fan') or 0)
                return artist.get('picture_xl') or artist.get('picture_big') or artist.get('picture')
    except Exception as e:
        logging.error(f"Deezer fetch error: {e}")
    return None

async def fetch_deezer_track_image(session, track_name, artist_name):
    url = f"https://api.deezer.com/search/track?q={urllib.parse.quote(str(track_name) + ' ' + str(artist_name))}"
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=1.5)) as r:
            if r.status == 200:
                data = await r.json()
                if data and 'data' in data and len(data['data']) > 0:
                    track = data['data'][0]
                    album = track.get('album', {})
                    return album.get('cover_xl') or album.get('cover_big') or album.get('cover')
    except Exception as e:
        logging.error(f"Deezer track fetch error: {e}")
    return None

async def scrobble_bot_track(session, artist, track, album=None):
    """No-op: stats.fm bot does not scrobble to Last.fm."""
    return None


_RELEASE_DATE_CACHE = {}
_MB_GROUP_DATE_CACHE = {}
_EDITION_RE = None


def _strip_edition(name):
    """Drop trailing edition markers like '(Deluxe)' so MusicBrainz matches the original album."""
    global _EDITION_RE
    if _EDITION_RE is None:
        import re
        _EDITION_RE = re.compile(
            r"\s*\((?:deluxe(?: edition)?|super deluxe(?: edition)?|expanded edition|"
            r"special edition|limited edition|anniversary edition|tour edition|"
            r"remastered|remaster|collector'?s edition|explicit|clean|edition)\)\s*$",
            re.I,
        )
    cur = (name or "").strip()
    prev = None
    while prev != cur:
        prev = cur
        cur = _EDITION_RE.sub("", cur).strip()
    return cur


def _normalize_title(name):
    """Lowercase, strip accents/punctuation for loose title comparison."""
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _pick_release_date(releases):
    """Earliest meaningful release date from a list of MusicBrainz releases.

    MusicBrainz's ``first-release-date`` includes bootlegs/promos, which can be
    years off the real release (e.g. a 2004-01-08 bootleg making an album that
    came out 2004-06-08 look like a January release). Only trust official
    releases, and prefer full YYYY-MM-DD dates over year-only ones.
    """
    official_full, official_partial, other_full, other_partial = [], [], [], []
    for rel in releases or []:
        date = (rel.get("date") or "").strip()
        if not date:
            continue
        status = (rel.get("status") or "").lower()
        if status in ("bootleg", "promotion", "pseudo-release"):
            continue
        full = len(date.split("-")) == 3
        if status == "official":
            (official_full if full else official_partial).append(date)
        else:
            (other_full if full else other_partial).append(date)
    for bucket in (official_full, official_partial, other_full, other_partial):
        if bucket:
            return min(bucket)
    return None


def choose_release_date(spotify_date, mb_date):
    """Combine Spotify's album date with MusicBrainz's original release date.

    Spotify carries the label's date, but for deluxe/reissue editions it can be
    years later than the original album. MusicBrainz can fill that gap, yet it
    also contains bad entries (leaks/bootlegs) a few days or weeks early, so only
    trust it when it is more than ~6 months older than Spotify's date.
    """
    def _parse(value):
        if value and len(value.split("-")) == 3:
            try:
                return datetime.strptime(value, "%Y-%m-%d")
            except ValueError:
                return None
        return None

    sp = _parse(spotify_date)
    mb = _parse(mb_date)
    if sp and mb:
        return mb_date if (sp - mb).days > 180 else spotify_date
    return spotify_date if sp else (mb_date if mb else None)


async def _mb_group_date(session, group_id, headers):
    """Earliest official release date for a MusicBrainz release group."""
    if not group_id:
        return None
    if group_id in _MB_GROUP_DATE_CACHE:
        return _MB_GROUP_DATE_CACHE[group_id]
    date = None
    try:
        async with _LASTFM_SEM:
            async with session.get(
                f"https://musicbrainz.org/ws/2/release-group/{group_id}?inc=releases&fmt=json",
                headers=headers, timeout=aiohttp.ClientTimeout(total=5)
            ) as r:
                if r.status == 200:
                    data = await r.json()
                    date = _pick_release_date(data.get("releases"))
    except Exception:
        date = None
    _MB_GROUP_DATE_CACHE[group_id] = date
    if len(_MB_GROUP_DATE_CACHE) > 2000:
        _MB_GROUP_DATE_CACHE.pop(next(iter(_MB_GROUP_DATE_CACHE)))
    return date


async def _mb_release_group(session, artist_name, album_name):
    headers = {"User-Agent": "DJScratchBot/1.0 ( https://github.com/GamerNation12/DJ-Scratch )"}
    for cand in (album_name.strip(), _strip_edition(album_name)):
        target = _normalize_title(cand)
        if not target:
            continue
        groups = []
        try:
            async with _LASTFM_SEM:
                async with session.get(
                    f"https://musicbrainz.org/ws/2/release-group/?query=releasegroup:{urllib.parse.quote(cand)}%20AND%20artist:{urllib.parse.quote(artist_name)}&fmt=json&limit=10",
                    headers=headers, timeout=aiohttp.ClientTimeout(total=5)
                ) as r:
                    if r.status == 200:
                        data = await r.json()
                        groups = data.get("release-groups") or []
        except Exception:
            continue
        # Only exact title matches; a fuzzy hit would attach another album's date.
        exact = [g for g in groups if _normalize_title(g.get("title")) == target]
        for g in exact[:3]:
            date = await _mb_group_date(session, g.get("id"), headers)
            if date:
                return date
    return None


async def fetch_musicbrainz_release_date(session, artist_name, track_name, album_name=None):
    """Return an original release date (YYYY-MM-DD) for an album from MusicBrainz."""
    key = ((artist_name or "").lower(), (track_name or "").lower(), (album_name or "").lower())
    if key in _RELEASE_DATE_CACHE:
        return _RELEASE_DATE_CACHE[key]
    headers = {"User-Agent": "DJScratchBot/1.0 ( https://github.com/GamerNation12/DJ-Scratch )"}
    date = None
    try:
        if album_name:
            date = await _mb_release_group(session, artist_name, album_name)
        if not date:
            async with _LASTFM_SEM:
                async with session.get(
                    f"https://musicbrainz.org/ws/2/recording/?query=recording:{urllib.parse.quote(track_name)}%20AND%20artist:{urllib.parse.quote(artist_name)}&fmt=json&limit=5&inc=releases",
                    headers=headers, timeout=aiohttp.ClientTimeout(total=5)
                ) as r:
                    if r.status == 200:
                        data = await r.json()
                        all_releases = []
                        for rec in (data.get("recordings") or []):
                            all_releases.extend(rec.get("release-list") or [])
                        date = _pick_release_date(all_releases)
    except Exception as e:
        logging.error(f"MusicBrainz release date fetch error: {e}")
    _RELEASE_DATE_CACHE[key] = date
    if len(_RELEASE_DATE_CACHE) > 2000:
        _RELEASE_DATE_CACHE.pop(next(iter(_RELEASE_DATE_CACHE)))
    return date


async def fetch_musicbrainz_artist_info(session, artist_name):
    url = f"https://musicbrainz.org/ws/2/artist/?query=artist:{urllib.parse.quote(artist_name)}&fmt=json"
    headers = {"User-Agent": "DJScratchBot/1.0 ( https://github.com/GamerNation12/DJ-Scratch )"}
    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=5)) as r:
            if r.status == 200:
                data = await r.json()
                if data and 'artists' in data and len(data['artists']) > 0:
                    artist = data['artists'][0]
                    return {
                        "type": artist.get("type"), # 'Group' or 'Person'
                        "country": artist.get("country"), # e.g. 'US', 'GB'
                        "start_date": artist.get("life-span", {}).get("begin")
                    }
    except Exception as e:
        logging.error(f"MusicBrainz fetch error: {e}")
    return None


# =============================================================================
# stats.fm API functions (primary stats source)
# =============================================================================
from src.utils.statsfm import (
    statsfm_user_top_tracks,
    statsfm_user_top_artists,
    statsfm_user_recent,
    statsfm_user_currently_streaming,
    statsfm_user_profile,
    statsfm_search_artists,
    statsfm_user_top_tracks_from_artist,
)


def _sfm_image(track_or_artist: Dict) -> List[Dict]:
    """Build Last.fm-compatible image array from stats.fm image URL."""
    img = track_or_artist.get("image")
    if img:
        return [{"#text": img, "size": "large"}]
    return []


async def sfm_fetch_top_artists(u: str, p: str = "overall", l: int = 10):
    """Get top artists from stats.fm (returns Last.fm-compatible shape)."""
    data = await statsfm_user_top_artists(u, limit=l)
    if not data:
        return None
    artists = []
    for a in data:
        artists.append({
            "name": a["name"],
            "playcount": str(a["playcount"]),
            "image": _sfm_image(a),
        })
    return {"topartists": {"artist": artists}}


async def sfm_fetch_top_tracks(u: str, p: str = "overall", l: int = 10):
    """Get top tracks from stats.fm (returns Last.fm-compatible shape)."""
    data = await statsfm_user_top_tracks(u, limit=l)
    if not data:
        return None
    tracks = []
    for t in data:
        tracks.append({
            "name": t["name"],
            "artist": {"name": t["artist"]},
            "playcount": str(t["playcount"]),
            "image": _sfm_image(t),
        })
    return {"toptracks": {"track": tracks}}


async def sfm_fetch_top_albums(u: str, p: str = "overall", l: int = 10):
    """Get top albums from stats.fm (returns Last.fm-compatible shape).
    stats.fm doesn't expose top albums via public API, so returns empty."""
    return {"topalbums": {"album": []}}


async def sfm_fetch_now_playing(u: str, l: int = 1):
    """Get now playing track from stats.fm (/streams/current, requires auth)."""
    from datetime import datetime, timezone
    data = await statsfm_user_currently_streaming(u)
    print(f"[DEBUG sfm_fetch_now_playing] user={u} data={data!r}")
    if not data:
        print(f"[DEBUG sfm_fetch_now_playing] no data from stats.fm")
        return None
    # statsfm.js wraps single-item responses in ItemResponse: { item: {...} }
    track_obj = data.get("item") if isinstance(data, dict) else None
    if track_obj is None:
        track_obj = data if isinstance(data, dict) else None
    if not track_obj or not isinstance(track_obj, dict):
        return None
    # stats.fm may nest the actual track under a "track" key
    inner = track_obj.get("track")
    if isinstance(inner, dict):
        track_obj = inner
    # stats.fm /streams/current only returns currently playing tracks
    is_np = True
    # played_at for additional info (not required for now-playing detection)
    played_at = track_obj.get("played_at") or track_obj.get("playedAt")
    if played_at:
        try:
            pt = datetime.fromisoformat(str(played_at).replace("Z", "+00:00"))
        except Exception:
            pass
    # artist may be a dict, string, or array of dicts
    artist_raw = track_obj.get("artist") or track_obj.get("artists") or {}
    if isinstance(artist_raw, list):
        artist_name = artist_raw[0].get("name", "") if artist_raw and isinstance(artist_raw[0], dict) else str(artist_raw[0])
    elif isinstance(artist_raw, dict):
        artist_name = artist_raw.get("name", "") or ""
    else:
        artist_name = str(artist_raw) or ""
    # track name
    track_name = track_obj.get("name") or track_obj.get("track") or ""
    # image may be a URL string or array of image objects
    image = track_obj.get("image") or ""
    if not image:
        images = track_obj.get("images") or track_obj.get("image") or []
        if isinstance(images, list) and images:
            img0 = images[0]
            image = img0.get("url", "") if isinstance(img0, dict) else str(img0)
        elif isinstance(images, str):
            image = images
    # album
    album_raw = track_obj.get("album") or {}
    album_name = album_raw.get("name", "") if isinstance(album_raw, dict) else str(album_raw) or ""
    track = {
        "name": track_name if isinstance(track_name, str) else "",
        "artist": {"#text": artist_name},
        "album": {"#text": album_name},
        "image": [{"#text": image, "size": "large"}] if image else [],
        "@attr": {"nowplaying": "true"} if is_np else {},
    }
    return {"recenttracks": {"track": [track]}}


async def sfm_fetch_user_profile(u: str):
    """Get user profile from stats.fm (Last.fm alternative)."""
    data = await statsfm_user_profile(u)
    if not data:
        return None
    return {
        "user": {
            "name": data["username"],
            "realname": data["display_name"],
            "image": _sfm_image(data),
        }
    }


# Smart wrappers: try stats.fm first, fall back to Last.fm
async def fetch_top_artists_sfm_first(u, p='overall', l=10):
    """Try stats.fm first, fall back to Last.fm."""
    data = await sfm_fetch_top_artists(u, p, l)
    if data:
        return data
    return await fetch_top_artists(u, p, l)


async def fetch_top_tracks_sfm_first(u, p='overall', l=10):
    """Try stats.fm first, fall back to Last.fm."""
    data = await sfm_fetch_top_tracks(u, p, l)
    if data:
        return data
    return await fetch_top_tracks(u, p, l)


async def fetch_now_playing_sfm_first(u, l=1):
    """Try stats.fm first, fall back to Last.fm."""
    data = await sfm_fetch_now_playing(u, l)
    if data:
        return data
    return await fetch_now_playing(u, l)


async def fetch_user_profile_sfm_first(u):
    """Try stats.fm first, fall back to Last.fm."""
    data = await sfm_fetch_user_profile(u)
    if data:
        return data
    return await fetch_user_profile(u)




