# Fanta

Ti consiglia la formazione da schierare al fantacalcio (Classic, Leghe Fantacalcio) per la prossima giornata di Serie A, scegliendo dalla tua rosa la formazione con il **punteggio atteso più alto**.

## Sul telefono

Il consiglio si può aprire sul telefono come una app: una pagina web che GitHub aggiorna da solo, senza bisogno di tenere acceso il computer.

**Come funziona.** Tre volte al giorno (alle 7:17, 12:17 e 17:17), GitHub fa partire il programma sui suoi computer (`.github/workflows/consiglio.yml`) e pubblica il risultato su `https://simonelucani.github.io/Fanta/`. Il programma riparte anche quando carichi una nuova rosa, oppure quando lo chiedi tu.

**Da fare una volta sola**, dal sito di GitHub: *Settings → Secrets and variables → Actions → New repository secret*, nome `ODDS_API_KEY`, valore la chiave di The Odds API. Senza, il consiglio funziona lo stesso ma senza quote.

La pagina viene pubblicata dal ramo `gh-pages`, che il workflow riscrive a ogni giro. Se un giorno non si aprisse, controlla *Settings → Pages*: **Deploy from a branch**, ramo `gh-pages`, cartella `/ (root)`.

Per installarla sul telefono apri `https://simonelucani.github.io/Fanta/` e aggiungila alla schermata Home: su iPhone, in Safari, *Condividi → Aggiungi alla schermata Home*; su Android, in Chrome, *⋮ → Aggiungi a schermata Home*. Si apre come una app e mostra l'ultimo consiglio anche senza rete.

**Ogni settimana**: carica il nuovo export della rosa di Leghe nella cartella `rosa/` del repository. Dal telefono puoi usare il link *Carica un nuovo export della rosa* in fondo alla pagina. Il consiglio si ricalcola da solo. Per aggiornarlo subito, usa il link *Aggiorna adesso* in fondo alla pagina.

Il repository è pubblico, quindi anche la pagina lo è: chi ha il link vede la tua formazione. La chiave di The Odds API invece resta segreta.

## Sul computer

### La prima volta

