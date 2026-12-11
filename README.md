# Fanta

Ti consiglia la formazione da schierare al fantacalcio (Classic, Leghe Fantacalcio) per la prossima giornata di Serie A, scegliendo dalla tua rosa la formazione con il **punteggio atteso più alto**.

## Come si usa

### La prima volta

1. Installa [Python](https://www.python.org/downloads/) (versione 3.10 o successiva). Su Windows spunta "Add Python to PATH" durante l'installazione.
2. Apri un terminale nella cartella del progetto e installa le librerie:

   ```bash
   python -m pip install -r requirements.txt
   ```

3. Metti l'export della rosa di Leghe Fantacalcio nella cartella `rosa/` (vedi sotto).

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
| `--rosa file.csv` | usa un file della rosa diverso dal più recente in `rosa/` |

I dati scaricati restano in cache per un po' (probabili formazioni 30 minuti, statistiche 6 ore), così puoi rilanciarlo più volte senza attese.

## La rosa: export di Leghe Fantacalcio

Da Leghe Fantacalcio scarica l'export della tua rosa (file CSV) e mettilo nella cartella `rosa/`, **senza rinominarlo**. Il programma usa sempre il più recente, riconoscendolo dalla data nel nome del file.

Dall'export prende, per ogni giocatore, **Media Voto, Fanta Media e partite a voto**. Per avere medie aggiornate, scarica un nuovo export ogni settimana, anche se la rosa non cambia. Se l'export ha più di 7 giorni, il programma te lo ricorda.

Il programma abbina da solo i nomi del listone alle altre fonti. Se per un giocatore non ci riesce, te lo dice negli **AVVISI** in fondo.

In alternativa all'export puoi usare un file `rosa.json` (vedi `rosa.esempio.json`). In quel caso non ci sono le medie di Leghe e il voto viene stimato dal rating di FotMob. Nel JSON puoi anche correggere un abbinamento sbagliato con `"nome_sosfanta"` o `"nome_fotmob"`:

```json
{"nome": "Kouadio", "squadra": "Monza", "nome_fotmob": "Eddy Kouadio"}
```

## Le regole: `lega.json`

Contiene moduli ammessi, bonus e malus, modificatore difesa e switch. È già impostato con le regole della lega:

- moduli standard (3-4-3, 3-5-2, 4-3-3, 4-4-2, 4-5-1, 5-3-2, 5-4-1);
- sostituzioni automatiche ruolo per ruolo, illimitate, in ordine di panchina, **senza cambio modulo**;
- **1 switch** tra due giocatori dello stesso ruolo: se il titolare scelto non parte titolare nella partita vera, gioca l'altro;
- **modificatore difesa**: media dei voti (senza bonus) del portiere e dei 3 migliori difensori, con almeno 4 difensori a voto. Da 6 a 6,49: +1; da 6,5 a 6,99: +3; da 7: +6;
- bonus e malus: gol +3, assist +1, ammonizione −0,5, espulsione −1, autogol −2, gol subito dal portiere −1, porta inviolata +1, rigore parato +3.

## Come ragiona

1. **Probabili formazioni** da [SOS Fanta](https://www.sosfanta.com/lista-formazioni/probabili-formazioni-serie-a/): la probabilità che ogni giocatore parta titolare, i ballottaggi, gli indisponibili e chi è in dubbio. Per chi non parte titolare si stima anche la probabilità di entrare e prendere voto.
2. **Voto medio** da titolare: la Media Voto di Leghe, avvicinata a un voto di partenza (media del ruolo corretta con il rating FotMob). Su poche partite la media voto è in buona parte caso: con 8 partite pesa metà, con 12 circa il 60%, poi sempre di più.
3. **Bonus medio**: la parte Fanta Media − Media Voto di Leghe, combinata con il bonus atteso dalle occasioni secondo [FotMob](https://www.fotmob.com/leagues/55/stats/serie). Gol e assist si stimano soprattutto da xG e xA, che prevedono i gol futuri meglio dei gol già fatti, e meno dai gol e assist reali. Si tolgono i malus attesi per cartellini e autogol. Con 12 partite il dato di Leghe e quello delle occasioni pesano metà ciascuno; più partite ci sono, più conta Leghe.
4. **La partita**: la forza di attacco e difesa di ogni squadra (gol e xG, fatti e subiti) e il fattore campo cambiano:
   - i gol e gli assist attesi del giocatore;
   - il voto: chi vince prende voti più alti, chi segna anche; portieri e difensori salgono con la porta inviolata e scendono con i gol subiti. Tutto è misurato rispetto a una partita media, quindi una partita facile alza il voto atteso e una difficile lo abbassa;
   - per i portieri: gol subiti, porta inviolata e rigori parati.
5. **Simulazione**: simula 10.000 volte la giornata (gol delle squadre, chi gioca, gol, assist, cartellini, voti) e applica le regole della lega: sostituzioni, switch, modificatore.
6. **Scelta**: per ogni modulo cerca la formazione, l'ordine della panchina e lo switch con la media più alta, poi sceglie il modulo migliore. Un titolare vale "probabilità che giochi × quanto fa" più "probabilità che non giochi × quanto fa chi entra al suo posto": per questo un giocatore incerto ma forte può convenire, se dietro c'è una riserva sicura.

I valori usati (pesi, effetti sul voto, frequenza dei rigori) sono in cima a `fanta/modello.py` e `fanta/simulazione.py`, con una spiegazione per ognuno.

### Come leggere il risultato

- **Titolare**: probabilità che parta titolare secondo SOS Fanta. Il massimo che SOS Fanta assegna è 95%.
- **FV se gioca**: fantavoto medio quando prende voto.
- **FV atteso**: fantavoto medio contando anche le volte in cui non gioca (che valgono 0).
- **Gol, Assist, Porta inv.** (con `--dettagli`): probabilità che in questa giornata il giocatore segni almeno un gol, faccia almeno un assist o, per i portieri, prenda il bonus porta inviolata. Tengono già conto della probabilità che giochi.
- **Punteggio atteso**: media della formazione, modificatore compreso. Le sostituzioni dalla panchina sono già conteggiate.
- **Panchina**: ordine di ingresso per ogni ruolo. Prima vengono i giocatori che, quando prendono voto, rendono di più.

Quando due scelte sono molto vicine (pochi decimi di punto), la differenza è entro il margine di incertezza: vanno bene entrambe.

## Limiti attuali

- Media Voto e Fanta Media vanno aggiornate scaricando un nuovo export da Leghe: non posso leggerle in automatico, perché Fantacalcio.it blocca le richieste automatiche.
- Chi tira i rigori non è noto: i rigori sono compresi negli xG e nella fantamedia, ma un cambio di rigorista non viene visto. Il malus per rigore sbagliato è compreso solo nella fantamedia di Leghe.
- Non c'è la forma recente: le medie sono sull'intera stagione.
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
