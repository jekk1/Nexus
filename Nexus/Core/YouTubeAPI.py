import requests
import json
import re
import time

class YouTubeAPI:
    # * YouTube Data API v3 wrapper untuk official music video
    # Class-level rate limiting (shared across all instances)
    lastCall = 0
    rateLimit = 2.0  # 2 seconds between calls to avoid 429 (increased from 1.0)
    
    def __init__(self, apiKey=None):
        self.apiKey = apiKey
        self.baseUrl = "https://www.googleapis.com/youtube/v3"
    
    def setApiKey(self, apiKey):
        self.apiKey = apiKey
    
    def searchOfficialVideo(self, artist, title, preferLyricVideo=False):
        """
        Cari official music video dari YouTube dengan prioritas:
        1. Official Music Video
        2. Official Live Performance
        3. Live Performance
        4. Official Lyric Video
        
        Args:
            artist: Nama artist
            title: Judul lagu
            preferLyricVideo: Jika True, prioritaskan lyric video (default False)
            
        Returns:
            dict: {videoId, title, thumbnailUrl, description} atau None jika gagal
        """
        if not self.apiKey:
            print("[YouTube] API Key belum diset")
            return None
        
        try:
            # Rate limiting - wait if too many requests (class-level)
            current_time = time.time()
            time_since_last_call = current_time - YouTubeAPI.lastCall
            if time_since_last_call < YouTubeAPI.rateLimit:
                time.sleep(YouTubeAPI.rateLimit - time_since_last_call)
            YouTubeAPI.lastCall = time.time()
            
            # Search once with broad query, then rank results by priority
            query = f"{artist} {title}"
            results = self._searchWithQuery(query, maxResults=10)
            if not results:
                return None
            
            # Score each result by title keywords
            # Prioritas UTAMA: lagu yang BENAR (title match), baru kualitas
            scored = []
            artist_lower = artist.lower()
            title_lower = title.lower()
            for vid in results:
                vtitle = vid.get("title", "").lower() or ""
                vdesc = vid.get("description", "").lower() or ""
                title_text = vtitle + " " + vdesc
                channel_name = vid.get("channelTitle", "").lower() or ""
                
                # Check how well this video matches the requested song
                artist_in_vtitle = artist_lower in vtitle
                title_in_vtitle = title_lower in vtitle
                artist_in_channel = artist_lower.replace(" ", "") in channel_name.replace(" ", "")
                
                # SONG MATCH (primary score) — correct song should ALWAYS beat wrong song
                if title_in_vtitle and (artist_in_vtitle or artist_in_channel):
                    song_match = 10  # Perfect: both artist AND title match
                elif title_in_vtitle:
                    song_match = 5   # Title matches but artist not confirmed
                elif artist_in_vtitle or artist_in_channel:
                    song_match = 2   # Artist matches but wrong song
                else:
                    song_match = 0   # Neither matches — definitely wrong
                
                # QUALITY BONUS (secondary score) — official music video > live > lyric
                quality = 0
                # Note: check order matters! 'Official Lyric Video' contains 'official video'
                # so we must exclude 'lyric' from the generic 'official video' check
                has_official = "official" in title_text
                has_live = "live" in title_text or "performance" in title_text
                has_lyric = "lyric" in title_text or "lyrics" in title_text
                
                if has_official and not has_lyric and ("music video" in title_text or "official video" in title_text):
                    quality = 3
                elif has_official and has_live:
                    quality = 2
                elif has_live:
                    quality = 1
                elif has_official and has_lyric:
                    quality = 1
                
                score = song_match + quality
                scored.append((score, vid))
            
            # Sort by score descending, pick highest
            scored.sort(key=lambda x: -x[0])
            best = scored[0][1]
            
            print(f"[YouTube] Best match: '{best.get('title', '')}' (score={scored[0][0]})")
            return best
            
        except Exception as e:
            print(f"[YouTube] Error: {e}")
            return None
    
    def _searchWithQuery(self, query, maxResults=5):
        """Search YouTube and return list of video results."""
        try:
            # YouTube Data API v3 search endpoint
            url = f"{self.baseUrl}/search"
            params = {
                "part": "snippet",
                "q": query,
                "type": "video",
                "maxResults": maxResults,
                "videoCategoryId": "10",  # Music category
                "key": self.apiKey
            }
            
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            if "items" not in data or not data["items"]:
                return None
            
            # Collect all results
            results = []
            for item in data["items"]:
                videoId = item["id"]["videoId"]
                snippet = item["snippet"]
                
                # Get description (without extra API call - snippet already has basic desc)
                description = snippet.get("description", "")
                
                results.append({
                    "videoId": videoId,
                    "title": snippet["title"],
                    "thumbnailUrl": snippet["thumbnails"]["high"]["url"] if "high" in snippet["thumbnails"] else snippet["thumbnails"]["default"]["url"],
                    "description": description,
                    "channelTitle": snippet["channelTitle"]
                })
            
            return results
            
        except Exception as e:
            print(f"[YouTube] Search error for query '{query}': {e}")
            return None
    
    def getVideoDetails(self, videoId):
        """
        Ambil detail video lengkap (description, dll)
        
        Args:
            videoId: YouTube video ID
            
        Returns:
            dict: Video details atau None jika gagal
        """
        if not self.apiKey:
            return None
        
        try:
            # Rate limiting - wait if too many requests (class-level)
            current_time = time.time()
            time_since_last_call = current_time - YouTubeAPI.lastCall
            if time_since_last_call < YouTubeAPI.rateLimit:
                time.sleep(YouTubeAPI.rateLimit - time_since_last_call)
            YouTubeAPI.lastCall = time.time()
            
            url = f"{self.baseUrl}/videos"
            params = {
                "part": "snippet,contentDetails",
                "id": videoId,
                "key": self.apiKey
            }
            
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            if "items" not in data or not data["items"]:
                return None
            
            return data["items"][0]["snippet"]
            
        except Exception as e:
            print(f"[YouTube] Get video details error: {e}")
            return None
    
    def getEmbedUrl(self, videoId):
        """
        Generate embed URL untuk video
        
        Args:
            videoId: YouTube video ID
            
        Returns:
            str: Embed URL
        """
        return f"https://www.youtube.com/embed/{videoId}"
    
    def getWatchUrl(self, videoId):
        """
        Generate watch URL untuk video
        
        Args:
            videoId: YouTube video ID
            
        Returns:
            str: Watch URL
        """
        return f"https://www.youtube.com/watch?v={videoId}"


# * Cara pakai:
# 1. Dapatkan YouTube API Key dari: https://console.cloud.google.com/
#    - Buat project baru
#    - Enable YouTube Data API v3
#    - Buat API Key
#    - Set restrictions (optional tapi recommended)
#
# 2. Contoh penggunaan:
#    youtube = YouTubeAPI(apiKey="YOUR_API_KEY")
#    result = youtube.searchOfficialVideo("Ari Abdul", "BABYDOLL")
#    if result:
#        print(f"Video ID: {result['videoId']}")
#        print(f"Title: {result['title']}")
#        print(f"Thumbnail: {result['thumbnailUrl']}")
#        print(f"Description: {result['description']}")
#        print(f"Embed URL: {youtube.getEmbedUrl(result['videoId'])}")