1. Installa [Python](https://www.python.org/downloads/) (versione 3.10 o successiva). Su Windows spunta "Add Python to PATH" durante l'installazione.
2. Apri un terminale nella cartella del progetto e installa le librerie:

   ```bash
   python -m pip install -r requirements.txt
   ```

3. Metti l'export della rosa di Leghe Fantacalcio nella cartella `rosa/` (vedi sotto).
4. (Consigliato) Metti la chiave di The Odds API nel file `chiave_odds_api.txt` nella cartella del progetto (vedi "Le quote dei bookmaker").

### Ogni giornata

```bash
python -m fanta
```

Opzioni utili:

| Opzione | Cosa fa |
|---|---|
| `--dettagli` | mostra anche la tabella di tutta la rosa, con le stime per ogni giocatore |
| `--aggiorna` | riscarica tutti i dati, ignorando la cache (utile a ridosso delle partite) |
| `--simulazioni 10000` | meno simulazioni (default 40.000): più veloce, ma meno preciso |
| `--rosa file.csv` | usa un file della rosa diverso dal più recente in `rosa/` |
| `--senza-quote` | non usa le quote dei bookmaker (e non consuma crediti di The Odds API) |
| `--pagina sito` | scrive anche la pagina web (quella del telefono) nella cartella `sito/` |
| `--quote-ogni 12` | riscarica le quote solo se le ultime hanno più di 12 ore (default 6) |
| `--quote-giorni-prima 2` | scarica le quote solo negli ultimi 2 giorni prima della giornata (default 4) |

I dati scaricati restano in cache per un po' (probabili formazioni 30 minuti, statistiche e quote 6 ore), così puoi rilanciarlo più volte senza attese.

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

## Le quote dei bookmaker

Le quote sono la stima più precisa disponibile di gol, assist e porta inviolata, quindi il programma le usa come fonte principale. Vengono da [The Odds API](https://the-odds-api.com), gratuita fino a 500 crediti al mese:

- 1X2 e Over/Under di tutte le partite, dai bookmaker europei: da qui i gol attesi di ogni squadra, e quindi porta inviolata e gol subiti;
- "segna in qualsiasi momento" e "almeno un assist" di ogni giocatore, dai bookmaker americani, solo per le partite delle squadre della tua rosa.

La chiave va nel file `chiave_odds_api.txt` nella cartella del progetto (una riga, solo la chiave), oppure nella variabile d'ambiente `ODDS_API_KEY`. Il file non viene mai salvato su GitHub.

Ogni download costa circa 2 crediti più 2 per ogni partita della rosa (circa 20–25). Per non sprecarli:
- le quote restano in cache 6 ore (sul telefono 20); `--aggiorna` le riscarica;
- non si scaricano se la prima partita della giornata è lontana (più di 4 giorni; sul telefono 2 e mezzo), né a giornata iniziata, quando la formazione è già consegnata: si usano le ultime salvate;
- se restano pochi crediti si scaricano solo le quote delle partite (2 crediti), non quelle dei marcatori.

Il programma mostra i crediti rimasti. Senza chiave, o con i crediti finiti, funziona lo stesso senza quote e te lo dice negli avvisi.

Come vengono usate:
- dalle quote si toglie il margine del bookmaker: le probabilità 1X2 e Over/Under sono normalizzate, e i gol attesi di tutti i giocatori quotati di una squadra vengono riportati ai gol attesi della squadra secondo 1X2 e Over/Under;
- i gol attesi delle squadre pesano per l'80% le quote e per il 20% il modello da statistiche;
- gol e assist dei giocatori pesano per il 75% le quote e per il 25% il modello (xG, xA e fantamedia di Leghe), così un giocatore che i bookmaker non quotano bene non viene stravolto.

## Come ragiona

1. **Probabili formazioni** da [SOS Fanta](https://www.sosfanta.com/lista-formazioni/probabili-formazioni-serie-a/): la probabilità che ogni giocatore parta titolare, i ballottaggi, gli indisponibili e chi è in dubbio. Per chi non parte titolare si stima anche la probabilità di entrare e prendere voto.
2. **Voto medio** da titolare: la Media Voto di Leghe, avvicinata a un voto di partenza (media del ruolo corretta con il rating FotMob, confrontato con la media del suo ruolo). Su poche partite la media voto è in buona parte caso: con 12 partite pesa il 40%, con 18 metà, poi sempre di più. Medie di ruolo e peso del rating vengono dai voti delle stagioni passate (vedi sotto).
3. **Bonus medio**: la parte Fanta Media − Media Voto di Leghe, combinata con il bonus atteso dalle occasioni secondo [FotMob](https://www.fotmob.com/leagues/55/stats/serie). Gol e assist si stimano soprattutto da xG e xA, che prevedono i gol futuri meglio dei gol già fatti, e meno dai gol e assist reali. Si tolgono i malus attesi per cartellini e autogol. Con 12 partite il dato di Leghe e quello delle occasioni pesano metà ciascuno; più partite ci sono, più conta Leghe.
4. **La partita**: la forza di attacco e difesa di ogni squadra (gol e xG, fatti e subiti) e il fattore campo cambiano:
   - i gol e gli assist attesi del giocatore;
   - il voto: chi segna o fa assist prende voti più alti, chi vince un po' anche; portieri e difensori salgono con la porta inviolata e scendono con i gol subiti. Quanto vale ogni cosa, ruolo per ruolo, viene dai voti delle stagioni passate (vedi sotto). Tutto è misurato rispetto a una partita media, quindi una partita facile alza il voto atteso e una difficile lo abbassa;
   - per i portieri: gol subiti, porta inviolata e rigori parati.
5. **Quote dei bookmaker**: gol attesi delle squadre, gol e assist dei giocatori vengono spostati verso le quote (vedi sopra).
6. **Simulazione**: simula 40.000 volte la giornata (gol delle squadre, chi gioca, gol, assist, cartellini, voti) e applica le regole della lega: sostituzioni, switch, modificatore. I gol e gli assist di ogni giocatore vengono dai gol della sua squadra nella stessa simulazione: non segna mai più della squadra, e quando la squadra vince largo è più facile che abbia segnato.
7. **Scelta**: per ogni modulo cerca la formazione e lo switch con la media più alta. Sui due moduli migliori rifinisce: prova anche a cambiare due titolari insieme (ad esempio due difensori legati dal modificatore), rifà da capo lo switch e sceglie l'ordine della panchina provandolo sulla simulazione. Poi sceglie il modulo migliore. Un titolare vale "probabilità che giochi × quanto fa" più "probabilità che non giochi × quanto fa chi entra al suo posto": per questo un giocatore incerto ma forte può convenire, se dietro c'è una riserva sicura. Chi ha meno del 40% di probabilità di partire titolare va tra gli 11 (senza uno switch su di lui) solo se fa guadagnare almeno 0,15 punti: altrimenti "vale" quasi come la riserva che entra al suo posto, e si preferisce chi gioca.

I valori usati sono in cima a `fanta/modello.py` e `fanta/simulazione.py`, con una spiegazione per ognuno; quelli ricavati dai dati sono in `fanta/taratura.json`.

## I numeri, dai voti delle stagioni passate

Gli effetti sul voto in pagella e alcuni pesi non sono scelti a mano. Vengono da **38.633 voti ufficiali** di Fantacalcio.it (stagioni 2021-22 → 2024-25), uniti ai risultati delle partite e alle statistiche FotMob delle stesse stagioni. Lo script `strumenti/taratura.py` li ricalcola e li salva in `fanta/taratura.json`.

Cosa si ricava:

- **Di quanto si muove il voto**, ruolo per ruolo, confrontando ogni voto con la media dello stesso giocatore nella stessa stagione:
  - il primo gol vale circa +1 (+0,9 per un difensore, +1,07 per un attaccante), un assist circa +0,5, un'espulsione circa −1, un rigore parato +0,8 al portiere;
  - la porta inviolata vale +0,14 al portiere e +0,2 ai difensori; ogni gol subito oltre il primo −0,16 al portiere e −0,22 ai difensori;
  - vittoria e sconfitta solo ±0,05.

  Prima usavo valori scelti a mano: troppo alti per il risultato e per i portieri, troppo bassi per assist e gol oltre il primo.
- **Quanto varia il voto per tutto il resto**: circa ±0,45 per i portieri e ±0,32 per gli attaccanti. I voti dei compagni di squadra si muovono insieme quasi solo per il risultato, che la simulazione già lega.
- **Voto medio per ruolo**: portieri 6,17, difensori 5,90, centrocampisti 6,02, attaccanti 6,08.
- **Partita**:
  - un rigore ogni 6 partite per squadra, parato una volta su 6;
  - 0,63 assist per gol;
  - in casa si segna l'8% in più della media, in trasferta l'8% in meno.
- **Rating FotMob**: un punto di rating in più sposta il voto di partenza di +0,3 per difensori e centrocampisti, +0,4 per gli attaccanti e solo +0,1 per i portieri, il cui rating dice poco sul voto. Il rating si confronta con la media del ruolo: i portieri hanno su FotMob rating più bassi degli altri ruoli, e prima sembravano tutti sotto la media.

**Verifica** su stagioni tenute da parte. I numeri sono stimati su 2021-22 e 2022-23 e controllati sui 17.169 voti del 2023-24 e 2024-25. La tabella dà l'errore sul singolo voto in meno rispetto alla sola media del ruolo:

| Previsione del voto | Errore in meno |
|---|---|
| Media Voto del giocatore, con il peso del programma (18 partite) | 2,3% |
| … + la partita, con i numeri scelti a mano di prima | 0,9% |
| … + la partita, con i numeri dai dati | 2,9% |
| Modello lineare addestrato sugli stessi dati | 3,75% |
| Gradient boosting (apprendimento automatico) | 2,7% |

Il rating FotMob, provato a parte con quello della stagione prima, toglie un altro 0,4-0,9% di errore (difensori da 2,4% a 2,8%, centrocampisti da 3,1% a 3,6%, attaccanti da 2,4% a 3,4%). I pesi del rating sono quelli che in questa prova sbagliano meno.

Cosa dicono questi numeri:

- Il voto di una singola partita è in gran parte imprevedibile: anche il modello migliore spiega pochi punti percentuali. Per questo conta soprattutto avere giusti i numeri di base.
- Con i numeri dai dati la simulazione fa quasi quanto il modello lineare. Con quelli scelti a mano, invece, il contesto della partita peggiorava la previsione.
- Il gradient boosting, il classico modello di apprendimento automatico per dati come questi, fa peggio: con un segnale così debole impara anche il rumore.
- La Media Voto rende al meglio con 12-18 partite di peso: il 40% con 12 partite è confermato.

Math&Sport, che analizza le partite con il tracciamento video, non pubblica i suoi dati. Le statistiche avanzate accessibili sono quelle di FotMob (xG, xA, rating), già usate.

Per rifare la taratura (serve `openpyxl`, solo per questo script):

```bash
pip install openpyxl
python strumenti/taratura.py
```

Lo script scarica i dati con git in una cartella temporanea: i file dei voti vengono dal repository pubblico [LMRuggiero/storicovoti](https://github.com/LMRuggiero/storicovoti) e sono di Fantacalcio.it, per uso personale. Nel repository restano solo i coefficienti. Con `--confronta-ml` rifà anche il confronto con lineare e gradient boosting (serve `scikit-learn`).

### Come leggere il risultato

- **Titolare**: probabilità che parta titolare secondo SOS Fanta. Il massimo che SOS Fanta assegna è 95%.
- **FV se gioca**: fantavoto medio quando prende voto.
- **FV atteso**: fantavoto medio contando anche le volte in cui non gioca (che valgono 0).
- **Gol, Assist, Porta inv.** (con `--dettagli`): probabilità che in questa giornata il giocatore segni almeno un gol, faccia almeno un assist o, per i portieri, prenda il bonus porta inviolata. Tengono già conto della probabilità che giochi.
- **Quota gol, Quota assist** (con `--dettagli`): probabilità secondo i bookmaker, senza margine, se il giocatore gioca da titolare. "-" se non è quotato.
- **Punteggio atteso**: media della formazione, modificatore compreso. Le sostituzioni dalla panchina sono già conteggiate.
- **Gol al fantacalcio**: gol attesi con le soglie della lega (primo gol a 66 punti, poi uno ogni 6; si cambiano in `lega.json`) e probabilità di farne 0, 1, 2, 3, 4 o più. Solo informativo: la formazione consigliata resta quella con più punti attesi.
- **Panchina**: ordine di ingresso per ogni ruolo. Di solito prima vengono i giocatori che, quando prendono voto, rendono di più.

- **Scelte quasi equivalenti**: i cambi di un titolare (stesso modulo, con lo switch migliore per quel cambio) che costano meno di 0,3 punti. Differenze così piccole sono entro il margine di incertezza: puoi scegliere tu. Ci sono solo giocatori con almeno il 40% di probabilità di partire titolari.

## Limiti attuali

- Media Voto e Fanta Media vanno aggiornate scaricando un nuovo export da Leghe: non posso leggerle in automatico, perché Fantacalcio.it blocca le richieste automatiche.
- Chi tira i rigori non è noto: i rigori sono compresi negli xG e nella fantamedia, ma un cambio di rigorista non viene visto. Il malus per rigore sbagliato è compreso solo nella fantamedia di Leghe.
- Non c'è la forma recente: le medie sono sull'intera stagione. Sui dati delle stagioni passate, forma recente e stagione precedente migliorano la previsione del voto di poco (circa 0,4 punti percentuali).
- Il voto di chi entra dalla panchina (6 in media) e quanto risente del risultato non si possono verificare: nei file dei voti non ci sono i minuti giocati.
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
| `fonti/quote.py` | quote dei bookmaker da The Odds API |
| `nomi.py` | abbinamento dei nomi tra le fonti |
| `modello.py` | stima dei parametri di ogni giocatore |
| `simulazione.py` | simulazione Monte Carlo |
| `punteggio.py` | regole della lega |
| `ottimizzatore.py` | ricerca della formazione migliore |
| `taratura.py`, `taratura.json` | numeri ricavati dai voti delle stagioni passate (li crea `strumenti/taratura.py`) |
| `rapporto.py` | il risultato della giornata, usato da terminale e pagina |
| `pagina.py`, `web/` | pagina web per il telefono |
| `cli.py` | comando da terminale |
