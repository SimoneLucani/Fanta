# Fanta

Ti consiglia la formazione da schierare al fantacalcio (Classic, Leghe Fantacalcio) per la prossima giornata di Serie A, scegliendo dalla tua rosa la formazione con il **punteggio atteso più alto**.

## Sul telefono

Il consiglio si può aprire sul telefono come una app: una pagina web che GitHub aggiorna da solo, senza bisogno di tenere acceso il computer.

**Come funziona.** Ogni due ore, dalle 7:17 alle 21:17, GitHub fa partire il programma sui suoi computer (`.github/workflows/consiglio.yml`) e pubblica il risultato su `https://simonelucani.github.io/Fanta/`. Il programma riparte anche quando carichi una nuova rosa, oppure quando lo chiedi tu.

GitHub però salta spesso i giri programmati: a dicembre 2026 ne partiva circa uno su sei (2 su 12 tra il 14 e il 16 dicembre). Per questo, nei 5 giorni prima della giornata, ogni giro punta una **sveglia** (`.github/workflows/sveglia.yml`). La sveglia aspetta al massimo 5 ore e 40 minuti, poi fa partire il giro successivo, che la ripunta: basta un qualsiasi giro della settimana perché gli aggiornamenti non si fermino più fino alla giornata. Fino al 31 dicembre 2026 la finestra era di 36 ore: il giro delle 22:52 era partito 37 ore e mezza prima della giornata, GitHub ha saltato tutti i giri programmati successivi e il giorno dopo la pagina era ferma. I giri in più non consumano crediti delle quote, che hanno le loro regole (vedi "Le quote dei bookmaker"). L'ultimo giro parte **45 minuti prima della prima partita**: a quell'ora di solito ci sono già le formazioni ufficiali di quella partita, e il consiglio di quel giro è quello che resta per la giornata. La pagina dice a che ora è previsto.

**Da fare una volta sola**, dal sito di GitHub: *Settings → Secrets and variables → Actions → New repository secret*, nome `ODDS_API_KEY`, valore la chiave di The Odds API. Senza, il consiglio funziona lo stesso ma senza quote.

La pagina viene pubblicata dal ramo `gh-pages`, che il workflow riscrive a ogni giro. Se un giorno non si aprisse, controlla *Settings → Pages*: **Deploy from a branch**, ramo `gh-pages`, cartella `/ (root)`.

Per installarla sul telefono apri `https://simonelucani.github.io/Fanta/` e aggiungila alla schermata Home: su iPhone, in Safari, *Condividi → Aggiungi alla schermata Home*; su Android, in Chrome, *⋮ → Aggiungi a schermata Home*. Si apre come una app e mostra l'ultimo consiglio anche senza rete; con la rete chiede sempre al sito la versione più recente.

**Cosa mostra.** In alto entro quando consegnare la formazione, con il tempo che manca. Poi modulo, gol al fantacalcio e punti attesi, e il campo con gli 11 titolari: per ognuno il fantavoto previsto se gioca (non la media con 0 quando non gioca: quanto è probabile che giochi lo dice la percentuale sotto), partita e probabilità di partire titolare; ogni titolare è un gettone del colore del ruolo con il voto dentro, e chi ha meno del 50% ha l'anello rosso. Subito sotto c'è tutta la panchina, ruolo per ruolo in ordine di ingresso, con il fantavoto previsto se gioca e la probabilità che prenda voto; chi ha meno del 30% è sbiadito. Ogni giocatore, in campo, in panchina o nell'elenco della rosa, si può toccare: si apre la sua scheda, con il posto in formazione, in grande il fantavoto previsto se gioca e la forbice di 8 giornate su 10, la titolarità, e quanto spesso, se prende voto, fa gol, assist, ammonizione, espulsione o porta inviolata. Ci sono anche il fantavoto medio con 0 se non gioca (quello che usa la scelta della formazione), il voto in pagella previsto, i minuti da titolare, le quote, le medie di Leghe, lo stato su SOS Fanta e cosa dice FotMob (formazione probabile o ufficiale, indisponibile con il rientro previsto), con la titolarità prima e dopo l'incrocio. La scheda si chiude con la ✕, toccando fuori o trascinandola verso il basso.

**Come è organizzata.** In basso ci sono cinque schede: *Formazione* (campo, panchina e cosa inserire su Leghe), *Previsione* (punti e gol attesi, scelte quasi equivalenti, moduli a confronto), *Partite*, *Rosa* e *Altro* (avvisi, come aggiornare, dati usati; un pallino rosso segnala gli avvisi). La pagina riapre l'ultima scheda guardata. Gli avvisi importanti e l'orario di consegna restano sempre in alto, e il tasto ⟳ in alto a destra ricarica il consiglio.

**Da inserire su Leghe.** Prima della giornata, in fondo alla scheda *Formazione*, un riquadro elenca nell'ordine cosa inserire: modulo, titolari, panchina nell'ordine giusto e switch. Il tasto *Copia* copia tutto come testo, da tenere aperto mentre compili la formazione o da mandare in chat.

**A giornata iniziata** la formazione non cambia più: la pagina tiene il consiglio dell'ultimo giro prima della prima partita, quello da consegnare. Nella scheda *Com'è andata* compaiono i fantavoti veri man mano che escono i voti ufficiali (vedi "Com'è andata" più sotto). Quindi, prima di consegnare, guarda la pagina più recente: l'ultimo aggiornamento arriva 45 minuti prima della prima partita, e se manca la pagina lo segnala (vedi sotto).

