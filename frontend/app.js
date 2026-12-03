// City Weather & Images — vanilla JS frontend.
// Open-Meteo (no key) is called directly. The AI interpretation (/api/interpret) and
// Unsplash (/api/images) go through our backend so their keys stay on the server.

const GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search";
const FORECAST_URL = "https://api.open-meteo.com/v1/forecast";

const els = {
  form: document.getElementById("search-form"),
  city: document.getElementById("city"),
  style: document.getElementById("style"),
  cityError: document.getElementById("city-error"),
  styleError: document.getElementById("style-error"),
  styleCount: document.getElementById("style-count"),
  interpretation: document.getElementById("interpretation"),
  submit: document.getElementById("submit"),
  weather: document.getElementById("weather"),
  feedTitle: document.getElementById("feed-title"),
  feed: document.getElementById("feed"),
  feedStatus: document.getElementById("feed-status"),
  loadMore: document.getElementById("load-more"),
};

// Current image query, used by "Load more".
const feedState = { query: "", page: 0, totalPages: 0, loading: false };

// ---------- helpers ----------

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  for (const child of [].concat(children)) node.append(child);
  return node;
}

function setStatus(container, className, text) {
  container.replaceChildren(el("p", { class: className, text }));
}

async function getJSON(url, options) {
  let res;
  try {
    res = await fetch(url, options);
  } catch {
    throw new Error("Network error. Check your connection and try again.");
  }
  let body = null;
  try { body = await res.json(); } catch { /* non-JSON body */ }
  if (!res.ok) {
    const msg = body && (body.detail || body.reason);
    throw new Error(typeof msg === "string" ? msg : `Request failed (${res.status}).`);
  }
  return body;
}

// WMO weather codes → short text (https://open-meteo.com/en/docs)
const WEATHER_CODES = {
  0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
  45: "Fog", 48: "Rime fog", 51: "Light drizzle", 53: "Drizzle", 55: "Dense drizzle",
  56: "Freezing drizzle", 57: "Freezing drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
  66: "Freezing rain", 67: "Freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow",
  77: "Snow grains", 80: "Rain showers", 81: "Rain showers", 82: "Violent rain showers",
  85: "Snow showers", 86: "Heavy snow showers", 95: "Thunderstorm",
  96: "Thunderstorm with hail", 99: "Thunderstorm with hail",
};

// ---------- validation ----------

function validate() {
  const city = els.city.value.trim();
  const style = els.style.value.trim();
  let ok = true;

  if (!city) {
    showFieldError(els.city, els.cityError, "Please enter a city.");
    ok = false;
  } else if (city.length < 2) {
    showFieldError(els.city, els.cityError, "City name must be at least 2 characters.");
    ok = false;
  } else {
    showFieldError(els.city, els.cityError, "");
  }

  if (!style) {
    showFieldError(els.style, els.styleError, "Please describe your style (e.g. black, casual, breathable).");
    ok = false;
  } else if (style.length < 3) {
    showFieldError(els.style, els.styleError, "Please add a little more detail (at least 3 characters).");
    ok = false;
  } else {
    showFieldError(els.style, els.styleError, "");
  }

  return ok ? { city, style } : null;
}

function showFieldError(input, errorEl, message) {
  errorEl.textContent = message;
  input.setAttribute("aria-invalid", message ? "true" : "false");
}

// Clear a field's error as soon as the user fixes it.
els.city.addEventListener("input", () => els.city.value.trim() && showFieldError(els.city, els.cityError, ""));
els.style.addEventListener("input", () => {
  els.styleCount.textContent = els.style.value.length;
  if (els.style.value.trim()) showFieldError(els.style, els.styleError, "");
});

// ---------- weather ----------

async function findCity(name) {
  const url = `${GEOCODE_URL}?${new URLSearchParams({ name, count: 1, language: "en", format: "json" })}`;
  const data = await getJSON(url);
  if (!data || !data.results || data.results.length === 0) {
    throw new Error(`We couldn't find a city called "${name}". Check the spelling and try again.`);
  }
  return data.results[0];
}

async function getWeather(place) {
  const params = new URLSearchParams({
    latitude: place.latitude,
    longitude: place.longitude,
    current: "temperature_2m,apparent_temperature,precipitation_probability,wind_speed_10m,weather_code",
    timezone: "auto",
  });
  const data = await getJSON(`${FORECAST_URL}?${params}`);
  if (!data || !data.current) throw new Error("Weather data is unavailable for this location.");
  return data;
}

// Weather details sent to the server so the AI can pick weather-appropriate clothing.
function weatherContext(data) {
  const c = data.current;
  return {
    temperature: c.temperature_2m,
    feels_like: c.apparent_temperature,
    precipitation_probability: c.precipitation_probability ?? 0,
    wind_speed: c.wind_speed_10m,
    condition: WEATHER_CODES[c.weather_code] || "Unknown",
  };
}

