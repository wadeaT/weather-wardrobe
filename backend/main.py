"""Minimal backend: AI outfit interpretation and an Unsplash proxy, so API keys stay server-side.

Weather and geocoding (Open-Meteo) need no key, so the browser calls them directly.
The same app also serves the frontend from static/, locally and on Vercel.
"""

import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).parent / ".env")

from interpret import ensure_outfit, env_key, interpret  # noqa: E402  (needs env loaded first)

UNSPLASH_API_URL = os.getenv("UNSPLASH_API_URL", "https://api.unsplash.com")
APP_NAME = os.getenv("UNSPLASH_APP_NAME", "city_weather_feed")  # used for utm attribution links
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Weather Outfit Ideas")


@app.middleware("http")
async def no_stale_frontend(request: Request, call_next):
    """Make browsers re-check frontend files on every load, so code updates show up immediately."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def utm(url: str) -> str:
    """Unsplash guidelines require utm params on links back to Unsplash."""
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}utm_source={APP_NAME}&utm_medium=referral"


def to_card(photo: dict) -> dict:
    user = photo.get("user") or {}
    return {
        "id": photo["id"],
        "title": photo.get("description") or photo.get("alt_description") or "Untitled photo",
        "description": photo.get("alt_description") or "",
        "image": photo["urls"]["regular"],  # hotlinked, as Unsplash requires
        "thumb": photo["urls"]["small"],
        "color": photo.get("color") or "#ccc",
        "width": photo.get("width"),
        "height": photo.get("height"),
        "photoUrl": utm(photo["links"]["html"]),
        "photographer": user.get("name") or "Unknown",
        "photographerUrl": utm((user.get("links") or {}).get("html", "https://unsplash.com")),
    }


class Weather(BaseModel):
    temperature: float | None = None
    feels_like: float | None = None
    precipitation_probability: float | None = None
    wind_speed: float | None = None
    condition: str | None = Field(default=None, max_length=60)


class InterpretRequest(BaseModel):
    description: str = Field(max_length=500)
    city: str | None = Field(default=None, max_length=100)
    weather: Weather | None = None


@app.post("/api/interpret")
async def interpret_description(body: InterpretRequest):
    """Free-text visual description -> {search_query, summary, source}. Falls back if the AI fails."""
    description = " ".join(body.description.split())
    if len(description) < 3:
        raise HTTPException(400, "Please describe the images you want (at least 3 characters).")
    weather = body.weather.model_dump(exclude_none=True) if body.weather else None
    return await interpret(description, body.city, weather or None)


async def search_unsplash(client: httpx.AsyncClient, key: str, query: str, page: int) -> dict:
    params = {"query": query, "per_page": 12, "page": page, "content_filter": "high"}
    headers = {"Authorization": f"Client-ID {key}", "Accept-Version": "v1"}
    try:
        res = await client.get(f"{UNSPLASH_API_URL}/search/photos", params=params, headers=headers)
    except httpx.HTTPError:
        raise HTTPException(502, "Could not reach Unsplash. Try again later.")

    if res.status_code == 401:
        raise HTTPException(502, "Unsplash rejected the access key.")
    if res.status_code == 403:
        raise HTTPException(503, "Unsplash rate limit reached. Try again later.")
    if res.status_code != 200:
        raise HTTPException(502, f"Unsplash error ({res.status_code}).")
    return res.json()


@app.get("/api/images")
async def images(
    query: str = Query(..., min_length=2, max_length=200),
    page: int = Query(1, ge=1, le=50),
):
    query = " ".join(query.split())
    if len(query) < 2:
        raise HTTPException(400, "Search query is empty.")
    query = ensure_outfit(query.lower())  # this app only searches for clothing

    key = env_key("UNSPLASH_ACCESS_KEY")
    if not key:
        raise HTTPException(500, "Server is missing UNSPLASH_ACCESS_KEY. See README.")

    # Unsplash matches every word, so a long query can return nothing. On the first page, retry with
    # shorter versions (queries list the most important words first) before giving up.
    words = query.split()
    attempts = [query]
    if page == 1:
        for n in (4, 3, 2):
            shorter = ensure_outfit(" ".join(words[:n]))  # keep a clothing word when trimming
            if n < len(words) and shorter not in attempts:
                attempts.append(shorter)

    async with httpx.AsyncClient(timeout=10) as client:
        for used_query in attempts:
            data = await search_unsplash(client, key, used_query, page)
            if data.get("total", 0) > 0:
                break
        else:
            used_query = query  # nothing found at all: report the original query

    return {
        "query": used_query,
        "total": data.get("total", 0),
        "totalPages": data.get("total_pages", 0),
        "page": page,
        "results": [to_card(p) for p in data.get("results", [])],
    }


# Serve the frontend from the same origin (mounted last so /api routes win). This is done by FastAPI
# rather than Vercel's public/ CDN folder, which this project's deployment did not serve.
# vercel.json adds static/ to the function bundle; the check keeps the API up if it's ever missing.
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    print(f"Frontend folder not found at {FRONTEND_DIR}; serving the API only.")


@app.get("/api/_bundle")  # TEMPORARY: shows which folders Vercel bundled (no env or secrets)
async def _bundle():
    here = Path(__file__).resolve()
    def ls(p):
        try: return sorted(x.name for x in p.iterdir())[:60]
        except Exception as e: return str(e)
    return {"file": str(here), "cwd": os.getcwd(), "backend": ls(here.parent),
            "root": ls(here.parent.parent), "cwd_ls": ls(Path.cwd())}
