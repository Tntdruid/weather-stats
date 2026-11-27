# Changelog

🇬🇧 English first, 🇩🇰 dansk nedenunder i hver version.

## 0.2.0

🇬🇧
- More sensors: list humidity, pressure, wind, light and any other sensors under `extra_sensors`. Each gets a card with mean, highest and lowest; humidity also gives the dew point, wind the wind chill, and light an estimate of sunshine hours
- Sensors in Home Assistant: `sensor.weather_stats_*` with rain in the last 24 hours, 7 days, this month and this year, days since rain, degree days, the year's highest and lowest and more, for dashboards and automations
- Events on records: `weather_stats_record` when the year's or all-time warmest, coldest or wettest day is set, or the season's first frost, so you can send a notification
- The year's weather: a yearly summary with the year's character, a stripe of every day's temperature, the warmest and coldest day and month, the longest dry spell, first and last frost and the year in numbers

🇩🇰
- Flere sensorer: tilføj luftfugtighed, lufttryk, vind, lys og andre sensorer under `extra_sensors`. Hver får et kort med middel, højeste og laveste; fugt giver også dugpunkt, vind giver følt temperatur, og lys giver et skøn over solskinstimer
- Sensorer i Home Assistant: `sensor.weather_stats_*` med nedbør det seneste døgn, de seneste 7 dage, denne måned og i år, dage siden regn, graddage, årets højeste og laveste m.m. til dashboards og automationer
- Hændelser ved rekorder: `weather_stats_record`, når årets eller målingernes varmeste, koldeste eller vådeste dag sættes, eller ved sæsonens første frost, så du kan sende en notifikation
- Årets vejr: en årsoversigt med årets "personlighed", en stribe med hver dags temperatur, varmeste og koldeste dag og måned, længste tørre periode, første og sidste frost og året i tal

## 0.1.1

🇬🇧
- Every Home Assistant user can now open Vejrstatistik in the sidebar, not just administrators

🇩🇰
- Alle Home Assistant-brugere kan nu åbne Vejrstatistik i sidemenuen, ikke kun administratorer

## 0.1.0

🇬🇧
- First version: weather statistics from your own temperature and rain sensors in Home Assistant
- Fetches Home Assistant's long-term statistics and recorder history, so the history from before the add-on is included, and then follows the sensors live
- Overview with current values, key figures compared with last year, temperature and rain over time, insights, records, the day's rhythm and a calendar
- Year by year: monthly mean temperature and rain per year compared with your own average, plus tables of years and months
- Day pages hour by hour, with the same date in earlier years
- CSV export of daily values (opens directly in Danish Excel)
- Logo and icon in the add-on store

🇩🇰
- Første version: vejrstatistik fra dine egne temperatur- og regnsensorer i Home Assistant
- Henter Home Assistants langtidsstatistik og recorder-historik, så historikken fra før add-on'et kommer med, og følger derefter sensorerne live
- Oversigt med nu-værdier, nøgletal sammenlignet med sidste år, temperatur og nedbør over tid, indsigter, rekorder, døgnets rytme og en kalender
- År for år: middeltemperatur og nedbør pr. måned for hvert år sammenlignet med dit eget gennemsnit samt tabeller over år og måneder
- Dagssider time for time med samme dato i tidligere år
- Eksport af dagsværdier til CSV (åbner direkte i dansk Excel)
- Logo og ikon i add-on-butikken
