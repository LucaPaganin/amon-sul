# amon-sul — Specifica

> Osservatorio deterministico dei prezzi dei voli Italia → Corea del Sud (viaggio 2027),
> pensato sia per comprare al momento giusto sia per studiare empiricamente il
> revenue management (RM) delle compagnie aeree.

Stato: **v0.2 — M0 completato il 2026-11-28**. Le modifiche a questo file passano da PR.

---

## 1. Obiettivi

1. **Studio (primario per il design dei dati):** osservare come evolve il prezzo esposto
   al variare dei giorni alla partenza (*days-to-departure*, DTD), per compagnia, classe e
   numero di passeggeri. Si osserva l'**output** dell'RM, non i suoi input (inventario,
   forecast): è uno studio fenomenologico.
2. **Viaggio:** comprare i biglietti **entro maggio 2027** al prezzo migliore possibile.

### Ipotesi da testare

- **H1 ("di Valentina"):** comprare con molti mesi di anticipo conviene.
  Test: il pannello resta attivo **fino alla partenza**, anche dopo l'acquisto, per
  confrontare a posteriori il prezzo pagato con l'intera curva.
- **H2:** i prezzi si muovono a gradini (chiusura progressiva delle classi tariffarie),
  non in modo continuo.
- **H3 (sospesa dal 2026-11-29, non si cerca più a 1 pax):** la differenza prezzo(2 pax)/2 − prezzo(1 pax) è un indicatore indiretto dei
  posti residui nella classe tariffaria più bassa.

## 2. Perimetro

| Parametro | Valore |
|---|---|
| Origini | **MXP** (priorità, diretti) · **GOA** (con scalo); per entrambe layover **≥ 180 min** (esteso a MXP il 2026-11-29) |
| Destinazione | ICN |
| Finestra viaggio | **set–nov 2027** (partenze 2027-09-01 → ~2027-11-16), più **A0 (metà aprile) e P0 (metà maggio) 2027** come periodi alternativi nel solo pannello |
| Durata | **15 giorni** = ritorno a partenza + 14 (deciso 2026-11-28) |
| Passeggeri | **solo 2 adulti** (deciso da Luca il 2026-11-29; le ricerche a 1 adulto sono state tolte, lo storico già raccolto resta nei CSV). La dashboard mostra il prezzo a persona e, nella panoramica, il totale per 2 |
| Classi | **economy** (riferimento) · **premium economy** (pannello MXP) |
| Valuta / mercato | EUR · mercato IT · lingua it |
| Orizzonte raccolta | da subito (dic 2026) **fino a fine novembre 2027** |

Posti con più legroom: ancillary non visibile alle API → prezzi inseriti a mano in
`manual/seat_prices.csv`. Metrica derivata: `economy + 2 × posto legroom` vs `premium economy`.

## 3. Fonti

| Fonte | Ruolo | Note |
|---|---|---|
| **Apify `clearpath/google-flights-scraper`** | **Primaria** (dati dello studio) | Google Flights. ~0,005 $/ricerca con risultati, run 0,001 $. Restituisce `priceHistory`, fascia tipica, numeri di volo, layover, `legroom`. |
| **Travelpayouts Data API** | Secondaria, gratuita | Prezzi **in cache** da ricerche di utenti Aviasales. Serie separata, mai mescolata con Google. Utile come prior/sweep ampio e segnale minimo se Apify si rompe. |
| SearchApi | Piano B (non implementato) | Da attivare solo se l'actor Apify diventa inaffidabile. |

Esito M0 (2026-11-28): contrariamente all'assunzione iniziale l'actor **espone un input
`adults`** (più `children`, `infants*`, `cabinClass`, `maxStops`, `maxResults`, `currency`,
`market`, `language`). **Non serve costruire `flightUrl`/`tfs` offline**: `gflights_url.py` è
stato eliminato dal progetto. Ogni ricerca = un run dell'actor (~0,001 $ + ~0,004 $ risultati).

Tutto l'accesso all'actor passa da un **adapter sottile** (`sources/apify.py`) così da poter
sostituire l'actor senza toccare il resto.

## 4. Protocollo di campionamento

### 4.1 Pannello (giornaliero, Apify)

