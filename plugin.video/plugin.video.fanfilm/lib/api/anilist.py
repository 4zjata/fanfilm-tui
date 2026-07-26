# -*- coding: utf-8 -*-
"""
FanFilm - AniList API client & ID mapping
"""

import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from lib.ff import requests, cache, control
from lib.ff.log_utils import fflog, fflog_exc
from lib.ff.settings import settings
from lib.defs import MediaRef
from lib.ff.item import FFItem, FFTitleAlias

ANILIST_API_URL = "https://graphql.anilist.co"
ANIZIP_API_URL = "https://api.ani.zip/mappings?anilist_id=%s"

_fribb_reverse_index: Optional[Dict[int, Dict[str, Any]]] = None

def _post_graphql(query: str, variables: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        payload = {
            'query': query,
            'variables': variables
        }
        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }
        resp = requests.post(ANILIST_API_URL, json=payload, headers=headers, timeout=15)
        if resp and resp.status_code == 200:
            return resp.json()
        else:
            fflog(f"anilist: API error status={getattr(resp, 'status_code', '?')}")
    except Exception:
        fflog_exc()
    return None

def make_anilist_ffitem(media: Dict[str, Any]) -> FFItem:
    is_movie = media.get('format') == 'MOVIE'
    mtype = 'movie' if is_movie else 'show'
    
    ref = MediaRef(mtype, media['id'])
    item = FFItem(ref)
    item.is_anilist = True
    item.anilist_id = media['id']
    
    # Title selection (respecting tui.anime_title_lang)
    title_lang = settings.getString("tui.anime_title_lang") or "romaji"
    titles = media.get('title') or {}
    
    if title_lang == "english":
        item.title = titles.get('english') or titles.get('romaji') or titles.get('native') or ''
    else:
        item.title = titles.get('romaji') or titles.get('english') or titles.get('native') or ''
        
    item.label = item.title
    
    aliases = []
    if titles.get('romaji'):
        aliases.append(FFTitleAlias(titles['romaji'], 'romaji'))
    if titles.get('english'):
        aliases.append(FFTitleAlias(titles['english'], 'en'))
    if titles.get('native'):
        aliases.append(FFTitleAlias(titles['native'], 'native'))
    for syn in media.get('synonyms') or []:
        if syn and isinstance(syn, str):
            aliases.append(FFTitleAlias(syn, 'synonym'))
            
    if aliases:
        item.aliases_info = tuple(aliases)
    
    # Clean description HTML tags
    desc = media.get('description') or ''
    desc_clean = re.sub(r'<[^>]+>', '', desc).strip()
    item.vtag.setPlot(desc_clean)
    
    # Year
    start_date = media.get('startDate') or {}
    year = start_date.get('year')
    if year:
        item.vtag.setYear(year)
        item.setLabel2(str(year))
        
    # Cover / Poster image
    cover = media.get('coverImage') or {}
    poster_url = cover.get('large') or cover.get('medium')
    if poster_url:
        item.setArt({'poster': poster_url, 'thumb': poster_url})
        
    # Banner / Landscape image
    banner_url = media.get('bannerImage')
    if banner_url:
        item.getArt().update({'landscape': banner_url, 'fanart': banner_url})
        
    # Mark as anime keyword ID '210024' (TMDB Anime keyword ID)
    item.keywords = ['210024']
    
    if media.get('idMal'):
        item.mal_id = media['idMal']
    
    if not is_movie:
        item.total_episodes = media.get('episodes') or 0
        
    genres = media.get('genres')
    if genres and isinstance(genres, list):
        item.vtag.setGenres(genres)
        
    return item

MEDIA_FIELDS = """
id
idMal
title {
  romaji
  english
  native
}
coverImage {
  large
  medium
}
bannerImage
description
startDate {
  year
}
format
episodes
genres
synonyms
"""

def search_anime(query: str, page: int = 1) -> List[FFItem]:
    gql = f"""
    query ($search: String, $page: Int) {{
      Page(page: $page, perPage: 20) {{
        media(search: $search, type: ANIME) {{
          {MEDIA_FIELDS}
        }}
      }}
    }}
    """
    res = _post_graphql(gql, {'search': query, 'page': page})
    if not res:
        return []
    
    media_list = res.get('data', {}).get('Page', {}).get('media') or []
    return [make_anilist_ffitem(m) for m in media_list]

