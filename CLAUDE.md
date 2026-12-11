# Note per Claude

- L'utente usa il programma da terminale (`python -m fanta`) e chiede a Claude le modifiche: risposte e messaggi in italiano, testi del programma in italiano.
- Regole della lega in `lega.json`; rosa dell'utente in `rosa.json` (esempio in `rosa.esempio.json`). Non chiedere all'utente di inserire a mano altro oltre alla rosa.
- Fonti: SOS Fanta (probabili formazioni, HTML) e FotMob (statistiche, file JSON su data.fotmob.com). Understat era offline e fantacalcio.it blocca le richieste dai server.
- Struttura: fonti → `modello.py` (parametri per giocatore) → `simulazione.py` (Monte Carlo) → `punteggio.py` (regole) → `ottimizzatore.py`.
- Test: `python -m pytest`. Il test del parser usa un estratto salvato della pagina di SOS Fanta in `tests/dati/`.
