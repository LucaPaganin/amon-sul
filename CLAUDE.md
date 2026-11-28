# CLAUDE.md — istruzioni per agenti su amon-sul

Leggi **`SPEC.md`** prima di qualsiasi modifica: è la fonte di verità su obiettivi,
protocollo di campionamento, schema dati e milestone.

## Principi non negoziabili

1. **Determinismo.** Raccolta, metriche e alert sono codice puro e testabile. Nessun LLM
   nel percorso dati. Stessi input → stessi output.
2. **I dati sono append-only.** Non modificare né cancellare righe in `data/` o file in `raw/`.
   L'unico file dati editabile a mano è `manual/seat_prices.csv`.
3. **Idempotenza.** Rieseguire un job nello stesso giorno UTC non deve duplicare righe
   (`search_id` deterministico, vedi SPEC §5).
4. **Gli errori sono dati.** Una ricerca fallita produce una riga `status=error`, mai un buco.
5. **Schema versionato.** Cambiare colonne = nuova `schema_version` + aggiornamento SPEC §5 nella stessa PR.
6. **Fonti separate.** Google Flights (Apify) e Travelpayouts non si mescolano mai nella stessa serie.
7. **L'AI propone, Luca decide.** Report automatici scrivono solo in `reports/`. Cambi a
   `config.yaml`, soglie o pannello → PR.

## Stack e convenzioni

- Python 3.12, gestito con **uv** (`uv sync`, `uv run pytest`).
- Dipendenze minime: `apify-client`, `httpx`, `pyyaml`; libreria standard `csv` per scrivere.
  Niente pandas nel percorso di raccolta (DuckDB va bene per analisi/dashboard build).
- Lint/format: `ruff`. Test: `pytest`, con **fixture JSON reali** in `tests/fixtures/`
  (nessuna chiamata di rete nei test).
- Codice e identificatori in inglese; documentazione e report in italiano.
- Timestamp sempre UTC ISO 8601; prezzi in EUR come numeri, mai stringhe formattate.
- Configurazione solo in `config.yaml`; segreti solo da variabili d'ambiente
  (`APIFY_TOKEN`, `TRAVELPAYOUTS_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`). Mai committare segreti.
- Accesso all'actor Apify solo tramite `sources/apify.py` (adapter sostituibile).
- Niente servizi Azure.

## Struttura prevista

```
amon_sul/
  config.py        # carica e valida config.yaml
  sources/apify.py # adapter actor clearpath/google-flights-scraper
  sources/travelpayouts.py
  gflights_url.py  # costruzione offline di flightUrl (tfs) con N adulti
  store.py         # scrittura CSV partizionati, idempotenza, raw json.gz
  alerts.py        # regole deterministiche + invio Telegram
  jobs/panel.py | jobs/sweep.py | jobs/travelpayouts.py
site/              # dashboard statica
.github/workflows/ # collect-*.yml, pages.yml
```

## Workflow GitHub Actions

- Cron in UTC con minuto non tondo (evita i ritardi delle :00).
- `concurrency` per job per evitare commit in conflitto; commit con messaggio
  `data: <job> <YYYY-MM-DD>`.
- Un job fallito deve comunque committare le righe `status=error` e far partire l'alert.

## Budget

Il piano Free Apify (5 $/mese) è un vincolo di design: prima di aumentare ricerche o
frequenze, aggiorna la stima in SPEC §4.4.
