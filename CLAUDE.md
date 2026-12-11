# Note per Claude

- L'utente usa il programma da terminale (`python -m fanta`) e chiede a Claude le modifiche: risposte e messaggi in italiano, testi del programma in italiano.
- Regole della lega in `lega.json`. Rosa dell'utente: export CSV di Leghe Fantacalcio nella cartella `rosa/` (si usa il più recente); `rosa.json` è l'alternativa senza medie. Non chiedere all'utente di inserire a mano altro oltre alla rosa.
- Voto medio e fantamedia vengono da Leghe (colonne Media Voto e Fanta Media dell'export), combinati con FotMob: la Media Voto è avvicinata a un voto di partenza da rating FotMob (peso 8 partite), il bonus di Leghe è combinato con quello atteso da xG/xA (peso 12 partite). Gli effetti sul voto in simulazione sono misurati rispetto a una partita di riferimento contro un avversario medio, così le medie restano tarate (vedi tests/test_simulazione.py).
- Fonti: SOS Fanta (probabili formazioni, HTML) e FotMob (statistiche, file JSON su data.fotmob.com). Understat era offline e fantacalcio.it blocca le richieste automatiche.
- Struttura: fonti → `modello.py` (parametri per giocatore) → `simulazione.py` (Monte Carlo) → `punteggio.py` (regole) → `ottimizzatore.py`.
- Test: `python -m pytest`. Il test del parser usa un estratto salvato della pagina di SOS Fanta in `tests/dati/`.