Date di partenza fisse (ritorno = partenza + durata):

| Slot | Partenza | Motivo |
|---|---|---|
| A0 | 2027-04-16 | periodo di aprile: già nell'orizzonte di Google (aggiunto 2026-11-29) |
| P0 | 2027-05-14 | periodo di maggio: già nell'orizzonte di Google, dati utili subito (aggiunto 2026-11-29) |
| P1 | 2027-09-03 | inizio finestra, bassa stagione |
| P2 | 2027-10-15 | picco foliage |
| P3 | 2027-11-05 | coda stagione |

Varianti:

| Origine | Varianti | Ricerche/giorno |
|---|---|---|
| MXP | eco·2pax · PE·2pax | 5 × 2 = 10 |
| GOA | eco·2pax (filtro layover ≥ 180 min, come MXP, applicato **da noi**) | 5 × 1 = 5 |

Totale pannello: **15 ricerche/giorno** (erano 20 con eco·1pax MXP, tolte il 2026-11-29).

Per ogni ricerca si salvano i **primi 10 itinerari** con numeri di volo: le serie
"volo fisso" (es. KE diretto, oppure GOA via MUC con LH) si estraggono a posteriori dai
dati, senza decidere ora quale volo seguire.

### 4.2 Sweep (settimanale, Apify)

Partenze **ogni 3 giorni** sull'intera finestra × {MXP, GOA} × eco·2pax ≈ 52 ricerche/settimana.

### 4.3 Sweep Travelpayouts (giornaliero, gratis)

Calendario prezzi per mese (set, ott, nov 2027) × {MXP, GOA} → ICN, più la rotta di controllo
MIL → SEL (codici città) anche su **marzo e maggio 2027**, mesi vicini dove la cache ha dati: serve
a verificare che la pipeline riceva prezzi veri anche quando la cache degli aeroporti per set–nov
è vuota. Rotte e mesi si configurano in `travelpayouts.routes` / `months` di `config.yaml` (una
riga per rotta, `months` opzionale per rotta; 11 chiamate/giorno, gratis). Una query senza offerte
scrive una riga `status=empty`. Le rotte con destinazione diversa da `destination` non compaiono
in dashboard né negli alert.

### 4.4 Budget

≈ 15/giorno × 30 + 52 × 4,3 ≈ **675 ricerche/mese ≈ 3,4 $** (a regime, con A0, P0–P3 e sweep completo; erano 825 ≈ 4,1 $ con le ricerche a 1 pax, tolte il 2026-11-29: risparmio ≈ 0,7 $/mese). Margine ≈ 1,6 $ su 5 $: altre aggiunte vanno valutate (Starter 19 $).
→ dentro i 5 $ del piano Free Apify
(che si blocca da solo, nessun addebito). Margine per verifiche puntuali.
Passaggio a Starter (19 $) solo se si decide di aumentare la frequenza vicino alla partenza.

### 4.5 Orizzonte di prenotazione di Google Flights (misurato in M0)

Google vende voli solo fino a **oggi + 330 giorni**: il 2026-11-28 un ritorno al
2027-10-24 funziona, al 2027-10-25 l'actor fallisce (exit 1 dopo ~60 s, 0,001 $).
Una ricerca è possibile solo se `return_date ≤ data_raccolta + 330` (`horizon_days` in config).
Se non lo è, **non si chiama l'actor** e si scrive una riga `status=error,
error=beyond_horizon` (è un dato, non un buco; non conta come fallimento negli alert).
Analogamente, se la **partenza è già passata** (es. A0 dopo il 16 aprile, P0 dopo il 14 maggio 2027) non si chiama l'actor e si scrive
`status=error, error=past_departure`: stesso trattamento, nessun alert e nessun conteggio come errore.

| Slot | Ritorno | Diventa raccoglibile dal |
|---|---|---|
| A0 (16 apr) | 30 apr 2027 | già attivo |
| P0 (14 mag) | 28 mag 2027 | già attivo |
| P1 (3 set) | 17 set 2027 | già attivo |
| P2 (15 ott) | 29 ott 2027 | 2026-12-03 |
| P3 (5 nov) | 19 nov 2027 | 2026-12-24 |
| ultima data sweep (15 nov) | 29 nov 2027 | 2027-01-03 |

Conseguenza: le curve di P2/P3 e dello sweep partono più tardi; la finestra osservabile
prima del viaggio non cambia, ma i primi mesi di DTD alti per quelle date non esistono.

## 5. Dati

Formato: **CSV append-only partizionati per mese** + JSON grezzo compresso per il pannello.
Analisi con DuckDB direttamente sui CSV.

```
config.yaml                         # rotte, date, varianti, soglie (unica fonte di verità)
data/
  apify/searches/YYYY-MM.csv        # 1 riga per ricerca
  apify/itineraries/YYYY-MM.csv     # 1 riga per itinerario (top 10)
  apify/price_history/YYYY-MM.csv   # punti priceHistory di Google per ricerca
  travelpayouts/YYYY-MM.csv
