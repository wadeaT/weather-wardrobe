# Weather Outfit Ideas

Enter a city and describe your style in a few words (for example *"black, casual, breathable"* or
*"business minimal"*). The app gets the city's current weather from **Open-Meteo**, uses an AI model
(**Google Gemini**, free tier, or **Claude**) to combine the weather with your style into an outfit
recommendation, and shows a scrollable feed of matching outfit photos from **Unsplash**.

The results are always clothing: the weather decides the kind of garments (coat, raincoat, breathable
summer pieces), and your words set the colour and style. "Orange" means orange clothes, not the fruit.

**Everything can run for free:** Open-Meteo needs no key, Unsplash and Gemini have free keys, and
without an AI key the app still works using simple weather rules and your style words.

## Two ways to use it

### Option 1: open the deployed site (no installation)

Open the Vercel URL for this project, e.g. `https://<your-project>.vercel.app`.

If the site is down or shows an error, use Option 2.

### Option 2: run it on your own computer

You need Python 3.10+ and an Unsplash access key (free). A Gemini key is optional but recommended
(also free). See [API keys](#api-keys) for how to get them.

Run these commands in PowerShell:

```powershell
git clone https://github.com/wadeaT/weather-wardrobe.git
cd weather-wardrobe
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy backend\.env.example backend\.env
```

Open `backend\.env` in a text editor, paste your keys over the `your_..._here` placeholders, and
save. Then start the server:

```powershell
uvicorn app:app --reload --port 8000
```

Open http://localhost:8000. The server reads `backend\.env` only when it starts, so restart it after
changing keys.

## API keys

| Key | Needed for | Cost | Where to get it |
|---|---|---|---|
| `UNSPLASH_ACCESS_KEY` | Photos (required) | Free | https://unsplash.com/developers → *New Application* → copy the **Access Key** |
| `GEMINI_API_KEY` | AI outfit recommendations (optional) | Free tier | https://aistudio.google.com/apikey → *Create API key* |
| `ANTHROPIC_API_KEY` | AI with Claude instead of Gemini (optional) | Paid | https://console.anthropic.com/ → *API Keys* |
| `UNSPLASH_APP_NAME` | Attribution links (optional) | — | Your Unsplash app's name |

Optional settings: `AI_PROVIDER` (`gemini` or `anthropic`), `GEMINI_MODEL` (default
`gemini-3.5-flash-lite`), `ANTHROPIC_MODEL` (default `claude-opus-5-5`). If `AI_PROVIDER` isn't set,
the app uses Gemini when its key is set, otherwise Claude, otherwise the keyword fallback.

Keys stay on the server: locally in `backend/.env` (git-ignored), on Vercel in the project's
environment variables. The browser only talks to this app's own `/api/...` endpoints, and no key
appears in any frontend file or API response.

## Deploying to Vercel

The repository is set up for Vercel's Python runtime:

- `app.py` (repo root) is the entrypoint Vercel looks for. It loads the FastAPI app from `backend/`.
- `requirements.txt` (repo root) lists the runtime dependencies Vercel installs.
- `public/` holds the frontend. Vercel serves it from its CDN, and the FastAPI function handles
  `/api/...`. Locally, the same FastAPI app serves `public/` itself.

Steps:

1. In Vercel, *Add New → Project* and import the GitHub repository. Leave **Root Directory** as the
   repository root (empty) and let Vercel detect the framework.
2. In *Settings → Environment Variables*, add `UNSPLASH_ACCESS_KEY` and `GEMINI_API_KEY` (and
   optionally `UNSPLASH_APP_NAME`). The local `.env` file is not uploaded, so this step is required.
3. Redeploy (*Deployments → ⋯ → Redeploy*). Environment variable changes only apply to new
   deployments.

If something fails, open *Deployments → your deployment → Logs* in Vercel. Python errors from the
function show up there.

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

**If the AI step fails** (no key, network error, rate limit, refusal, or malformed output), the server
builds the query from simple weather rules (for example 24°C or more → "summer", rain likely →
"raincoat", below 10°C → "coat") plus your first few style words, and the page tells you it's
using keywords instead. Weather and photos keep working.

## Project layout

```
app.py               Vercel entrypoint (re-exports the FastAPI app from backend/)
requirements.txt     Runtime dependencies (used by Vercel and locally)
requirements-dev.txt Adds pytest for running the tests
public/              Frontend: plain HTML, CSS, vanilla JS (no frameworks)
  index.html
  styles.css
  app.js
backend/             FastAPI server
  main.py            /api/interpret and /api/images (and serves public/ locally)
  interpret.py       AI call (Gemini or Claude), response validation, keyword fallback
  test_main.py       Unsplash proxy tests (Unsplash mocked)
  test_interpret.py  AI interpretation tests (Gemini and Claude mocked)
  .env.example       Template for your API keys
```

## Run the tests

```powershell
python -m pytest backend -q
```

The tests mock Gemini, Claude and Unsplash, so they need no keys or network.

## API usage and attribution

- **Open-Meteo**: geocoding (`geocoding-api.open-meteo.com/v1/search`) and current weather
  (`api.open-meteo.com/v1/forecast`). Free for non-commercial use, no key. The footer credits
  "Weather data by Open-Meteo.com" under CC BY 4.0, as Open-Meteo asks.
- **Unsplash**: search via `/search/photos`, called only from the server.
  - Images are hotlinked from the returned `urls` (no re-hosting).
  - Every card credits the photographer and Unsplash, with links that carry
    `utm_source=<your app name>&utm_medium=referral`. Set `UNSPLASH_APP_NAME` to your Unsplash
    app's name.
  - Demo apps are limited to 50 requests/hour. When the limit is hit, the app says so.
- **Gemini**: one short request per search, with JSON-schema output and minimal thinking. On the
  free tier, Google may use your prompts (the style description, city and weather details) to
  improve its products, and requests are rate-limited per day. When the limit is hit, the app
  falls back to keywords.
- **Claude**: one short request per search, with low effort and structured JSON output. A
  server-side fallback model is enabled in case a request is declined.

## Error handling

- Both fields are required. Messages appear under each field.
- Unknown city → "We couldn't find a city called …".
- AI failure → keyword fallback with a visible notice.
- Weather and photo failures are reported separately, so one failing doesn't hide the other.
- The photo feed has loading, empty, end-of-feed, and Retry states.
