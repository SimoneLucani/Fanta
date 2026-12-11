# Note per Claude

- L'utente usa il programma da terminale (`python -m fanta`) e chiede a Claude le modifiche: risposte e messaggi in italiano, testi del programma in italiano.
- Regole della lega in `lega.json`. Rosa dell'utente: export CSV di Leghe Fantacalcio nella cartella `rosa/` (si usa il più recente); `rosa.json` è l'alternativa senza medie. Non chiedere all'utente di inserire a mano altro oltre alla rosa.
- Voto medio e fantamedia vengono da Leghe (colonne Media Voto e Fanta Media dell'export), combinati con FotMob: la Media Voto è avvicinata a un voto di partenza da rating FotMob (peso 18 partite: con 12 partite Leghe pesa il 40%, scelto dall'utente), il bonus di Leghe è combinato con quello atteso da xG/xA (peso 12 partite). Gli effetti sul voto in simulazione sono misurati rispetto a una partita di riferimento contro un avversario medio, così le medie restano tarate (vedi tests/test_simulazione.py).
- Fonti: SOS Fanta (probabili formazioni, HTML), FotMob (statistiche, file JSON su data.fotmob.com) e The Odds API (quote: 1X2 e Over/Under dai bookmaker eu, marcatori e assist dai bookmaker us). Understat era offline e fantacalcio.it blocca le richieste automatiche. I siti dei bookmaker italiani hanno protezioni anti-bot: non aggirarle.
- La chiave di The Odds API è in `chiave_odds_api.txt` (in .gitignore) o in ODDS_API_KEY: non committarla, non stamparla. Piano gratuito: 500 crediti al mese; nelle prove usare la cache o `servono` per scaricare i marcatori solo delle partite necessarie.
- Struttura: fonti → `modello.py` (parametri per giocatore) → `simulazione.py` (Monte Carlo) → `punteggio.py` (regole) → `ottimizzatore.py`.
- Test: `python -m pytest`. Il test del parser usa un estratto salvato della pagina di SOS Fanta in `tests/dati/`.