def get_trending_anime(page: int = 1) -> List[FFItem]:
    gql = f"""
    query ($page: Int) {{
      Page(page: $page, perPage: 20) {{
        media(sort: TRENDING_DESC, type: ANIME) {{
          {MEDIA_FIELDS}
        }}
      }}
    }}
    """
    res = _post_graphql(gql, {'page': page})
    if not res:
        return []
    
    media_list = res.get('data', {}).get('Page', {}).get('media') or []
    return [make_anilist_ffitem(m) for m in media_list]

def get_popular_anime(page: int = 1) -> List[FFItem]:
    gql = f"""
    query ($page: Int) {{
      Page(page: $page, perPage: 20) {{
        media(sort: POPULARITY_DESC, type: ANIME) {{
          {MEDIA_FIELDS}
        }}
      }}
    }}
    """
    res = _post_graphql(gql, {'page': page})
    if not res:
        return []
    
    media_list = res.get('data', {}).get('Page', {}).get('media') or []
    return [make_anilist_ffitem(m) for m in media_list]

def get_top_rated_anime(page: int = 1) -> List[FFItem]:
    gql = f"""
    query ($page: Int) {{
      Page(page: $page, perPage: 20) {{
        media(sort: SCORE_DESC, type: ANIME) {{
          {MEDIA_FIELDS}
        }}
      }}
    }}
    """
    res = _post_graphql(gql, {'page': page})
    if not res:
        return []
    
    media_list = res.get('data', {}).get('Page', {}).get('media') or []
    return [make_anilist_ffitem(m) for m in media_list]

def get_seasonal_anime(season: str, year: int, page: int = 1) -> List[FFItem]:
    gql = f"""
    query ($season: MediaSeason, $year: Int, $page: Int) {{
      Page(page: $page, perPage: 20) {{
        media(season: $season, seasonYear: $year, type: ANIME, sort: POPULARITY_DESC) {{
          {MEDIA_FIELDS}
        }}
      }}
    }}
    """
    res = _post_graphql(gql, {'season': season.upper(), 'year': year, 'page': page})
    if not res:
        return []
    
    media_list = res.get('data', {}).get('Page', {}).get('media') or []
    return [make_anilist_ffitem(m) for m in media_list]

def get_anime_by_genre(genre: str, page: int = 1) -> List[FFItem]:
    gql = f"""
    query ($genre: String, $page: Int) {{
      Page(page: $page, perPage: 20) {{
        media(genre: $genre, type: ANIME, sort: POPULARITY_DESC) {{
          {MEDIA_FIELDS}
        }}
      }}
    }}
    """
    res = _post_graphql(gql, {'genre': genre, 'page': page})
    if not res:
        return []
    
    media_list = res.get('data', {}).get('Page', {}).get('media') or []
    return [make_anilist_ffitem(m) for m in media_list]

def get_anilist_media_details(anilist_id: int) -> Optional[FFItem]:
    gql = f"""
    query ($id: Int) {{
      Media(id: $id, type: ANIME) {{
        {MEDIA_FIELDS}
      }}
    }}
    """
    res = _post_graphql(gql, {'id': anilist_id})
    if not res:
        return None
    media = res.get('data', {}).get('Media')
    if not media:
        return None
    return make_anilist_ffitem(media)

@requests.netcache('anizip')
def _fetch_anizip_mappings(anilist_id: int) -> Optional[Dict[str, Any]]:
    url = ANIZIP_API_URL % anilist_id
    try:
        resp = requests.get(url, timeout=10)
        if resp and resp.status_code == 200:
            return resp.json()
    except Exception:
        fflog_exc()
    return None

