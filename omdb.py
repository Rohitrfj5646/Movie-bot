"""
omdb.py — OMDB API wrapper
Free API key: https://www.omdbapi.com/apikey.aspx  (1000 req/day free)
"""

import os, httpx

OMDB_KEY = os.getenv("OMDB_API_KEY", "")
BASE     = "http://www.omdbapi.com/"

async def search_movies(title: str) -> list[dict]:
    """Search by title → list of {imdb_id, title, year, poster_url}"""
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(BASE, params={"s": title, "type": "movie", "apikey": OMDB_KEY})
    data = r.json()
    if data.get("Response") != "True":
        return []
    results = []
    for m in data.get("Search", [])[:8]:          # max 8 results
        results.append({
            "imdb_id":   m.get("imdbID", ""),
            "title":     m.get("Title", ""),
            "year":      m.get("Year", ""),
            "poster_url": m.get("Poster", "N/A"),
        })
    return results

async def get_movie_detail(imdb_id: str) -> dict | None:
    """Get full details by IMDb ID."""
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(BASE, params={"i": imdb_id, "plot": "full", "apikey": OMDB_KEY})
    data = r.json()
    if data.get("Response") != "True":
        return None
    return {
        "imdb_id":     data.get("imdbID", ""),
        "title":       data.get("Title", ""),
        "year":        data.get("Year", ""),
        "genre":       data.get("Genre", "N/A"),
        "language":    data.get("Language", "N/A"),
        "runtime":     data.get("Runtime", "N/A"),
        "imdb_rating": data.get("imdbRating", "N/A"),
        "director":    data.get("Director", "N/A"),
        "cast":        data.get("Actors", "N/A"),
        "plot":        data.get("Plot", "N/A"),
        "poster_url":  data.get("Poster", "N/A"),
        "release_date": data.get("Released", data.get("Year", "N/A")),
        "links":       {},   # tumhare website links baad mein add honge
    }
