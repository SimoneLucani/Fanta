# Fanta

Ti consiglia la formazione da schierare al fantacalcio (Classic, Leghe Fantacalcio) per la prossima giornata di Serie A, scegliendo dalla tua rosa la formazione con il **punteggio atteso più alto**.

## Come si usa

### La prima volta

1. Installa [Python](https://www.python.org/downloads/) (versione 3.10 o successiva). Su Windows spunta "Add Python to PATH" durante l'installazione.
2. Apri un terminale nella cartella del progetto e installa le librerie:

   ```bash
   python -m pip install -r requirements.txt
   ```

3. Crea il file `rosa.json` con i tuoi giocatori (vedi sotto).

### Ogni giornata

```bash
python -m fanta
```

Opzioni utili:

| Opzione | Cosa fa |
|---|---|
| `--dettagli` | mostra anche la tabella di tutta la rosa, con le stime per ogni giocatore |
| `--aggiorna` | riscarica tutti i dati, ignorando la cache (utile a ridosso delle partite) |
| `--simulazioni 20000` | più simulazioni: risultato più stabile, ma più lento |
| `--rosa altro.json` | usa un altro file della rosa |

I dati scaricati restano in cache per un po' (probabili formazioni 30 minuti, statistiche 6 ore), così puoi rilanciarlo più volte senza attese.

## La rosa: `rosa.json`

Copia `rosa.esempio.json` in `rosa.json` e scrivi i tuoi giocatori **con i nomi come sul listone di Leghe Fantacalcio**, divisi per ruolo, con la loro squadra:

```json
{
  "P": [{"nome": "Martinez Jo.", "squadra": "Inter"}],
  "D": [{"nome": "Bremer", "squadra": "Juventus"}],
  "C": [{"nome": "Barella", "squadra": "Inter"}],
  "A": [{"nome": "Martinez L.", "squadra": "Inter"}]
}
```

Il programma abbina da solo i nomi alle fonti. Se per un giocatore non ci riesce, te lo dice negli **AVVISI** in fondo: in quel caso aggiungi a quel giocatore `"nome_sosfanta"` e/o `"nome_fotmob"` con il nome usato da quel sito, ad esempio:

```json
{"nome": "Kouadio", "squadra": "Monza", "nome_fotmob": "Eddy Kouadio"}
```

## Le regole: `lega.json`

Contiene moduli ammessi, bonus e malus, modificatore difesa e switch. È già impostato con le regole della lega:

- moduli standard (3-4-3, 3-5-2, 4-3-3, 4-4-2, 4-5-1, 5-3-2, 5-4-1);
- sostituzioni automatiche ruolo per ruolo, illimitate, in ordine di panchina, **senza cambio modulo**;
- **1 switch** tra due giocatori dello stesso ruolo: se il titolare scelto non parte titolare nella partita vera, gioca l'altro;
- **modificatore difesa**: media dei voti (senza bonus) del portiere e dei 3 migliori difensori, con almeno 4 difensori a voto. Da 6 a 6,49: +1; da 6,5 a 6,99: +3; da 7: +6;
- bonus e malus: gol +3, assist +1, ammonizione −0,5, espulsione −1, gol subito dal portiere −1, porta inviolata +1.

## Come ragiona

1. **Probabili formazioni** da [SOS Fanta](https://www.sosfanta.com/lista-formazioni/probabili-formazioni-serie-a/): la probabilità che ogni giocatore parta titolare, i ballottaggi, gli indisponibili e chi è in dubbio.
2. **Statistiche della stagione** da [FotMob](https://www.fotmob.com/leagues/55/stats/serie): minuti, gol, assist, gol attesi (xG), assist attesi (xA), cartellini e rating di ogni giocatore, più gol fatti e subiti da ogni squadra.
3. **Stima per ogni giocatore** del rendimento nella sua partita, tenendo conto della forza dell'avversario e del fattore campo. Chi ha giocato poco viene stimato vicino alla media del suo ruolo.
4. **Simulazione**: simula 10.000 volte la giornata (gol delle squadre, chi gioca, gol, assist, cartellini, voti) e applica le regole della lega: sostituzioni, switch, modificatore.
5. **Scelta**: per ogni modulo cerca la formazione, l'ordine della panchina e lo switch con la media più alta, poi sceglie il modulo migliore.

### Come leggere il risultato

- **Titolare**: probabilità che parta titolare secondo SOS Fanta. Il massimo che SOS Fanta assegna è 95%.
- **FV se gioca**: fantavoto medio quando prende voto.
- **FV atteso**: fantavoto medio contando anche le volte in cui non gioca (che valgono 0).
- **Punteggio atteso**: media della formazione, modificatore compreso. Le sostituzioni dalla panchina sono già conteggiate.
- **Panchina**: ordine di ingresso per ogni ruolo. Prima vengono i giocatori che, quando prendono voto, rendono di più.

Quando due scelte sono molto vicine (pochi decimi di punto), la differenza è entro il margine di incertezza: vanno bene entrambe.

## Limiti attuali

- Il voto in pagella è stimato dal rating di FotMob: è un'approssimazione.
- Rigori, punizioni e rigori parati non sono modellati a parte (i rigori sono compresi negli xG).
- Le probabili si leggono dalla pagina di SOS Fanta e le statistiche dai file di FotMob: se uno dei due siti cambia struttura, il programma avvisa e va aggiornato.

## Per gli sviluppatori

```bash
python -m pytest
```

Il codice è nella cartella `fanta/`:

| File | Contenuto |
|---|---|
| `fonti/sosfanta.py` | lettura delle probabili formazioni da SOS Fanta |
| `fonti/fotmob.py` | lettura delle statistiche da FotMob |
| `nomi.py` | abbinamento dei nomi tra le fonti |
| `modello.py` | stima dei parametri di ogni giocatore |
| `simulazione.py` | simulazione Monte Carlo |
| `punteggio.py` | regole della lega |
| `ottimizzatore.py` | ricerca della formazione migliore |
| `cli.py` | comando da terminale |
