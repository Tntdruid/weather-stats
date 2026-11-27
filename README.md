<p align="center"><img src="assets/logo.png" width="160" alt="Weather Stats logo"></p>

<h1 align="center">Weather Stats</h1>

<p align="center"><a href="https://github.com/Tntdruid/weather-stats/actions/workflows/ci.yaml"><img src="https://github.com/Tntdruid/weather-stats/actions/workflows/ci.yaml/badge.svg" alt="CI"></a></p>

🇬🇧 [English](#english) · 🇩🇰 [Dansk](#dansk)

---

## English

A Home Assistant add-on with weather statistics from your own sensors: a temperature sensor and a rain sensor. It is the weather sibling of [Jellyfin Music Stats](https://github.com/Tntdruid/jellyfin-music-stats). The add-on's own pages are in Danish.

- Current temperature with its trend, today's low and high, and today's rain
- Mean, highest and lowest temperature, rain, rain days, frost days, summer days and degree days, compared with the same period last year
- Temperature (min–max band and mean) and rain per day, week or month
- Records: hottest and coldest, wettest day, longest dry spell, most rain days, frost nights and summer days in a row
- Automatic insights, e.g. the season's first frost or how this month ranks against the same month in earlier years
- The day's rhythm: mean temperature per hour, and when the rain falls
- Calendar heatmap of temperature or rain
- Year by year: every month compared with your own average
- Day pages hour by hour, with the same date in earlier years
- Any extra sensors (humidity, pressure, wind, light, ...) with dew point, wind chill and estimated sunshine hours
- The year's weather: a yearly summary with the year's character and a stripe of every day's temperature
- Creates `sensor.weather_stats_*` (rain this month, days since rain, degree days, ...) for dashboards and automations
- Fires `weather_stats_record` events on new records, e.g. the warmest day of the year or the season's first frost
- Uses Home Assistant's long-term statistics, so years of history are there from the first start
- CSV export of daily values (opens directly in Danish Excel)

See [weather_stats/DOCS.md](weather_stats/DOCS.md) for details (in Danish).

### Installation in Home Assistant

1. Go to **Settings → Apps → App store → ⋮ → Repositories**.
2. Add `https://github.com/Tntdruid/weather-stats`.
3. Find **Weather Stats** in the store and install it.
4. Under **Configuration**, pick your temperature and rain sensors, then start the add-on.
5. Open **Vejrstatistik** in the sidebar.

### Local development with demo data

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt
curl -L -o weather_stats/app/static/echarts.min.js https://cdn.jsdelivr.net/npm/echarts@5.5.1/dist/echarts.min.js
.venv/Scripts/python dev/seed_demo.py
.venv/Scripts/python dev/run_demo.py
```

Then open http://localhost:8099. If you set `HA_URL` (e.g. `http://homeassistant.local:8123`) and `HA_TOKEN` (a long-lived access token) as environment variables, the local copy collects real data too.

Run the tests with `.venv/Scripts/python -m pytest tests`.

---

## Dansk

Home Assistant-add-on med vejrstatistik fra dine egne sensorer: en temperatursensor og en regnsensor. Det er vejr-søsteren til [Jellyfin Music Stats](https://github.com/Tntdruid/jellyfin-music-stats).

- Temperaturen lige nu med udvikling, dagens laveste og højeste og dagens nedbør
- Middel-, højeste og laveste temperatur, nedbør, regnvejrsdage, frostdage, sommerdage og graddage sammenlignet med samme periode sidste år
- Temperatur (min–maks-bånd og middel) og nedbør pr. dag, uge eller måned
- Rekorder: varmeste og koldeste, vådeste dag, længste tørre periode, flest regnvejrsdage, frostnætter og sommerdage i træk
- Automatiske indsigter, fx sæsonens første frost, eller hvordan måneden ligger i forhold til samme måned tidligere år
- Døgnets rytme: middeltemperatur pr. time, og hvornår regnen falder
- Kalender med temperatur eller nedbør
- År for år: hver måned sammenlignet med dit eget gennemsnit
- Dagssider time for time med samme dato i tidligere år
- Vilkårligt mange ekstra sensorer (fugt, tryk, vind, lys, ...) med dugpunkt, følt temperatur og et skøn over solskinstimer
- Årets vejr: en årsoversigt med årets "personlighed" og en stribe med hver dags temperatur
- Opretter `sensor.weather_stats_*` (nedbør denne måned, dage siden regn, graddage, ...) til dashboards og automationer
- Sender hændelsen `weather_stats_record` ved nye rekorder, fx årets varmeste dag eller sæsonens første frost
- Bruger Home Assistants langtidsstatistik, så flere års historik er med fra første start
- Eksport af dagsværdier til CSV (åbner direkte i dansk Excel)

Se [weather_stats/DOCS.md](weather_stats/DOCS.md) for detaljer.

### Installation i Home Assistant

1. Gå til **Indstillinger → Apps → Apps butik → ⋮ → Repositories**.
2. Tilføj `https://github.com/Tntdruid/weather-stats`.
3. Find **Weather Stats** i butikken og installér det.
4. Vælg dine temperatur- og regnsensorer under **Konfiguration**, og start add-on'et.
5. Åbn **Vejrstatistik** i sidemenuen.

### Lokal udvikling med demodata

Se kommandoerne under English ovenfor. Sæt `HA_URL` og `HA_TOKEN` (et langtids-adgangstoken), hvis den lokale udgave også skal hente rigtige data.
