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
- **Dag:** Temperatur og nedbør time for time, og samme dato i tidligere år.

## Bemærk

- Data gemmes i SQLite-filen `weather_stats.db` i add-on'ets offentlige config-mappe. Via Samba ligger den under `app_configs/<id>_weather_stats/` (`addon_configs` på ældre Home Assistant). Filen kommer med i Home Assistants backups.
- Hvis du skifter sensor, starter statistikken forfra for den nye sensor (den gamle sensors data bliver liggende i databasen).
