import discord
from src.core.theme import Theme
from src.core.database import db_fetch, format_name, get_local_artist_playcount
from src.core.events import get_lastfm_username, fetch_now_playing, bot
from src.utils.api import fetch_artist_info, fetch_album_info, fetch_track_info, fetch_deezer_artist_image

# Last.fm sends "" instead of an object for empty fields (tags, album, stats...),
# and a bare object instead of a list when there is only one entry.
def _dict(value):
    return value if isinstance(value, dict) else {}

def _int(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0

def _tag_names(value):
    tags = _dict(value).get('tag') or []
    if isinstance(tags, dict):
        tags = [tags]
    if not isinstance(tags, list):
        return []
    return [t['name'] for t in tags if isinstance(t, dict) and t.get('name')]

def _largest_image(value):
    if isinstance(value, list) and value:
        return _dict(value[-1]).get('#text') or ""
    return ""

def _split_query(args):
    """Split "Artist - Title", preferring a spaced dash so "Jay-Z - 4:44" works."""
    sep = " - " if " - " in args else "-"
    artist, title = args.split(sep, 1)
    return artist.strip(), title.strip()

async def get_current_playing_fallback(user, type_needed="artist"):
    username = await get_lastfm_username(user.id)
    if not username: return None, None, None
    np = await fetch_now_playing(username, 1)
    if np and 'recenttracks' in np and np['recenttracks']['track']:
        t = np['recenttracks']['track'][0]
        artist = t['artist']['#text'] if isinstance(t.get('artist'), dict) else t.get('artist')
        track = t.get('name')
        album = t.get('album', {}).get('#text') if isinstance(t.get('album'), dict) else t.get('album')
        if type_needed == "artist": return artist, None, None
        if type_needed == "album": return artist, album, None
        if type_needed == "track": return artist, None, track
    return None, None, None

async def process_artist_info(user, artist_name=None):
    if not artist_name:
        artist_name, _, _ = await get_current_playing_fallback(user, "artist")
        if not artist_name:
            return Theme.get_error_embed(description="You must provide an artist name or be currently scrobbling one."), None
    
    username = await get_lastfm_username(user.id)
    api_data = await fetch_artist_info(username or "dj-scratch", artist_name)
    
    if not api_data or 'error' in api_data or 'artist' not in api_data:
        return Theme.get_error_embed(description=f"Artist **{artist_name}** not found on Last.fm."), None
        
    a = api_data['artist']
    actual_name = a.get('name', artist_name)
    global_listeners = _int(_dict(a.get('stats')).get('listeners'))
    global_plays = _int(_dict(a.get('stats')).get('playcount'))
    user_plays = _int(_dict(a.get('stats')).get('userplaycount'))
    
    url = a.get('url', f"https://www.last.fm/music/{actual_name.replace(' ', '+')}")
    
    tags = _tag_names(a.get('tags'))
    
    embed = Theme.get_embed(title=actual_name, url=url, color=Theme.PRIMARY)
    embed.set_author(name=f"Artist Info for {format_name(user)}", icon_url=user.display_avatar.url)
    
    # Add imported plays from local DB (non-Last.fm scrobbles)
    imported_plays = await get_local_artist_playcount(user.id, actual_name)
    total_user_plays = user_plays + imported_plays

    # Fetch artist cover image from Deezer
    session = getattr(bot, 'session', None)
    artist_image = await fetch_deezer_artist_image(session, actual_name) if session else None

    desc = f"**Your Plays:** `{total_user_plays:,}`\n"
    if imported_plays > 0:
        desc += f"*({user_plays:,} from Last.fm + {imported_plays:,} imported)*\n"
    desc += f"**Global Listeners:** `{global_listeners:,}`\n"
    desc += f"**Global Scrobbles:** `{global_plays:,}`\n"
    if tags: desc += f"\n**Tags:** {', '.join(tags[:5])}"

    embed.description = desc
    if artist_image: embed.set_thumbnail(url=artist_image)

    return embed, None

async def process_album_info(user, args=None):
    artist_name = None
    album_name = None
    
    if not args:
        artist_name, album_name, _ = await get_current_playing_fallback(user, "album")
    elif "-" in args:
        artist_name, album_name = _split_query(args)
    else:
        # No '-': the text is the album name, by the currently playing artist.
        artist_name, _, _ = await get_current_playing_fallback(user, "artist")
        album_name = args.strip()
    
    if not artist_name or not album_name:
        return Theme.get_error_embed(description="Please provide `Artist - Album` or be playing an album."), None

    username = await get_lastfm_username(user.id)
    api_data = await fetch_album_info(username or "dj-scratch", artist_name, album_name)
    
    if not api_data or 'error' in api_data or 'album' not in api_data:
        return Theme.get_error_embed(description=f"Album not found: **{artist_name} - {album_name}**"), None
        
    a = api_data['album']
    actual_album = a.get('name', album_name)
    actual_artist = a.get('artist', artist_name)
    global_listeners = _int(a.get('listeners'))
    global_plays = _int(a.get('playcount'))
    user_plays = _int(a.get('userplaycount'))
    
    url = a.get('url', "")
    image = _largest_image(a.get('image'))
    
    tags = _tag_names(a.get('tags'))
    
    embed = Theme.get_embed(title=f"{actual_artist} - {actual_album}", url=url, color=Theme.PRIMARY)
    embed.set_author(name=f"Album Info for {format_name(user)}", icon_url=user.display_avatar.url)
    
    desc = f"**Your Plays:** `{user_plays:,}`\n"
    desc += f"**Global Listeners:** `{global_listeners:,}`\n"
    desc += f"**Global Scrobbles:** `{global_plays:,}`\n"
    if tags: desc += f"\n**Tags:** {', '.join(tags[:5])}"
    
    embed.description = desc
    if image: embed.set_thumbnail(url=image)
    return embed, None

async def process_track_info(user, args=None):
    artist_name = None
    track_name = None
    
    if not args:
        artist_name, _, track_name = await get_current_playing_fallback(user, "track")
    elif "-" in args:
        artist_name, track_name = _split_query(args)
    else:
        # No '-': the text is the track name, by the currently playing artist.
        artist_name, _, _ = await get_current_playing_fallback(user, "artist")
        track_name = args.strip()
    
    if not artist_name or not track_name:
        return Theme.get_error_embed(description="Please provide `Artist - Track` or be playing a track."), None

    username = await get_lastfm_username(user.id)
    api_data = await fetch_track_info(username or "dj-scratch", artist_name, track_name)
    
    if not api_data or 'error' in api_data or 'track' not in api_data:
        return Theme.get_error_embed(description=f"Track not found: **{artist_name} - {track_name}**"), None
        
    a = api_data['track']
    actual_track = a.get('name', track_name)
    actual_artist = a['artist'].get('name', artist_name) if isinstance(a.get('artist'), dict) else a.get('artist', artist_name)
    global_listeners = _int(a.get('listeners'))
    global_plays = _int(a.get('playcount'))
    user_plays = _int(a.get('userplaycount'))
    
    url = a.get('url', "")
    album = _dict(a.get('album')).get('title', "")
    
    tags = _tag_names(a.get('toptags'))
    
    embed = Theme.get_embed(title=f"{actual_artist} - {actual_track}", url=url, color=Theme.PRIMARY)
    embed.set_author(name=f"Track Info for {format_name(user)}", icon_url=user.display_avatar.url)
    
    desc = f"**Your Plays:** `{user_plays:,}`\n"
    if album: desc += f"**Album:** {album}\n"
    desc += f"**Global Listeners:** `{global_listeners:,}`\n"
    desc += f"**Global Scrobbles:** `{global_plays:,}`\n"
    if tags: desc += f"\n**Tags:** {', '.join(tags[:5])}"
    
    embed.description = desc
    
    # Try to grab album image
    image = _largest_image(_dict(a.get('album')).get('image'))
    if image: embed.set_thumbnail(url=image)
        
    return embed, None
