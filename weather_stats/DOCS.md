# Weather Stats

Add-on'et laver vejrstatistik ud fra dine egne sensorer i Home Assistant: en temperatursensor og en regnsensor.

## Opsætning

1. Vælg dine sensorer under add-on'ets **Konfiguration** (standard er `sensor.ude_ude_temperatur` og `sensor.regn_idag_stampe`).
2. Start add-on'et.
3. Åbn **Vejrstatistik** i sidemenuen.

Add-on'et taler direkte med Home Assistant, så der skal ikke oprettes nogen adgangsnøgle.

Prikken ved titlen viser forbindelsen: grøn betyder forbundet, rød betyder fejl (hold musen over den for at se detaljer), og grå betyder, at der ikke er nogen forbindelse sat op.

## Historik fra før add-on'et

Første gang add-on'et starter, henter det det, Home Assistant allerede har gemt:

- **Langtidsstatistik:** Middel, minimum og maksimum pr. time, så langt tilbage som Home Assistant har registreret sensoren. Det kræver, at sensoren har en `state_class` (det har de fleste temperatur- og regnsensorer). Ellers skriver loggen en advarsel.
- **Rå historik:** De enkelte målinger fra recorderen, normalt de seneste 10 dage.

Derefter følger add-on'et sensorerne live og henter ny langtidsstatistik én gang i timen. Hvis forbindelsen afbrydes, eller add-on'et har været stoppet, henter det det manglende ved næste start.

## Indstillinger