def get_anilist_episodes(anilist_id: int) -> List[FFItem]:
    ep_items = []
    
    # 1. Try to get detailed episodes from ani.zip
    anizip = _fetch_anizip_mappings(anilist_id)
    if anizip and 'episodes' in anizip:
        eps_data = anizip['episodes']
        for ep_num_str, ep_data in sorted(eps_data.items(), key=lambda x: int(x[0]) if x[0].isdigit() else 999):
            ep_num = int(ep_num_str) if ep_num_str.isdigit() else 1
            
            # Extract title in English/Romanized preference
            title_lang = settings.getString("tui.anime_title_lang") or "romaji"
            titles = ep_data.get('title') or {}
            ep_title = titles.get('en') or titles.get('ro') or titles.get('ja') or f"Odcinek {ep_num}"
            
            ref = MediaRef('show', anilist_id, season=1, episode=ep_num)
            item = FFItem(ref)
            item.is_anilist = True
            item.anilist_id = anilist_id
            item.season = 1
            item.episode = ep_num
            item.title = ep_title
            item.label = f"Odcinek {ep_num}: {ep_title}"
            
            summary = ep_data.get('overview') or ep_data.get('summary')
            if summary:
                item.vtag.setPlot(summary)
                
            img = ep_data.get('image')
            if img:
                item.setArt({'thumb': img, 'poster': img})
                
            item.keywords = ['210024']
            ep_items.append(item)
            
    # 2. Fallback to AniList simple count
    if not ep_items:
        details = get_anilist_media_details(anilist_id)
        total_eps = details.total_episodes if details else 12
        if total_eps <= 0:
            total_eps = 12
            
        for ep_num in range(1, total_eps + 1):
            ref = MediaRef('show', anilist_id, season=1, episode=ep_num)
            item = FFItem(ref)
            item.is_anilist = True
            item.anilist_id = anilist_id
            item.season = 1
            item.episode = ep_num
            item.title = f"Odcinek {ep_num}"
            item.label = f"Odcinek {ep_num}"
            item.keywords = ['210024']
            ep_items.append(item)
            
    return ep_items

def get_reverse_fribb_index() -> Dict[int, Dict[str, Any]]:
    global _fribb_reverse_index
    if _fribb_reverse_index is not None:
        return _fribb_reverse_index
        
    index = {}
    cached = cache.cache_get('kitsu_fribb_index', control.providercacheFile)
    if not cached:
        from lib.api.kitsu import _get_fribb_index
        try:
            _get_fribb_index()
            cached = cache.cache_get('kitsu_fribb_index', control.providercacheFile)
        except Exception:
            pass
            
    if cached and cached.get('value'):
        try:
            fribb_data = json.loads(cached['value'])
            for key, rows in fribb_data.items():
                mtype, _, tmdb_id = key.partition(':')
                for row in rows:
                    if len(row) >= 3 and row[2]:
                        al_id = int(row[2])
                        index[al_id] = {
                            'tmdb_id': int(tmdb_id),
                            'type': mtype,
                            'mal_id': row[1],
                            'kitsu_id': row[0]
                        }
        except Exception:
            pass
            
    _fribb_reverse_index = index
    return index

def resolve_anilist_to_tmdb(anilist_id: int, episode_num: int) -> Optional[Tuple[int, int, int, str]]:
    """
    Resolves AniList ID + Episode Number to: (tmdb_id, tmdb_season, tmdb_episode, episode_title)
    """
    # 1. Try mapping from api.ani.zip
    anizip = _fetch_anizip_mappings(anilist_id)
    if anizip:
        mappings = anizip.get('mappings') or {}
        tmdb_id = mappings.get('themoviedb_id')
        
        # If ani.zip returns TMDB ID
        if tmdb_id:
            # Look up season and episode number
            eps_data = anizip.get('episodes') or {}
            ep_data = eps_data.get(str(episode_num))
            
            if ep_data:
                tvdb_season = ep_data.get('tvdb_season')
                tvdb_episode = ep_data.get('tvdb_episode')
                
                if tvdb_season is not None and tvdb_episode is not None:
                    titles = ep_data.get('title') or {}
                    title_lang = settings.getString("tui.anime_title_lang") or "romaji"
                    title = titles.get('en') or titles.get('ro') or titles.get('ja') or f"Odcinek {episode_num}"
                    return int(tmdb_id), int(tvdb_season), int(tvdb_episode), title
                    
            # Fallback if specific episode mapping not found, use season 1
            return int(tmdb_id), 1, episode_num, f"Odcinek {episode_num}"

    # 2. Local Fribb fallback
    rev_index = get_reverse_fribb_index()
    mapped = rev_index.get(anilist_id)
    if mapped:
        return mapped['tmdb_id'], 1, episode_num, f"Odcinek {episode_num}"
        
    return None
