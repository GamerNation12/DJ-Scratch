import aiohttp
import asyncio
import os
import urllib.parse

_lastfm_session = None

async def get_lastfm_session():
    global _lastfm_session
    if _lastfm_session is None or _lastfm_session.closed:
        _lastfm_session = aiohttp.ClientSession()
    return _lastfm_session

async def fetch_lastfm_track_durations(tracks: list):
    """
    Fetches track durations from Last.fm API.
    `tracks` is a list of tuples: (artist_name, track_name)
    Returns a dict mapping (artist_name, track_name) -> duration_ms
    """
    if not tracks:
        return {}
        
    api_key = os.getenv('LASTFM_API_KEY')
    if not api_key:
        return {}
        
    session = await get_lastfm_session()
    durations = {}
    
    # Use a semaphore to limit concurrent connections to Last.fm to 20
    sem = asyncio.Semaphore(20)
    
    async def fetch_single(artist, track):
        url = f"http://ws.audioscrobbler.com/2.0/?method=track.getInfo&api_key={api_key}&artist={urllib.parse.quote(artist)}&track={urllib.parse.quote(track)}&format=json"
        async with sem:
            try:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        duration_str = data.get('track', {}).get('duration')
                        if duration_str:
                            duration_ms = int(duration_str)
                            if duration_ms > 0:
                                durations[(artist, track)] = duration_ms
            except Exception as e:
                pass

    tasks = [fetch_single(artist, track) for artist, track in tracks]
    await asyncio.gather(*tasks)
            
    return durations

