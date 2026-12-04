import asyncio
import aiohttp
import logging
import os
import time as _time
from typing import Optional, Dict, List, Any

logger = logging.getLogger("statsfm")

# --- stats.fm public REST API ---
# Base URL from statsfm.js DefaultOptions: https://api.stats.fm/api
# Routes from statsfm.js UsersManager:
#   GET /users/{userId}
#   GET /users/{userId}/streams/current   (currently playing, requires auth)
#   GET /users/{userId}/streams/recent    (recently played, requires auth)
#   GET /users/{userId}/top/tracks
#   GET /users/{userId}/top/artists
# stats.fm endpoints require OAuth Bearer token auth (STATSFM_AUTH_ACCESS_TOKEN).
# Default host observed from stats.fm frontend network calls:
STATSFM_BASE = os.getenv("STATSFM_API_BASE", "https://api-v2.stats.fm/api/v1")

# Tiny in-memory TTL cache for stats.fm GETs
_cache: dict = {}  # url -> (data, expiry_ts)


def _cache_get(url: str) -> Optional[Any]:
    entry = _cache.get(url)
    if entry is None:
        return None
    data, expiry = entry
    if _time.monotonic() > expiry:
        _cache.pop(url, None)
        return None
    return data


def _cache_set(url: str, data: Any, ttl: int = 300) -> None:
    _cache[url] = (data, _time.monotonic() + ttl)


async def statsfm_get(path: str, params: Optional[Dict] = None, timeout_s: int = 10, ttl: int = 300, auth: bool = True) -> Optional[Dict[str, Any]]:
    """Fetch from stats.fm public REST endpoint."""
    url = f"{STATSFM_BASE}/{path.lstrip('/')}"
    cached = _cache_get(url)
    if cached is not None:
        return cached

    try:
        headers = {
            "User-Agent": "@statsfm/statsfm.js (1.0.0) Node.js/v1"
        }
        if auth:
            try:
                from src.core.config import STATSFM_AUTH_ACCESS_TOKEN
                if STATSFM_AUTH_ACCESS_TOKEN:
                    headers["Authorization"] = f"Bearer {STATSFM_AUTH_ACCESS_TOKEN}"
            except Exception:
                pass
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params, headers=headers, timeout=aiohttp.ClientTimeout(total=timeout_s)) as r:
                print(f"[DEBUG statsfm_get] {r.status} {url} params={params} auth={auth}")
                if r.status != 200:
                    text = await r.text()
                    print(f"[DEBUG statsfm_get] error response body: {text[:500]}")
                    logger.error(f"stats.fm API Error (status {r.status}) for {url}")
                    return None
                try:
                    data = await r.json()
                except Exception:
                    logger.error(f"Failed to parse JSON from stats.fm API: {url}")
                    return None

                print(f"[DEBUG statsfm_get] parsed data keys={list(data.keys()) if isinstance(data, dict) else type(data).__name__}")
                _cache_set(url, data, ttl=ttl)
                return data
    except Exception as e:
        logger.error(f"stats.fm API request failed: {e}")
        return None


# ---------------------------------------------------------------------------
# Response normalisation helpers
# ---------------------------------------------------------------------------

def _sfm_image(track_or_artist: Dict) -> List[Dict]:
    """Build Last.fm-compatible image array from stats.fm image URL."""
    img = track_or_artist.get("image")
    if img:
        return [{"#text": img, "size": "large"}]
    return []


# ---------------------------------------------------------------------------
# stats.fm API wrappers (return Last.fm-compatible shapes where useful)
# ---------------------------------------------------------------------------