**Se il consiglio cambia.** Sotto l'orario di consegna c'è scritto da quando la formazione è quella ("Formazione invariata dal…": se l'hai inserita su Leghe dopo, sei a posto). Se un giro successivo la cambia, un riquadro dice cosa cambiare rispetto a quella di prima (chi entra e chi esce, switch, ordine della panchina) e se conviene farlo. I punti attesi in più sono calcolati con i dati di adesso: sotto 0,3 punti, il margine di incertezza, puoi anche lasciarla. Le formazioni consigliate ancora prima, per la stessa giornata, sono nell'elenco del riquadro.

**Avvisi automatici.** Accanto all'orario di consegna c'è quanto manca. La pagina guarda l'ora del telefono e avvisa da sola:

- se l'ultimo aggiornamento non è arrivato 10 minuti dopo l'ora prevista;
- se nei 5 giorni prima della giornata gli aggiornamenti non sono partiti (dopo 4 ore senza giri);
- se si sono fermati da più di 6 ore e mezza.

In questi casi basta toccare *Aggiorna adesso* nell'avviso.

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
| `--simulazioni 40000` | meno simulazioni (default 200.000): più veloce, consiglio quasi sempre uguale (vedi "Quante simulazioni") |
| `--rosa file.csv` | usa un file della rosa diverso dal più recente in `rosa/` |
| `--senza-quote` | non usa le quote dei bookmaker (e non consuma crediti di The Odds API) |
| `--pagina sito` | scrive anche la pagina web (quella del telefono) nella cartella `sito/` |
| `--quote-ogni 12` | riscarica le quote solo se le ultime hanno più di 12 ore (default 6) |
| `--quote-giorni-prima 2` | scarica le quote solo negli ultimi 2 giorni prima della giornata (default 4) |
| `--prossimo-giro file.txt` | scrive nel file l'ora dell'ultimo giro utile prima della giornata (lo usa il workflow per la sveglia) |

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
- nell'ultima ora e mezza prima della prima partita si riscaricano se hanno più di un'ora: le quote si muovono con le formazioni ufficiali, e quel giro è quello che resta per la giornata. È una scarica in più a giornata;
- non si scaricano se la prima partita della giornata è lontana (più di 4 giorni; sul telefono 2 e mezzo), né a giornata iniziata, quando la formazione è già consegnata: si usano le ultime salvate;
- se restano pochi crediti si scaricano solo le quote delle partite (2 crediti), non quelle dei marcatori.

Il programma mostra i crediti rimasti. Senza chiave, o con i crediti finiti, funziona lo stesso senza quote e te lo dice negli avvisi.

Come vengono usate:
- dalle quote si toglie il margine del bookmaker: le probabilità 1X2 e Over/Under sono normalizzate, e i gol attesi di tutti i giocatori quotati di una squadra vengono riportati ai gol attesi della squadra secondo 1X2 e Over/Under;
- i gol attesi delle squadre pesano per l'80% le quote e per il 20% il modello tattico delle partite (vedi sotto): sulle stagioni passate questa miscela prevede come le sole quote o un po' meglio;
- gol e assist dei giocatori pesano per il 50% le quote e per il 50% il modello (xG, xA e fantamedia di Leghe), così un giocatore che i bookmaker non quotano bene non viene stravolto.

### Quanto pesano le quote dei marcatori

Fino a dicembre 2026 pesavano il 75%, scelto a mano: non ci sono quote storiche dei marcatori per verificarlo. Per questo, a ogni giro prima della giornata, il programma salva le quote usate per il consiglio: partite e marcatori di tutti i giocatori quotati, non solo quelli della rosa. Le salva in `.cache/quote_al_blocco.json`, solo nella cache come le probabili, e resta la versione dell'ultimo giro prima della prima partita.

La prima verifica (`strumenti/peso_quote.py`) usa le giornate 15 e 16 del 2026-27, di cui c'erano in cache le quote dei giocatori scaricate prima delle partite (Lazio-Roma è esclusa: le quote sono state scaricate a partita iniziata). Per ogni partita il modello è rifatto con i soli dati di prima della giornata. Su 356 titolari quotati, con 44 che hanno segnato e 16 che hanno fatto assist (sui 178 quotati per gli assist):

| Peso delle quote | Gol | Assist |
|---|---|---|
| 0% (solo modello) | +0,75 | +0,59 |
| 25% | **+1,27** | +0,51 |
| 50% | +0,97 | +0,31 |
| 75% (prima) | 0 | 0 |
| 100% (solo quote) | −1,81 | −0,46 |

(log-verosimiglianza totale rispetto al 75%: più alta è meglio.) Anche nell'ordinare i giocatori, da chi ha più probabilità di segnare a chi ne ha meno, il modello fa come le quote: chi ha segnato stava più in alto di chi non ha segnato il 78% delle volte con il modello e il 76% con le quote. Due giornate però sono poche: ricampionando le partite, il peso migliore per i gol sta 8 volte su 10 tra 0 e 0,7, e per gli assist può essere qualsiasi. Il peso passa quindi al 50%, a metà strada, e si rifà la verifica quando ci sono più giornate (le quote al blocco servono a questo). La differenza sul consiglio è piccola: i bookmaker e il modello partono dagli stessi numeri (xG, rigori, minuti).

## Come ragiona

1. **Probabili formazioni** da [SOS Fanta](https://www.sosfanta.com/lista-formazioni/probabili-formazioni-serie-a/): la probabilità che ogni giocatore parta titolare, i ballottaggi, gli indisponibili e chi è in dubbio. Per chi non parte titolare si stima anche la probabilità di entrare e prendere voto. Le percentuali di SOS Fanta vengono corrette con quanto ci hanno preso nelle giornate già giocate (vedi "Quanto ci prendono le probabili") e incrociate con formazioni e indisponibili di FotMob (vedi "SOS Fanta e FotMob insieme").
2. **Voto medio** da titolare: la Media Voto di Leghe, avvicinata a un voto di partenza (media del ruolo corretta con il rating FotMob, confrontato con la media del suo ruolo). Su poche partite la media voto è in buona parte caso: con 12 partite pesa il 40%, con 18 metà, poi sempre di più. Medie di ruolo e peso del rating vengono dai voti delle stagioni passate (vedi sotto).
3. **Bonus medio**: gol e assist attesi dalle occasioni secondo [FotMob](https://www.fotmob.com/leagues/55/stats/serie), con questi pesi: 90% xG e xA, 10% gol e assist già fatti. Contano anche i numeri della stagione precedente, con tutti i suoi minuti, e per chi ha giocato poco la media del ruolo. Si tolgono i malus attesi per cartellini e autogol. La parte Fanta Media − Media Voto di Leghe pesa poco, circa il 13% con 15 partite, perché conta i gol già fatti. Tutti questi pesi vengono dai voti delle stagioni passate (vedi "Gol e assist attesi" più sotto).
4. **La partita**: i gol attesi di ogni squadra vengono dal modello tattico delle partite (vedi sotto). Il modello usa quanto ogni squadra crea e concede (xG, grandi occasioni, tiri e tocchi in area), il suo stile di gioco (possesso, pressing, campo occupato, duelli aerei) e il fattore campo. I gol attesi cambiano:
   - i gol e gli assist attesi del giocatore;
   - il voto: chi segna o fa assist prende voti più alti, chi vince un po' anche; portieri e difensori salgono con la porta inviolata e scendono con i gol subiti. Quanto vale ogni cosa, ruolo per ruolo, viene dai voti delle stagioni passate (vedi sotto). Tutto è misurato rispetto a una partita media, quindi una partita facile alza il voto atteso e una difficile lo abbassa;
   - per i portieri: gol subiti, porta inviolata e rigori parati.
5. **Quote dei bookmaker**: gol attesi delle squadre, gol e assist dei giocatori vengono spostati verso le quote (vedi sopra).
6. **Simulazione**: simula 200.000 volte la giornata (gol delle squadre, chi gioca, gol, assist, cartellini, voti) e applica le regole della lega: sostituzioni, switch, modificatore. I gol e gli assist di ogni giocatore vengono dai gol della sua squadra nella stessa simulazione: non segna mai più della squadra, e quando la squadra vince largo è più facile che abbia segnato.
7. **Scelta**: per ogni modulo cerca la formazione e lo switch con la media più alta. Sui due moduli migliori rifinisce: prova anche a cambiare due titolari insieme (ad esempio due difensori legati dal modificatore), rifà da capo lo switch e sceglie l'ordine della panchina provandolo sulla simulazione. Poi sceglie il modulo migliore. La ricerca usa le prime 50.000 giornate simulate; le scelte finali (il modulo tra i migliori, lo switch, i cambi di un titolare, l'ordine della panchina e le alternative) si rifanno su tutte le 200.000. Un titolare vale "probabilità che giochi × quanto fa" più "probabilità che non giochi × quanto fa chi entra al suo posto": per questo un giocatore incerto ma forte può convenire, se dietro c'è una riserva sicura. Chi ha meno del 40% di probabilità di partire titolare va tra gli 11 (senza uno switch su di lui) solo se fa guadagnare almeno 0,15 punti: altrimenti "vale" quasi come la riserva che entra al suo posto, e si preferisce chi gioca.

I valori usati sono in cima a `fanta/modello.py` e `fanta/simulazione.py`, con una spiegazione per ognuno; quelli ricavati dai dati sono in `fanta/taratura.json`.

## Com'è andata

A ogni giro prima della prima partita, il programma salva il consiglio: formazione, panchina, switch e punti previsti. Lo salva nello storico, `.cache/storico.json`. Sul telefono lo storico è anche nella pagina pubblicata (`storico.json`): se i dati salvati da GitHub si perdono, il workflow lo riprende da lì.

**A giornata iniziata la formazione resta quella salvata.** Va consegnata prima della prima partita, e le partite già giocate non devono cambiarla. Ricalcolarla a giornata in corso darebbe un consiglio diverso da quello che si poteva seguire. Le quote, ad esempio, non si scaricano più, e SOS Fanta mostra già le formazioni ufficiali. Se il consiglio non era stato salvato (ad esempio se il programma non è partito prima della giornata), la pagina lo dice: la formazione è ricalcolata e serve solo come confronto.

Poi, con i **voti ufficiali di Leghe Fantacalcio**, il programma fa il resoconto. I voti li legge dagli articoli "I voti di ... al fanta" di [SOS Fanta](https://www.sosfanta.com/voti-fantacalcio/), che li pubblica dopo ogni partita. Il resoconto mostra:

- i punti veri della formazione consigliata, con le regole della lega: switch, sostituzioni dalla panchina, modificatore, malus per rigore sbagliato. Durante la giornata sono i punti finora, e i posti che aspettano ancora la partita sono segnati;
- i punti previsti prima della giornata, con l'intervallo in cui cadono 8 volte su 10;
- a giornata finita, la formazione migliore **col senno di poi**: la formazione con più punti tra quelle possibili, sapendo già i voti;
- lo **storico** delle giornate: punti fatti, previsti e massimo. Dopo qualche giornata dice se il programma prevede giusto in media.

Il resoconto si aggiorna finché ci sono i voti di tutte le partite, o al massimo fino a 3 giorni dopo l'ultima (ad esempio per una partita rinviata).

## Il modello delle partite

I gol attesi di ogni squadra non vengono più da una formula semplice (gol e xG della stagione, più il fattore campo). Vengono da un modello costruito sui numeri tattici di ogni partita di Serie A già giocata. È l'idea di Math&Sport, che però lavora con dati di tracciamento video non pubblici. Qui si usano le statistiche pubbliche di [FotMob](https://www.fotmob.com/leagues/55/fixtures/serie), partita per partita. Dai gol attesi vengono esiti, porta inviolata e gol subiti; i gol attesi muovono anche gol, assist e voto dei giocatori.

**I numeri di ogni squadra**, a partita, sia quelli fatti sia quelli concessi all'avversaria:

- gol, xG senza rigori, rigori, grandi occasioni, tiri in area, tocchi in area;
- stile di gioco:
  - possesso palla;
  - pressing (PPDA: passaggi lasciati fare all'avversaria nella sua metà campo per ogni contrasto, intercetto o fallo; più è basso, più la squadra pressa);
  - campo occupato (la quota dei passaggi giocati nella metà campo avversaria);
  - duelli aerei vinti.

Ogni numero si confronta con la media della Serie A della stagione in corso, perché gol e tiri cambiano molto da una stagione all'altra. La stagione precedente della squadra vale come 8 partite: all'inizio conta molto, poi sempre meno. Le neopromosse partono dai numeri tipici di una neopromossa al primo anno: ad esempio l'80% dei gol fatti di una squadra media e il 122% di quelli subiti.

**Il modello**: una regressione di Poisson che, dai numeri delle due squadre e dal fattore campo, dà i gol attesi di ognuna. È stimata su 1.901 partite, dal 2021-22 al 2025-26. Per ogni partita usa i numeri che le squadre avevano il giorno prima, come fa il programma. I coefficienti sono in `fanta/tattica.json`.

Cosa conta:

- soprattutto quanto la squadra arriva in area (tocchi e tiri in area, grandi occasioni, xG) e quanto l'avversaria ne concede;
- lo stile aggiunge un po' di precisione: a parità di occasioni segna di più chi tiene palla, occupa la metà campo avversaria e vince i duelli aerei. Serve però stimare il modello su almeno tre stagioni: con una o due, lo stile peggiora la previsione;
- i gol già fatti contano meno delle occasioni create e concesse, perché in buona parte sono caso.

Le varianti provate e scartate:

- dare più peso alle ultime partite, cioè alla forma recente: prevede peggio della media di tutta la stagione;
- la correzione di Dixon-Coles per i risultati con pochi gol: quasi nulla in Serie A.
- dare più peso ai gol veri di una squadra, per premiare chi è "concreto" (dicembre 2026, pensando al Milan: 31 gol con 24,5 xG in 15 partite). Il modello dà già ai gol fatti più peso che agli xG senza rigori (0,12 contro 0,07, più tiri e tocchi in area). Moltiplicando quel peso per 1,5, 2 o 3, sulle stagioni 2023-24, 2024-25 e 2025-26 la previsione peggiora o resta uguale. Migliora solo sulle 150 partite di questa stagione, quindi l'effetto netto è nullo. Su tutte le squadre dal 2021 al 2026, il segnare più degli xG nella prima metà di stagione si ripete nella seconda solo in minima parte (correlazione 0,13). Lo stesso Milan è passato da +0,2 gol a partita sopra gli xG nel 2023-24 a −0,2 nel 2025-26. In più, nel programma il modello pesa solo il 20%: il resto sono le quote, che la concretezza la vedono già.

**Verifica** su stagioni tenute da parte. Per ogni stagione di prova, il modello è stimato solo sulle stagioni precedenti. Le sue previsioni sono confrontate con la formula di prima e con le quote 1X2 e Over/Under dei bookmaker. Le quote vengono da football-data.co.uk, tramite il repository pubblico [xgabora/Club-Football-Match-Data-2000-2025](https://github.com/xgabora/Club-Football-Match-Data-2000-2025). Per gli errori, più basso è meglio.

| Stagione di prova | Errore | Formula di prima | Modello tattico | Quote dei bookmaker |
|---|---|---|---|---|
| 2024-25 | esito 1X2 (RPS) | 0,1951 | 0,1872 | 0,1842 |
| 2024-25 | porta inviolata (Brier) | 0,1903 | 0,1839 | 0,1816 |
| 2025-26 | esito 1X2 (RPS) | 0,2065 | 0,1971 | 0,1967 |
| 2025-26 | porta inviolata (Brier) | 0,2101 | 0,2024 | 0,2016 |
| 2026-27, prime 148 partite | esito 1X2 (RPS) | 0,2043 | 0,1930 | – |
| 2026-27, prime 148 partite | porta inviolata (Brier) | 0,1780 | 0,1720 | – |

Rispetto alla formula di prima, il modello chiude circa l'85% della distanza dalle quote dei bookmaker. Lo stesso vale per la probabilità dei gol veri (log-verosimiglianza per squadra e partita):

- 2024-25: −1,4059 la formula di prima, −1,3796 il modello, −1,3708 le quote;
- 2025-26: −1,3945, −1,3679 e −1,3684: il modello fa come le quote.

La miscela del programma, 80% quote e 20% modello, fa −1,3711 nel 2024-25 e −1,3671 nel 2025-26: come le sole quote o un po' meglio.

### La Serie A di quest'anno segna di più

Prova di dicembre 2026, dopo Frosinone–Lazio 2-6 e Lecce–Inter 1-5: il modello pesa troppo le stagioni passate? Dalle partite FotMob:

| Stagione | Gol a partita | xG a partita | 1 / X / 2 | Over 2,5 | 1-1 |
|---|---|---|---|---|---|
| 2022-23 | 2,57 | 2,56 | 42 / 26 / 31% | 46% | 14,2% |
| 2023-24 | 2,61 | 2,53 | 42 / 29 / 29% | 49% | 13,4% |
| 2024-25 | 2,56 | 2,45 | 40 / 28 / 32% | 48% | 13,9% |
| 2025-26 | 2,43 | 2,53 | 39 / 26 / 35% | 46% | 9,7% |
| 2026-27, prime 152 partite | **3,12** | **3,09** | 47 / 19 / 34% | **61%** | 7,9% |

Quest'anno si segna il 28% in più, e anche gli xG salgono: non è fortuna. Nella seconda metà delle partite giocate, la media sale ancora, da 3,00 a 3,24.

Il modello tattico usa già la media gol della stagione in corso, ma quella media entra con un coefficiente stimato sulle stagioni passate di 0,48. Quindi un campionato che segna il 28% in più alza le previsioni solo di circa il 13%. Sulle partite di quest'anno il modello prevedeva 2,78 gol a partita contro 3,12 veri.

**Correzioni provate**, sulla stagione in corso e, per controllo, sulle due precedenti. Ogni stagione di prova usa un modello stimato solo sulle stagioni prima. I numeri sono la log-verosimiglianza dei gol, per squadra e partita: più alta è meglio.

| Variante | 2024-25 | 2025-26 | 2026-27 |
|---|---|---|---|
| modello attuale | −1,3795 | −1,3678 | −1,5088 |
| stagione precedente pari a 4 o 2 partite invece di 8 | −1,3795 | −1,3671 / −1,3674 | −1,5095 / −1,5124 |
| solo la stagione in corso | – | −1,3704 | −1,5287 |
| più peso alle ultime partite (emivita 6 o 10) | – | −1,3744 / −1,3721 | −1,5089 / −1,5086 |
| livello della lega con coefficiente 1 | −1,3796 | −1,3682 | −1,5066 |
| **gol attesi corretti con i gol veri della stagione** (fiducia 200 gol) | −1,3795 | −1,3677 | **−1,5040** |

Usare solo i numeri di quest'anno peggiora: con 15 partite per squadra ci sono troppo poche partite, e la stagione scorsa serve ancora. Funziona invece correggere il livello. Il modello rifà le previsioni delle partite già giocate della stagione e moltiplica i gol attesi per (gol veri + 200) / (gol previsti + 200). Con 50, 100 o 400 gol di fiducia va un po' peggio nelle stagioni concluse.

Quest'anno la correzione vale x1,07: prima di Frosinone–Lazio, 460 gol veri contro 416 previsti in 150 partite. Il modello prevede così 2,93 gol a partita e l'Over 2,5 al 56%, contro il 52% di prima e il 61% vero. Nelle stagioni concluse la correzione è quasi neutra; nel 2025-26, quando si segnava meno, riporta i gol previsti da 2,55 a 2,44 a partita contro 2,43 veri. Si rifà con `strumenti/tattica.py`, voce `modello_tattico_corretto`; il parametro è `fiducia_livello` in `fanta/tattica.json`.

**Le quote, che nel programma pesano l'80%, restano come sono.** Anche loro seguono i cambi di livello con un po' di ritardo: nel 2022-23 i gol calarono e nella prima metà della stagione le quote ne prevedevano ancora 2,77 a partita contro 2,59 veri. Correggerle allo stesso modo con i gol veri, però, peggiora la previsione in 4 stagioni su 5 dal 2021-22 al 2025-26: chi fa le quote sa già quanto fidarsi delle prime giornate. Per la stagione in corso non ci sono quote storiche; da dicembre 2026 il programma le salva a ogni giornata (`quote_al_blocco.json`) e dopo qualche giornata si potrà controllare.

**Frosinone–Lazio** era già la partita con più gol attesi della giornata 16: 3,5, contro una media di circa 2,9 previsti a partita. Nelle 15 partite prima, quelle del Frosinone avevano fatto 4,1 gol di media e quelle della Lazio 3,1. Un 2-6, otto gol, resta comunque raro: il modello dava alla Lazio l'1,3% di segnarne almeno 6. La partita ha avuto 2,7 xG per parte, e la Lazio ha trasformato quasi tutto.

**Nella pagina**, la sezione *Analisi delle partite* mostra per ogni partita:

- gol attesi, probabilità di 1, X e 2, i 3 risultati esatti più probabili e porta inviolata. Un solo risultato dice poco: il più probabile ha di solito appena il 10-12%, e con squadre vicine è quasi sempre 1-1;
- i gol attesi secondo il modello e secondo le quote;
- da quale fase di gioco arrivano i gol attesi: azione, contropiede, palla inattiva e rigori;
- i numeri delle due squadre, con la posizione in Serie A;
- qualche osservazione dove i numeri delle due squadre si incrociano di più, ad esempio una squadra forte sui calci piazzati contro una difesa che ne concede tanti.

Da terminale la tabella *Partite* mostra le partite dei tuoi giocatori; con `--dettagli` mostra tutte le partite e le osservazioni.

Le partite si scaricano dalle pagine pubbliche di FotMob, una volta sola: la prima volta servono alcuni minuti, poi restano nella cache (`.cache/partite`). Per rifare la stima (la prima volta servono 15-20 minuti per scaricare le stagioni passate):

```bash
python strumenti/tattica.py
python strumenti/tattica.py --quote Matches.csv
```

Con `--quote` lo script rifà anche il confronto con le quote dei bookmaker. `Matches.csv` è il file del repository xgabora. Nel repository del programma si salvano solo i coefficienti, non i dati delle partite né le quote.

## I numeri, dai voti delle stagioni passate

Gli effetti sul voto in pagella e alcuni pesi non sono scelti a mano. Vengono da **38.633 voti ufficiali** di Fantacalcio.it (stagioni 2021-22 → 2024-25), uniti ai risultati delle partite e alle statistiche FotMob delle stesse stagioni. Lo script `strumenti/taratura.py` li ricalcola e li salva in `fanta/taratura.json`.

Cosa si ricava:

- **Di quanto si muove il voto**, ruolo per ruolo, confrontando ogni voto con la media dello stesso giocatore nella stessa stagione:
  - il primo gol vale circa +1 (+0,9 per un difensore, +1,07 per un attaccante), un assist circa +0,5, un'espulsione circa −1, un rigore parato +0,8 al portiere;
  - la porta inviolata vale +0,14 al portiere e +0,2 ai difensori; ogni gol subito oltre il primo −0,16 al portiere e −0,22 ai difensori;
  - vittoria e sconfitta solo ±0,05.

  Prima usavo valori scelti a mano: troppo alti per il risultato e per i portieri, troppo bassi per assist e gol oltre il primo.
- **Quanto varia il voto per tutto il resto**: circa ±0,45 per i portieri e ±0,32 per gli attaccanti. I voti dei compagni di squadra si muovono insieme quasi solo per il risultato, che la simulazione già lega: oltre il risultato la correlazione è 0,035.
- **Voto medio per ruolo**: portieri 6,17, difensori 5,90, centrocampisti 6,02, attaccanti 6,08.
- **Partita**:
  - un rigore ogni 6 partite per squadra, parato una volta su 6;
  - 0,63 assist per gol;
  - in casa si segna l'8% in più della media, in trasferta l'8% in meno.
- **Titolari e subentrati**: unendo i voti alle formazioni e ai minuti delle partite FotMob delle stesse stagioni (42.476 voti abbinati):
  - un titolare resta senza voto solo nello 0,4% dei casi (prima la simulazione usava il 2%, scelto a mano);
  - chi entra dalla panchina e prende voto ha 5,9 senza eventi personali (prima 6) e risente del risultato la metà dei titolari, come prima;
  - fa però circa 2,4 volte i gol, 2,2 volte gli assist e 3 volte i cartellini che farebbe in 20 minuti al ritmo che ha da titolare. Gioca in media 27 minuti, i finali di partita hanno più gol, e chi entra negli ultimi minuti prende voto soprattutto se fa qualcosa. Il rapporto è stabile: 2,25 sui gol nel 2021-23, 2,55 nel 2023-25.
- **Gol e assist attesi** (sezione `bonus`): ogni presenza a voto di un giocatore di movimento, 39.705 in tutto, prevista con i numeri FotMob della stagione fino alla partita prima e con quelli della stagione precedente:
  - medie di ruolo a 90 minuti: gol 0,05 per i difensori, 0,12 per i centrocampisti e 0,34 per gli attaccanti (prima 0,38); assist 0,05, 0,10 e 0,13;
  - xG e xA pesano il 90%, gol e assist già fatti il 10% (prima 70% e 60%);
  - la stagione precedente entra con tutti i suoi minuti (prima non c'era);
  - la Fanta Media di Leghe pesa n / (n + 100) con n partite (prima n / (n + 12): metà e metà con 12 partite). Conta i gol già fatti, che dicono poco più delle occasioni.
- **Rating FotMob**: un punto di rating in più sposta il voto di partenza di +0,3 per difensori e centrocampisti, +0,4 per gli attaccanti e solo +0,1 per i portieri, il cui rating dice poco sul voto. Il rating si confronta con la media del ruolo: i portieri hanno su FotMob rating più bassi degli altri ruoli, e prima sembravano tutti sotto la media.

**Verifica** su stagioni tenute da parte. I numeri sono stimati su 2021-22 e 2022-23 e controllati sui 17.169 voti del 2023-24 e 2024-25. La tabella dà l'errore sul singolo voto in meno rispetto alla sola media del ruolo:

| Previsione del voto | Errore in meno |
|---|---|
| Media Voto del giocatore, con il peso del programma (18 partite) | 2,3% |
| … + la partita, con i numeri scelti a mano di prima | 0,9% |
| … + la partita, con i numeri dai dati | 2,9% |
| Modello lineare addestrato sugli stessi dati | 3,75% |
| Gradient boosting (apprendimento automatico) | 2,7% |

**Gol e assist attesi**, stessa verifica (pesi scelti su 2021-22 e 2022-23, controllo sulle 17.657 presenze del 2023-24 e 2024-25). Errore sul bonus della partita (3 per gol più 1 per assist) in meno rispetto alla sola media del ruolo:

| Stima di gol e assist | Errore in meno |
|---|---|
| pesi scelti a mano di prima | −0,5% (peggio della media del ruolo) |
| pesi dai dati, con la stagione precedente | 2,9% |

Con i pesi di prima, la Fanta Media e i gol già fatti mettevano nella stima più caso che informazione: il bonus atteso del singolo giocatore non faceva meglio della media del suo ruolo. Con i pesi nuovi la stima migliora in tutti i periodi della stagione, soprattutto nelle prime giornate, quando conta la stagione precedente. Nel programma però gol e assist dei giocatori quotati vengono per metà dalle quote dei bookmaker (vedi "Le quote dei bookmaker"; fino a dicembre 2026 per il 75%), quindi l'effetto si vede soprattutto su chi non è quotato. Sulla giornata 17, con gli stessi dati, gli 11 titolari non cambiano; i fantavoti attesi si spostano al massimo di 0,15 (Dimarco), e cambia solo lo switch, tra due scelte equivalenti.

Il rating FotMob, provato a parte con quello della stagione prima, toglie un altro 0,4-0,9% di errore (difensori da 2,4% a 2,8%, centrocampisti da 3,1% a 3,6%, attaccanti da 2,4% a 3,4%). I pesi del rating sono quelli che in questa prova sbagliano meno.

Cosa dicono questi numeri:

- Il voto di una singola partita è in gran parte imprevedibile: anche il modello migliore spiega pochi punti percentuali. Per questo conta soprattutto avere giusti i numeri di base.
- Con i numeri dai dati la simulazione fa quasi quanto il modello lineare. Con quelli scelti a mano, invece, il contesto della partita peggiorava la previsione.
- Il gradient boosting, il classico modello di apprendimento automatico per dati come questi, fa peggio: con un segnale così debole impara anche il rumore.
- La Media Voto rende al meglio con 12-18 partite di peso: il 40% con 12 partite è confermato.

Math&Sport, che analizza le partite con il tracciamento video, non pubblica i suoi dati. Le statistiche avanzate accessibili sono quelle di FotMob (xG, xA, rating, numeri di ogni partita), usate qui e nel modello delle partite.

Per rifare la taratura (serve `openpyxl`, solo per questo script):

```bash
pip install openpyxl
python strumenti/taratura.py
```

Lo script scarica i dati con git in una cartella temporanea: i file dei voti vengono dal repository pubblico [LMRuggiero/storicovoti](https://github.com/LMRuggiero/storicovoti) e sono di Fantacalcio.it, per uso personale. Nel repository restano solo i coefficienti. Con `--confronta-ml` rifà anche il confronto con lineare e gradient boosting (serve `scikit-learn`). Titolari, subentrati e gol e assist attesi usano anche le partite FotMob in `.cache/partite`; con `--solo-bonus` rifà solo la sezione dei gol e assist attesi e lascia il resto di `fanta/taratura.json` com'è.

### Come leggere il risultato

- **Titolare**: probabilità che parta titolare secondo SOS Fanta. Il massimo che SOS Fanta assegna è 95%.
- **FV se gioca**: fantavoto medio quando prende voto.
- **FV atteso**: fantavoto medio contando anche le volte in cui non gioca (che valgono 0).
- **Gol, Assist, Porta inv.** (con `--dettagli`): probabilità che in questa giornata il giocatore segni almeno un gol, faccia almeno un assist o, per i portieri, prenda il bonus porta inviolata. Tengono già conto della probabilità che giochi.
- **Quota gol, Quota assist** (con `--dettagli`): probabilità secondo i bookmaker, senza margine, se il giocatore gioca da titolare. "-" se non è quotato.
- **Punteggio atteso**: media della formazione, modificatore compreso. Le sostituzioni dalla panchina sono già conteggiate.
- **Gol al fantacalcio**: gol attesi con le soglie della lega (primo gol a 66 punti, poi uno ogni 6; si cambiano in `lega.json`) e probabilità di farne 0, 1, 2, 3, 4 o più. Solo informativo: la formazione consigliata resta quella con più punti attesi.
- **Partite**: gol attesi di ogni squadra (quote e modello tattico), probabilità di 1, X e 2, porta inviolata di casa e trasferta, i 3 risultati più probabili e i tuoi giocatori in quella partita.
- **Panchina**: ordine di ingresso per ogni ruolo. Di solito prima vengono i giocatori che, quando prendono voto, rendono di più.

- **Com'è andata** (a giornata iniziata): punti veri della formazione consigliata, posto per posto, con i voti ufficiali di Leghe (vedi "Com'è andata").

- **Scelte quasi equivalenti**: i cambi di un titolare (stesso modulo, con lo switch migliore per quel cambio) che costano meno di 0,3 punti. Differenze così piccole sono entro il margine di incertezza: puoi scegliere tu. Ci sono solo giocatori con almeno il 40% di probabilità di partire titolari.

## Quanto ci prendono le probabili

Il dato che pesa di più su un consiglio è chi parte titolare: un titolare che resta in panchina vale un posto vuoto o una riserva. Per questo il programma misura quanto sono affidabili le percentuali di SOS Fanta. Lo fa sulle giornate giocate, con le probabili su cui si basava il consiglio, cioè quelle dell'ultimo giro prima della prima partita:

- a ogni giro prima della giornata salva stato e percentuale di tutti i giocatori delle probabili. Le salva in `.cache/probabili_al_blocco.json`, solo nella cache, perché sono dati di SOS Fanta;
- quando escono i voti ufficiali di una partita, guarda chi è partito titolare davvero e chi è entrato dalla panchina prendendo voto (dagli stessi articoli di SOS Fanta del resoconto);
- tiene i conteggi per fascia, ad esempio "titolare 95%", "titolare 51%", "panchina 49%", "dubbio". I conteggi sono in `.cache/affidabilita.json` e anche sulla pagina pubblicata, così il workflow li riprende se la cache si perde.

Nelle giornate successive la probabilità usata è una media tra la percentuale di SOS Fanta, che vale come 40 giocatori osservati, e quello che è successo davvero. All'inizio conta soprattutto SOS Fanta. Dopo una giornata, la fascia "titolare 95%" ha già circa 160 giocatori e pesa soprattutto il dato vero. Le fasce più rare, come "titolare 60%", restano a lungo vicine a SOS Fanta. Allo stesso modo si corregge la probabilità di entrare dalla panchina di chi perde un ballottaggio (0,45) o è in dubbio (0,12).

La pagina mostra la tabella in *Dati usati → Quanto ci prendono le probabili*, da terminale con `--dettagli`.

Le probabili delle giornate passate non si recuperano: andrebbero scaricate dall'archivio di SOS Fanta, e il suo `robots.txt` chiede ai programmi di non farlo. Per questo i conteggi partono dalla giornata 16.

**Le quote dei marcatori dicono chi parte titolare?** No: provato sulla giornata 16 (dicembre 2026) e lasciato fuori. Le quote "segna in qualsiasi momento" salvate per quella giornata sono state confrontate con le probabili di SOS Fanta di prima della prima partita e con i titolari veri di FotMob. Per ogni giocatore si è misurato quanto la quota è alta rispetto ai suoi xG a partita: se i bookmaker si aspettano che giochi poco, la quota dovrebbe essere più bassa. Sulle 7 partite con quote prese prima delle formazioni ufficiali (270 giocatori, 137 titolari) SOS Fanta da sola prevede meglio che insieme alle quote (log-loss 0,370 contro 0,375, verifica lasciando fuori una partita alla volta). Anche tra i panchinari dati al 5% le quote non riconoscono chi poi parte titolare. Il motivo: i bookmaker americani quotano tutta la rosa, anche gli infortunati (Thuram al 53% e Raspadori al 33% mentre erano indisponibili), perché la scommessa è annullata se il giocatore non gioca. La quota è quindi una probabilità *se gioca*: il programma la usa così, per il ritmo di gol e assist, e la titolarità la prende da SOS Fanta.

### SOS Fanta e FotMob insieme

Da dicembre 2026 a ogni giro si leggono anche le pagine pubbliche di FotMob delle partite della giornata (una per partita, come quelle delle partite giocate). Hanno tre cose utili:

- **gli indisponibili**, anche giorni prima: infortunati con il rientro previsto, squalificati, convocati in nazionale;
- **la formazione probabile** di FotMob (del fornitore di dati Enetpulse), che di solito compare solo il giorno prima della partita;
- **la formazione ufficiale**, circa un'ora prima del calcio d'inizio. L'ultimo giro parte 45 minuti prima della prima partita, quindi ha quella delle prime partite della giornata.

Quando non c'è niente di questo, FotMob mostra la formazione dell'ultima partita giocata: non dice niente di nuovo e non si usa.

Come si incrociano con SOS Fanta:

| Cosa dice FotMob | Effetto sulla probabilità di partire titolare | Esempio da 75% |
|---|---|---|
| titolare nella formazione ufficiale | diventa certa | 100% |
| in panchina nella formazione ufficiale | zero (può ancora entrare) | 0% |
| non convocato (formazione ufficiale) | zero, e non entra | 0% |
| titolare nella probabile | sale un po' (+0,5 in log-odds) | 83% |
| fuori dalla probabile | scende un po' (−0,5) | 65% |
| in dubbio ("Doubtful", "Back in training") | scende un po' (−0,5) | 65% |
| infortunato | scende (−1,5) | 40% |
| squalificato, in nazionale | scende molto (−3) | 13% |

Per chi entra dalla panchina la probabilità scende nella stessa proporzione. Quando SOS Fanta dà titolare (almeno 50%) un giocatore che per FotMob è infortunato, squalificato o non convocato, la pagina lo scrive negli avvisi.

Gli spostamenti sono prudenti e scelti a mano, per due motivi. Le probabili di FotMob delle giornate passate non si possono recuperare: a partita finita la pagina mostra la formazione vera, e l'elenco degli indisponibili sembra ripulito di chi poi ha giocato (sulle giornate 10-16 nessuno dei 127 indisponibili ha giocato, nemmeno i 16 "in dubbio"). E SOS Fanta e FotMob leggono in gran parte le stesse notizie, quindi quando sono d'accordo non si aggiunge quasi niente. Per questo, insieme alle probabili di SOS Fanta, il programma salva cosa diceva FotMob di ogni giocatore e conta i titolari veri anche per combinazione, ad esempio "titolare 75% · FotMob fuori dalla probabile". Questi conteggi correggono gli spostamenti nello stesso modo delle percentuali di SOS Fanta (40 giocatori di peso), e la pagina li mostra in *Quanto ci prendono le probabili*, sotto la tabella di SOS Fanta.

Quanto può valere: sapere in anticipo chi gioca vale in tutto circa 0,2-0,3 punti a giornata (vedi «Quanto si può ancora migliorare»), perché la rosa intera in panchina con le sostituzioni illimitate rimedia già a quasi tutto. FotMob ne prende solo una parte: soprattutto la formazione ufficiale delle prime partite e le notizie che SOS Fanta non ha ancora. Sulla giornata 17, 11 giorni prima, FotMob dava 76 indisponibili, sulla rosa d'accordo con SOS Fanta (Berardi squalificato, Mandragora infortunato), e il consiglio non cambiava.

## Quante simulazioni

Il numero di simulazioni conta poco per la precisione: l'errore della simulazione è molto più piccolo di quello delle stime. Prova fatta sulla giornata 16, con la stessa rosa e gli stessi dati, ripetendo il calcolo con 6 semi diversi per 10.000, 40.000, 100.000 e 200.000 simulazioni (24 prove):

- tutte le 24 prove hanno scelto lo stesso modulo e gli stessi 11 titolari;
- cambiavano solo lo switch (Ghedjemis, Laurientè o Berardi con Hojlund) e, con 10.000 simulazioni, l'ordine della panchina in due prove. Rivalutate su un milione di simulazioni nuove, queste formazioni differiscono di 0,002 punti al massimo;
- i punti previsti oscillano tra una prova e l'altra di ±0,04 con 40.000 simulazioni e di ±0,01 con 200.000;
- l'incertezza vera della giornata è molto più grande: 8 volte su 10 il punteggio cade in un intervallo largo circa 16 punti.

Più simulazioni rendono quindi più **stabili** i numeri e le scelte tra opzioni equivalenti, non più giuste. Ora sono 200.000: la ricerca prova le formazioni sulle prime 50.000, poi rifà le scelte finali su tutte. Il calcolo del punteggio è anche circa 1,4 volte più veloce, con risultati identici (verificato su 224 formazioni). Così un giro completo, con i dati già scaricati, dura circa 40 secondi; con 200.000 simulazioni senza la ricerca a due fasi ne servivano circa 150 solo per la ricerca.

Cosa rende davvero più precisa la previsione, in ordine di peso:

1. **dati freschi al momento giusto**: le notizie decisive (rifinitura, conferenza stampa, formazioni ufficiali circa un'ora prima della partita) arrivano nelle ultime ore. Per questo c'è la sveglia 45 minuti prima della prima partita, con le quote dell'ultima ora;
2. **la titolarità**: è il dato più incerto, e ora si corregge con i titolari veri (vedi sopra). Pesa però poco sui punti, perché con tutta la rosa in panchina chi non gioca viene sostituito (vedi «Quanto si può ancora migliorare»);
3. **gol attesi e voti**: già tarati sulle stagioni passate (vedi più sotto).

Provate e scartate:

- le **formazioni previste di FotMob** come seconda fonte. FotMob dà una vera previsione solo per le partite più vicine; per le altre mostra l'ultimo 11 schierato. Sulla giornata 16 concordava con SOS Fanta sul 94–97% dei titolari al 95%. Le differenze erano quasi tutte sui ballottaggi al 50%, dove SOS Fanta dà già l'incertezza;
- uno **spareggio fisso tra switch equivalenti** (scegliere quello sul titolare più incerto): con semi diversi cambiava di più, non di meno, perché molti switch valgono quasi uguale.

## Quanto si può ancora migliorare

Prova sulla giornata 16 con i dati del 16 dicembre: la formazione consigliata confrontata, sulle stesse 200.000 simulazioni, con formazioni scelte sapendo di più. La scelta "sapendo prima chi gioca" e il controllo usano lo stesso metodo semplice (per ogni ruolo i migliori per fantavoto atteso, poi il modulo migliore): il valore di quell'informazione è la differenza tra le due.

| Scelta | Punti medi a giornata |
|---|---|
| formazione consigliata | 73,65 |
| controllo: scelta semplice, senza informazioni in più | 73,47 |
| scelta semplice sapendo prima chi parte titolare | 73,68 |
| col senno di poi, conoscendo tutti i voti | 80,40 |

- **Sapere in anticipo chi gioca varrebbe circa 0,2 punti a giornata** (73,68 contro 73,47). Con tutta la rosa in panchina e sostituzioni senza limiti chi non gioca viene già sostituito, e lo switch copre il caso peggiore. Anche se il "titolare 95%" di SOS Fanta valesse in realtà 85%, varrebbe circa 0,3 punti.
- **Il resto è fortuna**: col senno di poi si farebbero quasi 7 punti in più, ma sono voti e bonus che nessuno può prevedere. Con la stessa formazione, 8 giornate su 10 finiscono tra 65,5 e 82,5 punti, e circa una su dieci sotto i 66 (zero gol).
- **Scegliere per i gol al fantacalcio** (66, poi uno ogni 6) invece che per i punti dà la stessa formazione.

**Complicare la simulazione non rende di più.** Prova del 17 dicembre sulla giornata 16, con le correzioni su titolari e subentrati qui sopra: stessi 11 titolari, stesso switch, cambia solo l'ordine di due coppie in panchina, e tra le due scelte ci sono 0,00 punti. Le altre parti ancora approssimate pesano ancora meno:

- **rigori sbagliati**: un rigorista abituale ne sbaglia 0,024 a partita, cioè circa 0,09 punti a partita con l'effetto sul voto, e buona parte è già nella fantamedia di Leghe. Simularli servirebbe una fonte in più, per un effetto molto sotto la soglia di 0,3 punti che può cambiare una scelta;
- **voti dei compagni legati tra loro** oltre il risultato: correlazione 0,035, trascurabile;
- un modello di **apprendimento automatico** per il voto fa peggio della simulazione tarata (vedi la verifica qui sopra).

Questa prova non vede gli errori sistematici delle stime (percentuali di titolarità, quote, voti medi), perché usa le stesse stime per simulare. Quelli si misurano giornata dopo giornata con il resoconto "Com'è andata" e la tabella delle probabili.

## Limiti attuali

- Media Voto e Fanta Media vanno aggiornate scaricando un nuovo export da Leghe: non posso leggerle in automatico, perché Fantacalcio.it blocca le richieste automatiche.
- Chi tira i rigori non è noto: i rigori sono compresi negli xG e nella fantamedia, ma un cambio di rigorista non viene visto. Il malus per rigore sbagliato è compreso solo nella fantamedia di Leghe (vale circa 0,09 punti a partita per un rigorista, vedi «Quanto si può ancora migliorare»).
- Non c'è la forma recente: le medie sono sull'intera stagione. Sui dati delle stagioni passate, forma recente e stagione precedente migliorano la previsione del voto di poco (circa 0,4 punti percentuali).
- Il modello delle partite non sa chi gioca: un'assenza importante (un bomber infortunato) entra solo attraverso le quote dei bookmaker.
- Gli spostamenti che FotMob dà alle percentuali di SOS Fanta sono scelti a mano finché non ci sono abbastanza giornate contate (vedi «SOS Fanta e FotMob insieme»).
- Quando i gol della Serie A cambiano molto da una stagione all'altra, il modello ci mette qualche giornata a seguirli. In questa stagione si segna molto più della scorsa (1,5 gol a squadra per partita contro 1,2), e il modello prevede circa il 10% di gol in meno di quelli veri. Nella miscela con le quote, che pesano per l'80%, lo scarto pesa solo per un quinto.
- Le probabili si leggono dalla pagina di SOS Fanta, le statistiche e le partite dalle pagine di FotMob: se uno dei due siti cambia struttura, il programma avvisa e va aggiornato. Senza le partite di FotMob i gol attesi tornano alla formula semplice.
- I voti del resoconto sono quelli degli articoli di SOS Fanta appena dopo le partite: una correzione successiva di Leghe (ad esempio un assist assegnato il giorno dopo) non si vede. Un giocatore senza voto (s.v.) conta come senza voto anche se ha segnato.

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
| `fonti/partite.py` | calendario e numeri di ogni partita giocata, dalle pagine di FotMob |
| `fonti/voti.py` | voti ufficiali di Leghe Fantacalcio, dagli articoli di SOS Fanta |
| `tattica.py`, `tattica.json` | modello tattico delle partite: gol attesi, fasi di gioco, osservazioni (i coefficienti li crea `strumenti/tattica.py`) |
| `nomi.py` | abbinamento dei nomi tra le fonti |
| `modello.py` | stima dei parametri di ogni giocatore |
| `simulazione.py` | simulazione Monte Carlo |
| `punteggio.py` | regole della lega |
| `ottimizzatore.py` | ricerca della formazione migliore |
| `taratura.py`, `taratura.json` | numeri ricavati dai voti delle stagioni passate (li crea `strumenti/taratura.py`) |
| `resoconto.py` | consiglio bloccato a inizio giornata, storico e resoconto con i voti veri |
| `affidabilita.py` | quanto ci prendono le probabili di SOS Fanta, e correzione delle loro percentuali |
| `rapporto.py` | il risultato della giornata, usato da terminale e pagina |
| `pagina.py`, `web/` | pagina web per il telefono |
| `cli.py` | comando da terminale |