function renderWeather(place, data) {
  const c = data.current;
  const u = data.current_units;
  const region = [place.admin1, place.country].filter(Boolean).join(", ");
  const stat = (label, value, unit) =>
    el("div", { class: "stat" }, [el("dt", { text: label }), el("dd", { text: `${Math.round(value)}${unit}` })]);

  els.weather.replaceChildren(
    el("h2", { text: place.name }),
    el("p", { class: "place", text: region }),
    el("dl", { class: "stats" }, [
      stat("Temperature", c.temperature_2m, u.temperature_2m),
      stat("Feels like", c.apparent_temperature, u.apparent_temperature),
      stat("Precipitation chance", c.precipitation_probability ?? 0, u.precipitation_probability),
      stat("Wind speed", c.wind_speed_10m, ` ${u.wind_speed_10m}`),
    ]),
    el("p", { class: "condition", text: `${WEATHER_CODES[c.weather_code] || "Current conditions"} · updated ${c.time.replace("T", " ")} local time` }),
  );
}

// ---------- AI interpretation ----------

async function interpretDescription(description, city, weather) {
  return getJSON("/api/interpret", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ description, city, weather }),
  });
}

function renderInterpretation(result) {
  const children = [
    el("p", { text: result.summary }),
    el("p", { class: "query" }, ["Searching Unsplash for: ", el("code", { text: result.search_query })]),
  ];
  if (result.source !== "ai") {
    children.push(el("p", { class: "notice", text: `${result.notice || "AI unavailable."} Using keywords from your description instead.` }));
  }
  els.interpretation.replaceChildren(...children);
  els.interpretation.hidden = false;
}

// ---------- images ----------

function renderCard(photo) {
  const img = el("img", {
    src: photo.image,
    alt: photo.description || photo.title,
    loading: "lazy",
    style: `background:${photo.color}; aspect-ratio:${photo.width} / ${photo.height}`,
  });
  const credit = el("p", { class: "credit" }, [
    "Photo by ",
    el("a", { href: photo.photographerUrl, target: "_blank", rel: "noopener", text: photo.photographer }),
    " on ",
    el("a", { href: photo.photoUrl, target: "_blank", rel: "noopener", text: "Unsplash" }),
  ]);
  const body = el("div", { class: "card-body" }, [
    el("h3", { text: photo.title }),
    photo.description && photo.description !== photo.title ? el("p", { text: photo.description }) : "",
    credit,
  ]);
  return el("article", { class: "card" }, [img, body]);
}

async function loadImages() {
  if (feedState.loading) return;
  feedState.loading = true;
  feedState.page += 1;
  els.loadMore.hidden = true;
  els.feedStatus.replaceChildren(el("p", { class: "loading", text: "Loading outfit ideas…" }));

  try {
    const params = new URLSearchParams({ query: feedState.query, page: feedState.page });
    const data = await getJSON(`/api/images?${params}`);
    feedState.totalPages = data.totalPages;
    if (data.query && data.query !== feedState.query) {
      // The server broadened the query to find results; keep using it for later pages.
      feedState.query = data.query;
      els.interpretation.append(el("p", { class: "query", text: `No exact matches, so the search was broadened to: ${data.query}` }));
    }

    if (data.results.length === 0 && feedState.page === 1) {
      setStatus(els.feedStatus, "empty", "No outfit photos matched. Try different or simpler style words.");
      return;
    }
    els.feed.append(...data.results.map(renderCard));
    if (feedState.page < feedState.totalPages) {
      els.feedStatus.replaceChildren();
      els.loadMore.hidden = false;
    } else {
      setStatus(els.feedStatus, "empty", "You've reached the end of the feed.");
    }
  } catch (err) {
    feedState.page -= 1; // allow retry of the same page
    setStatus(els.feedStatus, "error", `Couldn't load outfit photos: ${err.message}`);
    els.loadMore.textContent = "Retry";
    els.loadMore.hidden = false;
  } finally {
    feedState.loading = false;
  }
}

els.loadMore.addEventListener("click", () => {
  els.loadMore.textContent = "Load more";
  loadImages();
});

// ---------- submit ----------

els.form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = validate();
  if (!input) return;

  els.submit.disabled = true;
  els.weather.replaceChildren(el("p", { class: "loading", text: "Loading weather…" }));
  els.feed.replaceChildren();
  els.feedStatus.replaceChildren();
  els.loadMore.hidden = true;
  els.feedTitle.hidden = true;
  els.interpretation.hidden = true;

  let place;
  try {
    place = await findCity(input.city);
  } catch (err) {
    setStatus(els.weather, "error", err.message);
    els.submit.disabled = false;
    return;
  }

  try {
    els.feedTitle.textContent = `Outfit ideas for ${place.name}`;
    els.feedTitle.hidden = false;
    els.feedStatus.replaceChildren(el("p", { class: "loading", text: "Matching outfits to the weather and your style…" }));

    // Weather first (it's fast), so the AI can use the current conditions as optional context.
    let weather = null;
    try {
      const data = await getWeather(place);
      renderWeather(place, data);
      weather = weatherContext(data);
    } catch (err) {
      setStatus(els.weather, "error", `Couldn't load weather: ${err.message}`);
    }

    let result;
    try {
      result = await interpretDescription(input.style, place.name, weather);
    } catch {
      // Server unreachable or rejected the request: still search using the user's own words.
      const query = input.style.replace(/[^\p{L}\p{N}\s-]/gu, " ").split(/\s+/).filter(Boolean).slice(0, 3).join(" ");
      result = { search_query: `${query} outfit`, summary: `Outfit ideas for “${query}”.`, source: "fallback",
                 notice: "AI interpretation is unavailable." };
    }
    renderInterpretation(result);
    Object.assign(feedState, { query: result.search_query, page: 0, totalPages: 0 });
    await loadImages();
  } finally {
    els.submit.disabled = false;
  }
});