manual/seat_prices.csv              # unico file dati editato a mano
raw/apify/YYYY-MM-DD/<search_id>.json.gz   # solo pannello; bookingToken mascherato (REDACTED)
reports/YYYY-Www.md                 # report settimanali AI (+ PNG)
site/                               # dashboard statica (GitHub Pages)
```

### Schema (v1)

**searches:** `search_id, fetched_at_utc, run_id, kind{panel,sweep,adhoc}, slot, origin,
destination, departure_date, return_date, dtd, cabin, adults, max_stops, status{ok,empty,error},
error, flights_available, price_low, price_high, typical_low, typical_high, source, schema_version`

**itineraries:** `search_id, rank, itinerary_id, price_total_eur, price_per_pax_eur, airline_code,
flight_numbers, operated_by, stops, layovers_min, min_layover_min, layover_airports,
duration_min, legroom, is_best, passes_filters`

**price_history:** `search_id, date, price_eur`

**travelpayouts:** `fetched_at_utc, origin, destination, departure_date, return_date, price_eur,
airline, transfers, found_at, endpoint`

Regole:
- `search_id` = hash deterministico di (data UTC di raccolta, parametri di ricerca) →
  rieseguire lo stesso giorno **non duplica** righe.
- `dtd` = `departure_date − data di raccolta` (giorni).
- Le righe non si modificano mai. Cambi di schema → nuova `schema_version` + nota in questo file.
- Un errore di raccolta è un **dato** (`status=error`), non un buco silenzioso.
- Una ricerca fallita si può **ritentare nello stesso giorno**: viene aggiunta una nuova riga
  con lo stesso `search_id`; vale la riga `ok`/`empty` se presente (le righe `error` precedenti
  restano come storico). `beyond_horizon` non viene ritentato.
- `priceHistory` (storico di Google) è restituito dall'actor **solo per ricerche a 1 adulto**
  (osservato in M0): `price_history` si popola solo dalle ricerche a 1 pax: dal 2026-11-29 non se ne eseguono più, quindi nessuna nuova riga (lo storico già raccolto resta).
- Travelpayouts ha in più le colonne `status, error, schema_version` (un fallimento è un dato,
  come per Apify). Schema ancora 1: nessun dato era stato raccolto prima di questa modifica.
- Travelpayouts: `origin`/`destination` sono sempre i codici della **query** (la risposta può
  restituire codici città, es. MIL/SEL, con l'aeroporto in `origin_airport`). Le righe `empty`/`error`
  mettono il mese della query (`YYYY-MM`) in `departure_date`; nelle righe `ok` è una data.
- Fixture Travelpayouts: `tests/fixtures/travelpayouts_MIL_SEL_2027-03.json` e
  `travelpayouts_MXP_ICN_2027-09_empty.json` sono catture reali (2026-11-29);
  `travelpayouts_prices_for_dates.json` è costruita dalla documentazione.
- Itinerari con layover < 180 min (MXP e GOA) si salvano comunque; `passes_filters` è quello valutato alla
  raccolta. Dashboard e alert **rivalutano il filtro in lettura** con `config.yaml` (`filters.<origine>`),
  quindi un cambio di regola vale anche per lo storico senza riscrivere i CSV: le serie del sito si
  ricalcolano con la regola corrente, mentre eventuali alert già inviati restano quelli di allora.
  Tetto agli scali: `max_layover_min: 600` (10 h, deciso da Luca il 2026-11-29) per MXP e GOA; `null` lo spegne.
  Limite: la rivalutazione lavora solo sui `top_n` (10) itinerari salvati per ricerca, quindi il "miglior
  prezzo filtrato" è il migliore tra quei 10, non tra tutti quelli offerti da Google; con regole più
  strette una serie potrebbe salire o perdere punti per questo motivo.

## 6. Alert (Telegram)

1. **Nuovo minimo** per chiave (origine, partenza, ritorno, classe, pax), solo su itinerari
   con `passes_filters=true`; cooldown 24 h per chiave.
2. **Raccolta fallita:** run in errore o 0 ricerche `ok` nel run.

Altre regole (soglie assolute, % vs mediana 7 gg) solo dopo aver misurato la volatilità reale.

## 7. Dashboard (GitHub Pages, da subito)

Sito statico multi-pagina in `site/` (Panoramica, Prezzi Google, Calendario, Travelpayouts, Stato e alert; navigazione condivisa in `app.js`), deployato da GitHub Actions insieme a `data/`. Viste minime:
- prezzo vs data di raccolta per ogni chiave del pannello (eco vs PE; solo 2 pax, le serie storiche a 1 pax non sono mostrate);
- prezzo vs DTD;
- heatmap sweep (data partenza × data raccolta), MXP e GOA;
- Travelpayouts come serie tratteggiata separata.

## 8. Ruolo dell'AI

- Raccolta, metriche e alert: **codice deterministico e versionato**. Nessun LLM nel percorso dati.
- **Report settimanale** (attività pianificata Claude, lunedì): legge statistiche già calcolate,
  scrive `reports/YYYY-Www.md` con grafici, ipotesi sull'RM e suggerimenti.
- L'AI **non scrive mai in `data/`**. Modifiche a config/soglie/pannello → **PR** approvata da Luca.

## 9. Infrastruttura

- Repo pubblico `LucaPaganin/amon-sul`; GitHub Actions (cron UTC) + GitHub Pages.
- Secrets: `APIFY_TOKEN`, `TRAVELPAYOUTS_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
- Nessun servizio cloud/NAS/VPS.

