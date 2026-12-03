# Weather Outfit Ideas

Enter a city and describe your style in a few words (for example *"black, casual, breathable"* or
*"business minimal"*). The app gets the city's current weather from **Open-Meteo**, uses an AI model
(**Google Gemini**, free tier, or **Claude**) to combine the weather with your style into an outfit
recommendation, and shows a scrollable feed of matching outfit photos from **Unsplash**.

The results are always clothing: the weather decides the kind of garments (coat, raincoat, breathable
summer pieces), and your words set the colour and style. "Orange" means orange clothes, not the fruit.

**Everything can run for free:** Open-Meteo needs no key, Unsplash and Gemini have free keys, and
without any AI key the app still works using keywords from your description.

```
frontend/            Plain HTML, CSS, vanilla JS (no frameworks)
  index.html
  styles.css
  app.js
backend/             Small FastAPI server
  main.py            Serves frontend/, /api/interpret and /api/images
  interpret.py       AI call (Gemini or Claude), response validation, keyword fallback
  test_main.py       Unsplash proxy tests (Unsplash mocked)
  test_interpret.py  AI interpretation tests (Gemini and Claude mocked)
  .env.example       Template for your API keys
```

## How it works

1. The browser looks up the city and its current weather directly from Open-Meteo (no key needed).
2. The browser sends your style description, the city name and the weather details (temperature,
   feels-like, chance of rain, wind, conditions) to `POST /api/interpret`.
3. The server asks the AI model for structured JSON with two fields:
   - `search_query`: 3–5 English words for Unsplash, e.g. `orange linen summer outfit`
   - `summary`: a short outfit recommendation that names the weather and your preferences

   The model picks weather-appropriate garments from the feels-like temperature, chance of rain
   and wind, and reads every word of your description as a clothing preference. The response is
   checked against a schema and cleaned before it's used.
4. The browser shows the recommendation and the exact query above the feed, then loads photos from
   `GET /api/images?query=…`, which the server forwards to Unsplash.

Every query sent to Unsplash contains a clothing word (the server adds "outfit" if it's missing). If
a query finds nothing, the server retries with fewer words, keeping a clothing word.

   Which AI is used: set `AI_PROVIDER=gemini` or `AI_PROVIDER=anthropic` in `.env`. If you leave it
   unset, the server uses Gemini when `GEMINI_API_KEY` is set, otherwise Claude when
   `ANTHROPIC_API_KEY` is set, otherwise the keyword fallback. Default models:
   `gemini-3.5-flash-lite` (free tier) and `claude-opus-5-5`; override with `GEMINI_MODEL` /
   `ANTHROPIC_MODEL`.
4. The browser shows the summary and the exact query above the feed, then loads photos from
   `GET /api/images?query=…`, which the server forwards to Unsplash.

**If the AI step fails** (no key, network error, rate limit, refusal, or malformed output), the server
builds the query from simple weather rules (for example 24°C or more → "summer", rain likely →
"raincoat", below 10°C → "coat") plus your first few style words, and the page tells you it's
using keywords instead. Weather and photos keep working.

## Keeping keys secret

All keys live only in `backend/.env`, which is git-ignored. The browser talks to our own server,
and the server adds the Unsplash, Gemini or Anthropic key when it calls those services. No key
appears in any frontend file or API response. Placeholder values from `.env.example` are treated
as "not set".

## Run it locally

Requirements: Python 3.10+, plus:
- **Unsplash access key (required for photos, free):** https://unsplash.com/developers → *New Application* → copy the **Access Key**
- **Gemini API key (optional, free tier):** https://aistudio.google.com/apikey → *Create API key*
- Or an Anthropic API key (optional, paid): https://console.anthropic.com/ → *API Keys*

Run these commands in PowerShell from the project folder:

```powershell
cd backend
python -m venv .venv                       # skip if .venv already exists
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env                     # then edit .env and paste your keys
uvicorn main:app --reload --port 8000
```

Open http://localhost:8000.

## Run the tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

The tests mock Gemini, Claude and Unsplash, so they need no keys or network.

## API usage and attribution

- **Open-Meteo**: geocoding (`geocoding-api.open-meteo.com/v1/search`) and current weather
  (`api.open-meteo.com/v1/forecast`). Free for non-commercial use, no key. The footer credits
  "Weather data by Open-Meteo.com" under CC BY 4.0, as Open-Meteo asks.
- **Unsplash**: search via `/search/photos`, called only from the server.
  - Images are hotlinked from the returned `urls` (no re-hosting).
  - Every card credits the photographer and Unsplash, with links that carry
    `utm_source=<your app name>&utm_medium=referral`. Set `UNSPLASH_APP_NAME` in `.env` to your
    Unsplash app's name.
  - Demo apps are limited to 50 requests/hour. When the limit is hit, the app says so.
- **Gemini**: one short request per search, with JSON-schema output and minimal thinking. On the
  free tier, Google may use your prompts (the description, city and weather line) to improve its
  products, and requests are rate-limited per day. When the limit is hit, the app falls back to
  keywords.
- **Claude**: one short request per search, with low effort and structured JSON output. A
  server-side fallback model is enabled in case a request is declined.

## Error handling

- Both fields are required. Messages appear under each field.
- Unknown city → "We couldn't find a city called …".
- AI failure → keyword fallback with a visible notice.
- Weather and photo failures are reported separately, so one failing doesn't hide the other.
- The photo feed has loading, empty, end-of-feed, and Retry states.
