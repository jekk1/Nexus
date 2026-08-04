import requests
import json
import re
import time

class ArtistAPI:
    # * Artist info scraper menggunakan Last.fm API (gratis, no key needed untuk basic info)
    def __init__(self):
        self.baseUrl = "https://ws.audioscrobbler.com/2.0"
        self.apiKey = "YOUR_LASTFM_API_KEY"  # Get from: https://www.last.fm/api/account/create
        self.lastWikiCall = 0
        self.wikiRateLimit = 3.0  # 3 seconds between calls to avoid 429
    
    def setApiKey(self, apiKey):
        self.apiKey = apiKey
    
    def getArtistInfo(self, artistName):
        """
        Ambil info artist (description, image, genre) dari Last.fm
        
        Args:
            artistName: Nama artist
            
        Returns:
            dict: {description, imageUrl, genre, listeners} atau None jika gagal
        """
        if not self.apiKey or self.apiKey == "YOUR_LASTFM_API_KEY":
            print("[Artist] API Key belum diset")
            return None
        
        try:
            # Last.fm artist.getInfo endpoint
            url = self.baseUrl
            params = {
                "method": "artist.getinfo",
                "artist": artistName,
                "api_key": self.apiKey,
                "format": "json",
                "autocorrect": 1
            }
            
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            
            if "artist" not in data:
                print(f"[Artist] Tidak ada data untuk: {artistName}")
                return None
            
            artist = data["artist"]
            
            # Extract description (ambil English version)
            description = ""
            if "bio" in artist and "content" in artist["bio"]:
                bio = artist["bio"]["content"]
                # Remove HTML tags
                description = re.sub(r'<[^>]+>', '', bio)
                description = description.strip()
                # Limit length
                if len(description) > 500:
                    description = description[:500] + "..."
            
            # Extract image (ambil yang terbesar)
            imageUrl = ""
            if "image" in artist:
                for img in artist["image"]:
                    if img["size"] == "mega" or img["size"] == "extralarge":
                        imageUrl = img["#text"]
                        break
                if not imageUrl:
                    for img in artist["image"]:
                        if img["#text"]:
                            imageUrl = img["#text"]
                            break
            
            # Extract genre dari tags
            genre = ""
            if "tags" in artist and "tag" in artist["tags"]:
                tags = artist["tags"]["tag"]
                if tags and isinstance(tags, list):
                    genre = tags[0]["name"] if tags else ""
            
            # Extract listeners count
            listeners = 0
            if "stats" in artist and "listeners" in artist["stats"]:
                try:
                    listeners = int(artist["stats"]["listeners"])
                except:
                    pass
            
            return {
                "description": description,
                "imageUrl": imageUrl,
                "genre": genre,
                "listeners": listeners
            }
            
        except requests.exceptions.RequestException as e:
            print(f"[Artist] Request error: {e}")
            return None
        except json.JSONDecodeError as e:
            print(f"[Artist] JSON decode error: {e}")
            return None
        except Exception as e:
            print(f"[Artist] Error: {e}")
            return None
    
    def getArtistInfoNoKey(self, artistName):
        """
        Fallback method tanpa API key (menggunakan Wikipedia API)
        Wikipedia gratis dan tidak butuh API key
        
        Args:
            artistName: Nama artist
            
        Returns:
            dict: {description, imageUrl, genre} atau None jika gagal
        """
        # Rate limiting - wait if too many requests
        current_time = time.time()
        time_since_last_call = current_time - self.lastWikiCall
        if time_since_last_call < self.wikiRateLimit:
            time.sleep(self.wikiRateLimit - time_since_last_call)
        self.lastWikiCall = time.time()
        
        try:
            # Wikipedia API - search for artist
            search_url = "https://en.wikipedia.org/w/api.php"
            search_params = {
                "action": "query",
                "list": "search",
                "srsearch": f'"{artistName}" singer OR musician OR band',
                "format": "json",
                "utf8": "",
                "srlimit": 5  # Get more results for better matching
            }
            
            response = requests.get(search_url, params=search_params, timeout=10, headers={"User-Agent": "NexusMusicPlayer/1.0"})
            response.raise_for_status()
            data = response.json()
            
            if "query" not in data or "search" not in data["query"] or not data["query"]["search"]:
                return None
            
            # Find best matching result
            best_match = None
            best_score = 0
            
            for result in data["query"]["search"]:
                title = result["title"]
                snippet = result.get("snippet", "").lower()
                
                # Score based on relevance
                score = 0
                if artistName.lower() in title.lower():
                    score += 10
                if "singer" in snippet or "musician" in snippet or "band" in snippet:
                    score += 5
                if "song" not in snippet:  # Avoid song pages
                    score += 3
                
                if score > best_score:
                    best_score = score
                    best_match = title
            
            if not best_match:
                # Fallback to first result
                best_match = data["query"]["search"][0]["title"]
            
            page_title = best_match
            
            # Rate limiting before second call
            time.sleep(0.5)
            
            # Get page content with extract
            extract_params = {
                "action": "query",
                "prop": "extracts|pageimages",
                "titles": page_title,
                "exintro": 1,
                "explaintext": 1,
                "pithumbsize": 500,
                "format": "json",
                "utf8": ""
            }
            
            response = requests.get(search_url, params=extract_params, timeout=10, headers={"User-Agent": "NexusMusicPlayer/1.0"})
            response.raise_for_status()
            data = response.json()
            
            if "query" not in data or "pages" not in data["query"]:
                return None
            
            pages = data["query"]["pages"]
            page_id = list(pages.keys())[0]
            page = pages[page_id]
            
            # Extract description
            description = page.get("extract", "")
            if len(description) > 500:
                description = description[:500] + "..."
            
            # Extract image
            imageUrl = ""
            if "thumbnail" in page:
                imageUrl = page["thumbnail"].get("source", "")
            
            # Try to get genre from description (simple heuristic)
            genre = ""
            genre_keywords = ["rock", "pop", "hip hop", "jazz", "electronic", "classical", "metal", "indie", "r&b", "country", "folk"]
            for keyword in genre_keywords:
                if keyword.lower() in description.lower():
                    genre = keyword.capitalize()
                    break
            
            return {
                "description": description,
                "imageUrl": imageUrl,
                "genre": genre,
                "listeners": 0
            }
            
        except Exception as e:
            print(f"[Artist] Wikipedia error: {e}")
            return None


# * Cara pakai:
# 1. Dapatkan Last.fm API Key dari: https://www.last.fm/api/account/create (gratis)
#
# 2. Contoh penggunaan:
#    artistApi = ArtistAPI()
#    artistApi.setApiKey("YOUR_LASTFM_API_KEY")
#    result = artistApi.getArtistInfo("Ari Abdul")
#    if result:
#        print(f"Description: {result['description']}")
#        print(f"Image URL: {result['imageUrl']}")
#        print(f"Genre: {result['genre']}")