## 10. Milestone

| # | Contenuto | Done quando |
|---|---|---|
| M0 | Spike: run actor reale con N adulti | ✅ 2026-11-28: output in `tests/fixtures/`; prezzo/pax **uguale** a 1 e 2 pax a DTD 279 (vedi §11 H3) |
| M1 | Adapter Apify + scrittura CSV + idempotenza | test su fixture verdi |
| M2 | Workflow pannello giornaliero + raw JSON | 3 giorni di dati consecutivi |
| M3 | Sweep settimanale + Travelpayouts | primo sweep committato |
| M4 | Alert Telegram | alert di test ricevuto |
| M5 | Dashboard Pages | pagina online con dati reali |
| M6 | Report settimanale AI | primo report in `reports/` |

## 11. Punti aperti

- ~~**Durata**~~ **Deciso 2026-11-28:** ritorno = partenza + 14 giorni.
- ~~**M0**~~ **Risolto:** i passeggeri si passano con `adults` (nessun `flightUrl`).
  **H3** resta verificabile ma il segnale non c'è ancora: a DTD 279 (MXP, 3→17 set 2027) il
  prezzo per persona è identico con 1 e 2 adulti (es. 664 € vs 1328 € totali; KE 883 vs 1765 €,
  scarto 0,5 € di arrotondamento). Si vedrà solo quando la classe più bassa si esaurisce.
- **Premium economy:** MXP→ICN in PE esiste (fixture: LO, AY, CX, LX…, da 1368 €/pax contro
  664 € eco per il 3→17 set). "Non offerta" resta da registrare come `status=empty`.
- **Prezzi seat legroom:** raccolta manuale su Korean Air, Trinity Airways e vettori via scalo.
- Frequenze 2027 (Korean Air post-fusione Asiana su MXP) da riverificare quando arrivano i dati.
- **Travelpayouts:** formato di risposta non verificato dal vivo (vedi §5).
- **Telegram:** secret non verificati; senza secret il job logga un warning e prosegue.