async def statsfm_user_top_tracks(username: str, limit: int = 10) -> Optional[List[Dict]]:
    """Get a user's top tracks from stats.fm."""
    print(f"[DEBUG statsfm_user_top_tracks] user={username!r} limit={limit}")
    data = await statsfm_get(f"users/{username}/top/tracks", {"limit": limit})
    print(f"[DEBUG statsfm_user_top_tracks] data={type(data).__name__} keys={list(data.keys()) if isinstance(data, dict) else 'n/a'}")
    if not data:
        print(f"[DEBUG statsfm_user_top_tracks] no data")
        return None
    # stats.fm wraps results in {items: [...]}
    items = data.get("items") if isinstance(data, dict) else None
    if items is None:
        items = data if isinstance(data, list) else []
    print(f"[DEBUG statsfm_user_top_tracks] returning {len(items)} items")
    return items


async def statsfm_user_top_artists(username: str, limit: int = 10) -> Optional[List[Dict]]:
    """Get a user's top artists from stats.fm."""
    data = await statsfm_get(f"users/{username}/top/artists", {"limit": limit})
    if not data:
        return None
    items = data.get("items") if isinstance(data, dict) else None
    if items is None:
        items = data if isinstance(data, list) else []
    return items


async def statsfm_user_recent(username: str, limit: int = 10) -> Optional[List[Dict]]:
    """Get a user's recent scrobbles from stats.fm."""
    data = await statsfm_get(f"users/{username}/streams/recent", {"limit": limit}, ttl=30)
    if not data:
        return None
    return data


async def statsfm_user_currently_streaming(username: str) -> Optional[Dict]:
    """Get a user's currently playing track from stats.fm (/streams/current)."""
    data = await statsfm_get(f"users/{username}/streams/current", ttl=15)
    if not data:
        return None
    return data


async def statsfm_user_profile(username: str) -> Optional[Dict]:
    """Get a user's profile from stats.fm."""
    data = await statsfm_get(f"users/{username}")
    if not data:
        return None
    return data


async def test_statsfm(username: str):
    """Test stats.fm connectivity with a real username. Returns (success, message, data)."""
    try:
        data = await statsfm_get(f"users/{username}")
        if data:
            return True, f"stats.fm reachable for user '{username}'", data
        return False, f"stats.fm returned empty/invalid for user '{username}'", None
    except Exception as e:
        return False, f"stats.fm test failed: {e}", None


async def statsfm_search_artists(query: str, limit: int = 10) -> Optional[List[Dict]]:
    """Search for artists by name via /v1/search. Returns list of artist dicts with id/name."""
    data = await statsfm_get("search", {"query": query, "type": "artist", "limit": limit}, ttl=300)
    print(f"[DEBUG statsfm_search_artists] query={query!r} raw data={data!r}")
    if not data:
        return None
    items = data.get("items") if isinstance(data, dict) else None
    artists_section = items.get("artists") if isinstance(items, dict) else None
    if artists_section is None:
        artists_section = items if isinstance(items, list) else []
    print(f"[DEBUG statsfm_search_artists] artists_section={artists_section!r}")
    artists = []
    for item in artists_section:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type", "")
        # Items in the 'artists' section don't have a 'type' field; only skip if type is
        # explicitly set to something other than 'artist'
        if item_type and item_type != "artist":
            continue
        artist_data = item.get("item") or item
        artist_id = artist_data.get("id")
        artist_name = artist_data.get("name", "")
        if artist_id and artist_name:
            artists.append({"id": artist_id, "name": artist_name})
    print(f"[DEBUG statsfm_search_artists] returning {len(artists)} artists: {artists}")
    return artists


async def statsfm_user_top_tracks_from_artist(username: str, artist_id: int, limit: int = 100) -> Optional[List[Dict]]:
    """Get a user's top tracks for a specific artist via /users/{userId}/top/artists/{artistId}/tracks."""
    data = await statsfm_get(f"users/{username}/top/artists/{artist_id}/tracks", {"limit": limit}, ttl=300)
    if not data:
        return None
    items = data.get("items") if isinstance(data, dict) else None
    if items is None:
        items = data if isinstance(data, list) else []
    return items