| Indstilling | Betydning |
|---|---|
| `temperature_entity` | Sensoren med udetemperaturen. |
| `rain_entity` | Sensoren med nedbør i mm. |
| `rain_day_mm` | Hvor meget regn der skal falde på en dag, før den tæller som regnvejrsdag. DMI bruger 1 mm. |
| `heating_base` | Graddage tælles for hver grad, døgnets middeltemperatur ligger under denne grænse. I Danmark bruges 17 °C. |
| `extra_sensors` | Valgfri. Flere vejrsensorer, én pr. linje, fx luftfugtighed, lufttryk, vind og lys. Se [Flere sensorer](#flere-sensorer). |
| `publish_sensors` | Opretter `sensor.weather_stats_*` i Home Assistant. Se [Sensorer i Home Assistant](#sensorer-i-home-assistant). |
| `fire_events` | Sender hændelsen `weather_stats_record` ved rekorder. Se [Hændelser ved rekorder](#hændelser-ved-rekorder). |

## Flere sensorer

Under `extra_sensors` kan du tilføje alle de vejrsensorer, du har, fx:

```yaml
- sensor.ude_fugtighed
- sensor.lufttryk
- sensor.vindhastighed
- sensor.lys_ude
```

Hver sensor får sit eget kort på Oversigten med middel, højeste og laveste i perioden. Add-on'et finder selv ud af, hvad sensoren måler, ud fra dens `device_class` i Home Assistant eller dens enhed. Nogle sensorer giver også ekstra kort:

| Sensor | Giver også |
|---|---|
| Luftfugtighed (%) | **Dugpunkt**, regnet ud fra temperatur og luftfugtighed |
| Vind (m/s, km/h, mph eller knob) | **Følt temperatur**: vindens afkøling, når det er 10° eller koldere og blæser |
| Lys (lx) eller solindstråling (W/m²) | **Solskinstimer (skøn)**: timer med mere end ca. 20.000 lx eller 120 W/m² |

Solskinstimerne er et skøn. Officielt måles solskin som direkte sollys over 120 W/m², og det kan én lyssensor ikke helt skelne fra et lyst, overskyet vejr.

Historikken hentes på samme måde som for temperatur og regn, så en ny sensor kommer med bagud i tid, hvis Home Assistant har langtidsstatistik for den.

## Sensorer i Home Assistant

Med `publish_sensors` opretter add-on'et disse sensorer, som du kan bruge på dashboards og i automationer:

| Sensor | Indhold |
|---|---|
| `sensor.weather_stats_rain_24h` | Nedbør de seneste 24 timer |
| `sensor.weather_stats_rain_7d` | Nedbør de seneste 7 dage |
| `sensor.weather_stats_rain_month` | Nedbør denne måned (attribut: samme periode sidste år) |
| `sensor.weather_stats_rain_year` | Nedbør i år (attribut: samme periode sidste år) |
| `sensor.weather_stats_days_since_rain` | Dage siden sidste regnvejrsdag |
| `sensor.weather_stats_temp_mean_today` | Døgnets middeltemperatur indtil nu |
| `sensor.weather_stats_temp_deviation_month` | Månedens middeltemperatur indtil nu minus samme dage i tidligere år |
| `sensor.weather_stats_degree_days_month` | Graddage denne måned |
| `sensor.weather_stats_degree_days_year` | Graddage i år |
| `sensor.weather_stats_temp_max_year` | Årets højeste temperatur (attribut: dato) |
| `sensor.weather_stats_temp_min_year` | Årets laveste temperatur (attribut: dato) |
| `sensor.weather_stats_frost_nights_season` | Frostnætter siden 1. juli |

Sensorerne opdateres hvert 5. minut. Home Assistant glemmer dem, når den genstarter, men de kommer igen inden for få minutter. De har ikke noget unikt id, så de kan ikke omdøbes i brugerfladen.

Eksempel: Vand ikke haven, hvis det har regnet mindst 5 mm det seneste døgn:

```yaml
condition:
  - condition: numeric_state
    entity_id: sensor.weather_stats_rain_24h
    below: 5
```

## Hændelser ved rekorder

Med `fire_events` sender add-on'et hændelsen `weather_stats_record`, når der sættes en rekord:

| `kind` | Hvornår |
|---|---|
| `year_warmest` / `alltime_warmest` | Årets / målingernes højeste temperatur |
| `year_coldest` / `alltime_coldest` | Årets / målingernes laveste temperatur |
| `year_wettest` / `alltime_wettest` | Årets / målingernes vådeste dag (mindst 5 mm) |
| `first_frost` | Sæsonens første frost (efter 1. juli) |

Årsrekorder kræver mindst 30 dages målinger tidligere på året, og rekorder for alle målinger kræver mindst et år. Hver slags sendes højst én gang om dagen. Hvis temperaturen stiger yderligere senere samme dag, kommer der ikke en ny hændelse.

Hændelsen indeholder `kind`, `value`, `unit`, `date`, `previous` (den gamle rekord) og en færdig dansk `text`. Eksempel på en automation:

```yaml
triggers:
  - trigger: event
    event_type: weather_stats_record
actions:
  - action: notify.mobile_app_din_telefon
    data:
      title: Vejrrekord
      message: "{{ trigger.event.data.text }}"
```

## Sådan regnes nedbøren ud

Add-on'et tæller, hvor meget regnsensoren **stiger**. Hvis den falder, er den blevet nulstillet (fx en "regn i dag"-sensor ved midnat), og det, den så viser, tæller som ny regn. Derfor virker både sensorer, der nulstilles hver dag, og tællere, der bare vokser. Små fald på under 0,05 mm regnes som støj.

Den allerførste måling bruges kun som udgangspunkt. Starter historikken midt på en regnvejrsdag, kommer regnen fra før det tidspunkt ikke med.

## Begreber

| Begreb | Betydning |
|---|---|
| Frostdag | Døgnets laveste temperatur er under 0 °C. |
| Isdag | Døgnets højeste temperatur er under 0 °C. |
| Sommerdag | Døgnets højeste temperatur er over 25 °C. |
| Tropenat | Døgnets laveste temperatur er over 20 °C. |
| Regnvejrsdag | Der falder mindst `rain_day_mm` på dagen. |
| Graddage | Summen af, hvor mange grader døgnets middeltemperatur ligger under `heating_base`. Bruges til at sammenligne opvarmningsbehov. |
| Gennemsnit (År for år) | Gennemsnittet af de hele måneder, du har målt. Det er altså dit eget "normalt", ikke DMI's normaler. |

## Sider

- **Oversigt:** Nu-værdier, nøgletal for perioden sammenlignet med samme periode sidste år, temperatur og nedbør over tid, indsigter, rekorder, døgnets rytme og en kalender. Klik på en dag i graferne eller kalenderen for at se den time for time.
- **År for år:** Middeltemperatur og nedbør pr. måned for de seneste år samt tabeller over år og måneder.
- **Årets vejr:** En årsoversigt med årets "personlighed" (fx "Et lunt og vådt år", i forhold til dit eget gennemsnit), en stribe med hver dags temperatur, varmeste og koldeste dag og måned, længste tørre periode, første og sidste frost og året i tal. Året sammenlignes kun med året før, hvis det år er målt helt.
- **Dag:** Temperatur og nedbør time for time, og samme dato i tidligere år.

## Bemærk

- Data gemmes i SQLite-filen `weather_stats.db` i add-on'ets offentlige config-mappe. Via Samba ligger den under `app_configs/<id>_weather_stats/` (`addon_configs` på ældre Home Assistant). Filen kommer med i Home Assistants backups.
- Hvis du skifter sensor, starter statistikken forfra for den nye sensor (den gamle sensors data bliver liggende i databasen).
