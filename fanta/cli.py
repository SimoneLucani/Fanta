"""Comando da terminale: python -m fanta"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fanta import affidabilita as af
from fanta import resoconto as rs
from fanta.config import RUOLI, Regole, data_export, leggi_regole, leggi_rosa, trova_rosa
from fanta.fonti import formazioni as fm
from fanta.fonti.fotmob import scarica_stats
from fanta.fonti.partite import calendario
from fanta.fonti.quote import DOVE_CHIAVE, ErroreQuote, crediti_rimasti, registra_al_blocco, scarica_quote, verifica_chiave
from fanta.fonti.sosfanta import DUBBIO, INDISPONIBILE, Partita, scarica_probabili
from fanta.fonti.voti import scarica_voti
from fanta.taratura import TARATURA
from fanta.modello import P_TITOLARE_IN_DUBBIO, _trova_quote, costruisci
from fanta.nomi import chiave_squadra
from fanta.ottimizzatore import SOGLIA_EQUIVALENTE, Ottimizzatore, Risultato
from fanta.punteggio import calcola
from fanta.rapporto import GiornataGiocata, Rapporto, VersionePrecedente, crea, giornate_giocate, ora, testo_scelta
from fanta.rete import ErroreRete
from fanta.simulazione import simula
from fanta.tattica import PARAMETRI as PARAMETRI_TATTICA, scarica_analisi

CARTELLA = Path(__file__).resolve().parent.parent
MAX_ALTERNATIVE = 10
# Giornate simulate. Oltre una certa soglia il consiglio non cambia (vedi SIMULAZIONI_RICERCA in ottimizzatore.py):
# più simulazioni rendono più stabili i punti previsti e le scelte tra opzioni equivalenti.
SIMULAZIONI = 200_000
QUOTE_GIORNI_PRIMA = 4.0  # le quote si scaricano solo da tanti giorni prima della prima partita
# Nell'ultimo tratto prima della prima partita le quote si riscaricano se hanno più di un'ora: si muovono con le
# formazioni ufficiali, che escono circa un'ora prima di ogni partita. Costa una scarica in più a giornata.
QUOTE_ULTIMO_GIRO = timedelta(hours=1.5)
ETA_QUOTE_ULTIMO_GIRO_ORE = 1.0
# L'ultimo giro automatico prima della giornata (quello che resta come consiglio): 45 minuti prima della prima
# partita, quando di solito ci sono già le formazioni ufficiali di quella partita. Il workflow si fa svegliare a
# quell'ora (sveglia.yml) se la giornata comincia entro FINESTRA_SVEGLIA: GitHub salta spesso i giri programmati.
# La sveglia aspetta al massimo 5h40 e poi fa partire un giro, che la ripunta: dentro la finestra i giri non si fermano
# più. Con 36 ore bastava un giro partito 37 ore prima e poi nessuno dei programmati (31/12/2026) per restare senza
# aggiornamenti fino alla giornata; con 5 giorni basta un qualsiasi giro della settimana. I giri in più non costano
# crediti delle quote (hanno le loro regole) e per un repository pubblico i minuti di GitHub Actions sono gratuiti.
ANTICIPO_ULTIMO_GIRO = timedelta(minutes=45)
FINESTRA_SVEGLIA = timedelta(days=5)


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def _num(x: float | None, cifre: int = 2) -> str:
    return "-" if x is None else f"{x:.{cifre}f}"


def _tabella(righe: list[list[str]], allinea_destra: set[int]) -> str:
    larghezze = [max(len(r[c]) for r in righe) for c in range(len(righe[0]))]
    out = []
    for j, r in enumerate(righe):
        celle = [x.rjust(w) if c in allinea_destra else x.ljust(w) for c, (x, w) in enumerate(zip(r, larghezze))]
        out.append("  " + "  ".join(celle).rstrip())
        if j == 0:
            out.append("  " + "  ".join("-" * w for w in larghezze))
    return "\n".join(out)


def _fv(x: float | None) -> str:
    return "-" if x is None else f"{x:g}"


def stampa_giornata(g: GiornataGiocata, titolo: str) -> None:
    """Com'è andata una giornata: i punti veri della formazione consigliata prima della prima partita."""
    print(f"\n{titolo} · {g.titolo}\n")
    print(f"  Consiglio di {g.consiglio_del} ({g.modulo}): previsti {g.previsti:.1f} (8 volte su 10 tra {g.basso:.0f} e {g.alto:.0f})")
    r = g.resoconto
    if r is None:
        print("  Ancora nessun voto ufficiale.")
        return
    partite = "partita" if r.partite_con_voti == 1 else "partite"
    stato = "" if r.completo else f" finora ({r.partite_con_voti} {partite} su {r.partite_totali} con i voti"
    stato += "" if r.completo else (f"; {r.da_giocare} da giocare)" if r.da_giocare else ")")
    print(f"  Punti: {_fv(r.punti)}{stato}")
    righe = [["Ruolo", "Consigliato", "In campo", "FV", "Note"]]
    for p in r.posti:
        if p.come == "da giocare":
            chi = "da giocare" if p.chi == p.consigliato else f"{p.chi} (da giocare)"
        elif p.come == "nessuno":
            chi = "nessuno"
        else:
            chi = p.chi + ("" if p.come == "titolare" else f" ({p.come})")
        righe.append([p.ruolo, p.consigliato, chi, _fv(p.fantavoto), ", ".join(p.eventi)])
    print(_tabella(righe, {3}))
    if r.modificatore is not None:
        print(f"  Modificatore difesa: {'+' if r.modificatore > 0 else ''}{r.modificatore:g}")
    if r.massimo is not None:
        formazione = "; ".join(", ".join(r.formazione_massima[ruolo]) for ruolo in RUOLI if r.formazione_massima[ruolo])
        print(f"  Col senno di poi: {_fv(r.massimo)} con il {r.modulo_massimo} ({formazione})")


def stampa_storico(storico: list[GiornataGiocata]) -> None:
    con_voti = [g for g in storico if g.resoconto is not None]
    if len(con_voti) < 2:
        return
    print("\nSTORICO DEI CONSIGLI")
    righe = [["Giornata", "Fatti", "Previsti", "Col senno di poi"]]
    for g in con_voti:
        r = g.resoconto
        righe.append([g.breve, _fv(r.punti) + ("" if r.completo else "*"), f"{g.previsti:.1f}", _fv(r.massimo)])
    print(_tabella(righe, {1, 2, 3}))
    finite = [g for g in con_voti if g.resoconto.completo]
    if len(finite) < len(con_voti):
        print("  * punti finora: mancano partite o voti")
    if finite:
        fatti = sum(g.resoconto.punti for g in finite) / len(finite)
        previsti = sum(g.previsti for g in finite) / len(finite)
        print(f"  Media delle {len(finite)} giornate finite: fatti {fatti:.1f}, previsti {previsti:.1f}")


def stampa_affidabilita(r: Rapporto) -> None:
    if not r.affidabilita:
        return
    giornate = "giornata" if r.giornate_affidabilita == 1 else "giornate"
    print(f"\nQUANTO CI PRENDONO LE PROBABILI DI SOS FANTA ({r.giornate_affidabilita} {giornate})")
    righe = [["SOS Fanta", "Giocatori", "Titolari davvero", "Usata nel consiglio"]]
    for x in r.affidabilita:
        righe.append([x.fascia, str(x.giocatori), f"{100 * x.titolari:.0f}%", f"{100 * x.usata:.0f}%"])
    print(_tabella(righe, {1, 2, 3}))


def stampa(r: Rapporto, dettagli: bool) -> None:
    periodo = f" ({r.inizio_giornata} → {r.fine_giornata})" if r.inizio_giornata else ""
    print(f"\nFORMAZIONE CONSIGLIATA{periodo}\n")
    if r.bloccata:
        print(
            f"  Giornata in corso: la formazione è quella consigliata {r.storico[0].consiglio_del}, prima della prima "
            "partita, e non cambia più.\n"
        )
    elif r.ricalcolata:
        print(
            f"  Attenzione: la giornata è iniziata ({r.inizio_giornata}) e non c'è un consiglio salvato prima della "
            "prima partita. Questa formazione è ricalcolata a giornata in corso: serve solo come confronto.\n"
        )
    print(f"  Modulo {r.modulo}")
    if r.bloccata:
        print(f"  Punteggio previsto prima della giornata: {r.punteggio:.1f}  (8 volte su 10 tra {r.punteggio_basso:.0f} e {r.punteggio_alto:.0f})")
    else:
        print(f"  Punteggio atteso: {r.punteggio:.1f}  (8 volte su 10 tra {r.punteggio_basso:.0f} e {r.punteggio_alto:.0f})")
        distribuzione = " · ".join(
            f"{k}{'+' if k == len(r.distribuzione_gol_fanta) - 1 else ''}: {_pct(p)}"
            for k, p in enumerate(r.distribuzione_gol_fanta)
        )
        print(f"  Gol al fantacalcio: {r.gol_fanta_attesi:.2f} attesi  ({distribuzione})")
        if r.modificatore_medio is not None:
            print(f"  Modificatore difesa: +{r.modificatore_medio:.2f} in media (scatta nel {_pct(r.p_modificatore)} dei casi)")
        if r.rischio_meno_di_11 > 0.005:
            print(f"  Rischio di giocare in meno di 11: {_pct(r.rischio_meno_di_11)}")
        if r.versioni:
            v = r.versioni[0]
            print(f"\n  Formazione cambiata {r.invariato_dal}. Rispetto a quella consigliata dal {v.dal}: {'; '.join(v.differenze)}.")
            if v.perdita is None:
                print("  La rosa è cambiata: inserisci la formazione da capo.")
            elif v.conviene:
                print(f"  Se l'hai già inserita su Leghe, conviene aggiornarla: +{v.perdita:.2f} punti attesi.")
            else:
                print(f"  Se l'hai già inserita su Leghe, puoi anche lasciarla: vale solo {v.perdita:.2f} punti in meno.")
        elif r.invariato_dal:
            print(f"\n  Formazione invariata dal {r.invariato_dal}: se l'hai inserita dopo, sei a posto.")

    print("\nTITOLARI")
    righe = [["Ruolo", "Giocatore", "Squadra", "Partita", "Titolare", "FV se gioca", "FV atteso"]]
    for ruolo in RUOLI:
        for i in r.titolari[ruolo]:
            g = r.g(i)
            righe.append([ruolo, g.nome, g.squadra, g.partita, _pct(g.p_titolare), f"{g.fv_se_gioca:.1f}", f"{g.fv_atteso:.1f}"])
    print(_tabella(righe, {4, 5, 6}))

    if r.switch:
        print("\nSWITCH")
        for s, b in r.switch:
            print(f"  {r.g(s).nome} ⇄ {r.g(b).nome}: se {r.g(s).nome} non parte titolare, gioca {r.g(b).nome}")

    print("\nPANCHINA (in ordine di ingresso, ruolo per ruolo)")
    for ruolo in RUOLI:
        nomi = [f"{r.g(i).nome} ({_pct(r.g(i).p_voto)})" for i in r.panchina[ruolo]]
        print(f"  {ruolo}: " + (", ".join(nomi) if nomi else "-"))
    print("  (tra parentesi la probabilità che prenda voto)")

    if r.bloccata:
        stampa_giornata(r.storico[0], "COM'È ANDATA")
    else:
        print("\nALTRI MODULI: " + " · ".join(f"{m} {v:.1f}" for m, v in r.moduli))

        print(f"\nSCELTE QUASI EQUIVALENTI (meno di {SOGLIA_EQUIVALENTE:.1f} punti in meno: vanno bene anche queste)")
        if not r.alternative:
            print("  Nessuna: con questo modulo ogni cambio costa di più.")
        for s in r.alternative[:MAX_ALTERNATIVE]:
            print(f"  {testo_scelta(r, s)}: {s.differenza:+.2f}")
        if len(r.alternative) > MAX_ALTERNATIVE:
            print(f"  ... e altre {len(r.alternative) - MAX_ALTERNATIVE}")
        if r.storico:
            stampa_giornata(r.storico[0], "COM'È ANDATA")
    stampa_storico(r.storico)
    if dettagli:
        stampa_affidabilita(r)

    if r.partite:
        print("\nPARTITE (gol attesi, esiti 1 X 2, porta inviolata)")
        righe = [["Partita", "Gol attesi", "1", "X", "2", "Porta inv.", "Risultati più probabili", "Tuoi"]]
        for p in r.partite:
            miei = [n for s in (p.casa, p.trasferta) for n, _ in s.miei]
            if not dettagli and not miei:
                continue
            righe.append([
                f"{p.casa.nome} - {p.trasferta.nome}", f"{p.casa.gol_attesi:.1f} - {p.trasferta.gol_attesi:.1f}",
                _pct(p.p_casa), _pct(p.p_pareggio), _pct(p.p_trasferta),
                f"{_pct(p.casa.porta_inviolata)} / {_pct(p.trasferta.porta_inviolata)}",
                ", ".join(f"{x} {_pct(q)}" for x, q in p.risultati), ", ".join(miei),
            ])
        print(_tabella(righe, {2, 3, 4}))
        if dettagli:
            for p in r.partite:
                for nota in p.note:
                    print(f"  {p.casa.nome} - {p.trasferta.nome}: {nota}")

    if dettagli:
        print("\nTUTTA LA ROSA")
        righe = [[
            "Ruolo", "Giocatore", "Squadra", "SOS Fanta", "FotMob", "MV Leghe", "FM Leghe", "Medie da",
            "Titolare", "Prende voto", "Gol", "Assist", "Porta inv.", "Quota gol", "Quota assist", "FV se gioca", "FV atteso",
        ]]
        for g in sorted(r.giocatori, key=lambda g: (RUOLI.index(g.ruolo), -g.fv_atteso)):
            righe.append([
                g.ruolo, g.nome, g.squadra, g.nome_sos or "?", g.nome_fotmob or "?",
                _num(g.media_voto), _num(g.fanta_media), g.fonte_medie,
                _pct(g.p_titolare), _pct(g.p_voto), _pct(g.p_gol), _pct(g.p_assist), _pct(g.p_porta_inviolata),
                _pct(g.quota_gol), _pct(g.quota_assist), f"{g.fv_se_gioca:.1f}", f"{g.fv_atteso:.1f}",
            ])
        print(_tabella(righe, {5, 6, 8, 9, 10, 11, 12, 13, 14, 15, 16}))
        print(
            "  Gol, Assist, Porta inv.: probabilità che in questa giornata il giocatore segni almeno un gol, "
            "faccia almeno un assist, o (portieri) prenda il bonus porta inviolata. "
            "Tengono già conto della probabilità che giochi.\n"
            "  Quota gol, Quota assist: probabilità secondo i bookmaker (senza margine), se il giocatore gioca."
        )

    if r.avvisi:
        print("\nAVVISI")
        for a in r.avvisi:
            print(f"  - {a}")
    print()


def confronta_versioni(consiglio: rs.Consiglio, modello, mondo, regole: Regole, formazione) -> list[VersionePrecedente]:
    """Le formazioni consigliate prima per questa giornata, dalla più recente: cosa cambia rispetto a quella di adesso
    e quanti punti attesi perde chi l'ha già inserita su Leghe (con le stesse simulazioni, cioè con i dati di adesso)."""
    attuale = float(calcola(mondo, formazione, regole).totale.mean())
    versioni = []
    for v in reversed(consiglio.precedenti):
        f = rs.formazione_salvata(v, modello)
        perdita = None if f is None else max(0.0, attuale - float(calcola(mondo, f, regole).totale.mean()))
        versioni.append(VersionePrecedente(
            dal=ora(datetime.fromisoformat(v.dal)), al=ora(datetime.fromisoformat(v.al)),
            differenze=rs.differenze(v, consiglio), perdita=perdita,
            conviene=perdita is None or perdita >= SOGLIA_EQUIVALENTE,
        ))
    return versioni


def quote_da_scaricare(partite: list[Partita], adesso: datetime, giorni_prima: float) -> tuple[bool, str | None]:
    """Se conviene spendere crediti per le quote: no a giornata iniziata (la formazione è già consegnata)
    e no se la prima partita è troppo lontana (le quote dei marcatori non ci sono ancora)."""
    inizi = [p.inizio for p in partite if p.inizio]
    if not inizi:
        return True, None
    prima = min(inizi)
    if prima <= adesso:
        return False, (
            "Quote: la giornata è iniziata e la formazione è già consegnata, quindi non le riscarico "
            "(si usano le ultime salvate, se ci sono). Si aggiornano per la prossima giornata."
        )
    if prima - adesso > timedelta(days=giorni_prima):
        return False, (
            f"Quote: la prima partita è tra più di {giorni_prima:g} giorni, le quote dei marcatori non ci sono ancora. "
            "Si scaricano più avanti (per ora si usano le ultime salvate, se ci sono)."
        )
    return True, None


def eta_massima_quote(partite: list[Partita], adesso: datetime, ore: float) -> float:
    """Dopo quante ore riscaricare le quote salvate: `ore`, ma nell'ultima ora e mezza prima della giornata un'ora."""
    inizi = [p.inizio for p in partite if p.inizio]
    if inizi and timedelta(0) < min(inizi) - adesso <= QUOTE_ULTIMO_GIRO:
        return min(ore, ETA_QUOTE_ULTIMO_GIRO_ORE)
    return ore


def prossimo_giro(partite: list[Partita], adesso: datetime) -> datetime | None:
    """L'ora dell'ultimo giro utile prima della giornata, se la giornata comincia entro FINESTRA_SVEGLIA;
    None se è lontana, già iniziata o se questo è già l'ultimo giro."""
    inizi = [p.inizio for p in partite if p.inizio]
    if not inizi:
        return None
    prima = min(inizi)
    giro = prima - ANTICIPO_ULTIMO_GIRO
    if prima - adesso > FINESTRA_SVEGLIA or giro - adesso < timedelta(minutes=10):
        return None
    return giro


def stati_fotmob(probabili, formazioni: dict[tuple[str, str], fm.FormazioniPartita]) -> dict[tuple[str, str], str]:
    """Cosa dice FotMob di ogni giocatore delle probabili di SOS Fanta, per (squadra, nome) di SOS Fanta."""
    per_squadra = {}
    for p in probabili.partite:
        k = (chiave_squadra(p.casa), chiave_squadra(p.trasferta))
        f = formazioni.get(k) or formazioni.get(k[::-1])
        if f is not None:
            per_squadra[p.casa] = per_squadra[p.trasferta] = f
    stati = {}
    for x in probabili.giocatori:
        f = per_squadra.get(x.squadra)
        if f is not None:
            stato = fm.stato(f, x.squadra, x.nome)[0]
            if stato:
                stati[(x.squadra, x.nome)] = stato
    return stati


def aggiorna_resoconti(
    storico: list[rs.Voce], regole: Regole, adesso: datetime, avvisi: list[str], usa_cache: bool = True,
    affidabilita: af.Affidabilita | None = None,
) -> None:
    """Com'è andata nelle giornate iniziate: i punti veri dei consigli salvati, con i voti ufficiali già pubblicati.
    Con gli stessi voti si conta quanto ci hanno preso le probabili (`affidabilita`)."""
    for v in rs.da_aggiornare(storico, adesso):
        print("Scarico i voti ufficiali della giornata da SOS Fanta...")
        try:
            voti = scarica_voti(v.consiglio.partite_sos(), usa_cache=usa_cache)
        except Exception as e:  # il resoconto non deve mai fermare il consiglio
            voti = None
            avvisi.append(f"Voti ufficiali non disponibili ({e}): il resoconto della giornata si aggiorna al prossimo giro.")
        rs.aggiorna(v, voti, regole, adesso)
        if affidabilita is not None:
            if voti:
                af.conta(affidabilita, v.consiglio.chiave, voti)
            if v.chiuso:
                af.chiudi(affidabilita, v.consiglio.chiave)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fanta", description="Consiglia la formazione per la prossima giornata.")
    parser.add_argument(
        "--rosa", type=Path, default=None,
        help="file della rosa (default: l'export CSV più recente nella cartella rosa/, altrimenti rosa.json)",
    )
    parser.add_argument("--lega", type=Path, default=CARTELLA / "lega.json", help="file delle regole (default: lega.json)")
    parser.add_argument(
        "--simulazioni", type=int, default=SIMULAZIONI, help=f"quante giornate simulare (default: {SIMULAZIONI})"
    )
    parser.add_argument("--aggiorna", action="store_true", help="riscarica tutti i dati ignorando la cache")
    parser.add_argument("--dettagli", action="store_true", help="mostra anche la tabella di tutta la rosa")
    parser.add_argument("--senza-quote", action="store_true", help="non usare le quote dei bookmaker (risparmia crediti)")
    parser.add_argument(
        "--senza-formazioni", action="store_true", help="non incrociare SOS Fanta con formazioni e indisponibili di FotMob"
    )
    parser.add_argument(
        "--quote-ogni", type=float, default=6, metavar="ORE",
        help="riscarica le quote solo se le ultime hanno più di tante ore (default: 6)",
    )
    parser.add_argument(
        "--quote-giorni-prima", type=float, default=QUOTE_GIORNI_PRIMA, metavar="GIORNI",
        help=f"scarica le quote solo da tanti giorni prima della prima partita (default: {QUOTE_GIORNI_PRIMA:g})",
    )
    parser.add_argument("--pagina", type=Path, default=None, metavar="CARTELLA", help="scrive anche la pagina web in questa cartella")
    parser.add_argument(
        "--prossimo-giro", type=Path, default=None, metavar="FILE",
        help="scrive in FILE l'ora (UTC) dell'ultimo giro utile prima della giornata, se è vicina (per il workflow)",
    )
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if args.rosa is None:
        args.rosa = trova_rosa(CARTELLA)
    if args.rosa is None or not args.rosa.exists():
        print(
            "Non trovo la rosa. Scarica l'export della rosa da Leghe Fantacalcio e mettilo nella cartella rosa/ "
            "(oppure crea rosa.json partendo da rosa.esempio.json)."
        )
        return 1
    nome_rosa = str(args.rosa.relative_to(CARTELLA) if args.rosa.is_relative_to(CARTELLA) else args.rosa)
    print(f"Rosa: {nome_rosa}")
    info, avvisi = [f"Rosa: {Path(nome_rosa).name}"], []
    esportata = data_export(args.rosa)
    if esportata:
        info[0] += f" (export del {esportata:%d/%m/%Y})"
    if esportata and (date.today() - esportata).days > 7:
        testo = (
            f"L'export della rosa è del {esportata:%d/%m/%Y}. "
            "Scaricane uno nuovo da Leghe per avere media voto e fantamedia aggiornate."
        )
        print(f"Attenzione: {testo}")
        avvisi.append(testo)
    try:
        rosa = leggi_rosa(args.rosa)
        regole = leggi_regole(args.lega)
    except (ValueError, KeyError) as e:
        print(f"Errore nei file di configurazione: {e}")
        return 1

    print("Scarico le probabili formazioni da SOS Fanta...")
    try:
        probabili = scarica_probabili(usa_cache=not args.aggiorna)
        print("Scarico le statistiche della stagione da FotMob...")
        stats = scarica_stats(usa_cache=not args.aggiorna)
    except (ErroreRete, RuntimeError) as e:
        print(f"Errore: {e}")
        return 1

    analisi = None
    if PARAMETRI_TATTICA is not None:
        print("Scarico le partite giocate da FotMob per l'analisi tattica (la prima volta servono alcuni minuti)...")
        try:
            analisi = scarica_analisi([(p.casa, p.trasferta) for p in probabili.partite], usa_cache=not args.aggiorna)
        except (ErroreRete, RuntimeError, ValueError, KeyError) as e:
            avvisi.append(f"Analisi tattica delle partite non disponibile ({e}): gol attesi dalla formula semplice.")
        if analisi is not None:
            avvisi.extend(analisi.avvisi)
            info.append(
                f"Gol attesi delle squadre dal modello tattico: {analisi.partite_stagione} partite giocate della stagione "
                f"{analisi.stagione} e {analisi.partite_precedente} della precedente; modello tarato su "
                f"{PARAMETRI_TATTICA.descrizione}."
            )
            previsti, veri = analisi.gol_stagione
            if previsti > 0:
                info.append(
                    f"Livello gol della stagione: nelle partite già giocate il modello tattico prevedeva {previsti:.0f} gol, "
                    f"ne sono stati segnati {veri:.0f}; i suoi gol attesi sono moltiplicati per "
                    f"{analisi.correzione_livello:.3f}".replace(".", ",") + " (le quote restano come sono)."
                )

    adesso = datetime.now(timezone.utc)
    # Il consiglio dato prima della prima partita resta quello per tutta la giornata: va consegnato prima, e le partite
    # già giocate non devono cambiarlo. Con i voti ufficiali si vede com'è andata.
    storico = rs.carica_storico()
    affidabilita = af.carica()
    aggiorna_resoconti(storico, regole, adesso, avvisi, usa_cache=not args.aggiorna, affidabilita=affidabilita)
    salvata = rs.trova(storico, probabili.partite)
    bloccata = salvata if salvata is not None and salvata.consiglio.inizio() <= adesso else None

    quote = None
    if args.senza_quote:
        info.append("Quote dei bookmaker non usate (--senza-quote).")
    else:
        scaricare, motivo = quote_da_scaricare(probabili.partite, adesso, args.quote_giorni_prima)
        if not scaricare:
            # Nessun download: si controlla almeno che la chiave funzioni (gratis), per la prossima giornata.
            stato, crediti = verifica_chiave(CARTELLA)
            if stato == "manca":
                avvisi.append(f"Manca la chiave di The Odds API: senza, niente quote dei bookmaker. {DOVE_CHIAVE}")
            elif stato == "rifiutata":
                avvisi.append(f"The Odds API rifiuta la chiave. {DOVE_CHIAVE}")
            elif stato == "ok":
                motivo += " Chiave di The Odds API valida" + (f", {crediti} crediti rimasti." if crediti else ".")
        print("Scarico le quote dei bookmaker da The Odds API..." if scaricare else "Uso le quote salvate...")
        squadre_rosa = {chiave_squadra(g.squadra) for g in rosa}
        servono = {
            (chiave_squadra(p.casa), chiave_squadra(p.trasferta))
            for p in probabili.partite
            if chiave_squadra(p.casa) in squadre_rosa or chiave_squadra(p.trasferta) in squadre_rosa
        }
        try:
            quote = scarica_quote(
                CARTELLA, servono, usa_cache=not args.aggiorna,
                durata_s=eta_massima_quote(probabili.partite, adesso, args.quote_ogni) * 3600,
                solo_cache=not scaricare, avvisi=avvisi,
            )
        except ErroreQuote as e:
            if scaricare:
                avvisi.append(f"Quote dei bookmaker non usate: {e}")
        if motivo:
            print(motivo)
            info.append(motivo)

    formazioni = None
    if not args.senza_formazioni and bloccata is None:
        print("Scarico formazioni e indisponibili da FotMob...")
        try:
            coppie = {(chiave_squadra(p.casa), chiave_squadra(p.trasferta)) for p in probabili.partite}
            della = [i for i in calendario(None, usa_cache=not args.aggiorna)
                     if (chiave_squadra(i.casa), chiave_squadra(i.trasferta)) in coppie]
            formazioni = fm.scarica_formazioni(della, adesso)
        except (ErroreRete, ValueError, KeyError, TypeError) as e:
            avvisi.append(f"Formazioni e indisponibili di FotMob non disponibili ({e}): solo SOS Fanta.")
        if formazioni:
            tipi = [f.tipo for f in formazioni.values()]
            assenti = sum(len(s.assenti) for f in formazioni.values() for s in (f.casa, f.trasferta))
            info.append(
                f"FotMob: {len(formazioni)} partite lette, {tipi.count('ufficiale')} con la formazione ufficiale e "
                f"{tipi.count('probabile')} con la probabile; {assenti} indisponibili. Incrociati con SOS Fanta."
            )

    modello = costruisci(rosa, probabili, stats, regole, quote, analisi, affidabilita, formazioni)
    if quote is not None:
        con_quote = sum(1 for g in modello.giocatori if g.p_gol_quote is not None)
        partite = sum(1 for s in modello.squadre.values() if s.gol_attesi_quote is not None) // 2
        crediti = crediti_rimasti()
        testo = (
            f"Quote: {partite} partite su {len(probabili.partite)}, marcatori per {con_quote} giocatori della rosa"
            + (f" (crediti The Odds API rimasti: {crediti})" if crediti else "")
        )
        print(testo)
        info.append(testo)
    print(f"Simulo {args.simulazioni} giornate...")
    mondo = simula(modello, regole, n=args.simulazioni)
    formazione = rs.formazione_salvata(bloccata.consiglio, modello) if bloccata else None
    if bloccata is not None and formazione is None:
        avvisi.append(
            "La rosa è cambiata dopo il consiglio dato prima della giornata: la formazione qui sotto è ricalcolata, "
            "il resoconto resta quello della formazione consigliata allora."
        )
    if formazione is not None:
        print(f"Giornata iniziata: tengo la formazione consigliata prima della prima partita ({ora(bloccata.consiglio.inizio())}).")
        esito = calcola(mondo, formazione, regole)
        risultato = Risultato(formazione, esito, {bloccata.consiglio.modulo: float(esito.totale.mean())})
        alternative = []
    else:
        print("Cerco la formazione migliore...")
        ottimizzatore = Ottimizzatore(mondo, modello, regole)
        risultato = ottimizzatore.migliore()
        alternative = ottimizzatore.alternative(risultato.formazione)
    info.append(f"Effetti sul voto in pagella e pesi tarati su {TARATURA.descrizione}.")
    simulate = f"{args.simulazioni:,}".replace(",", ".")
    info.append(f"{simulate} giornate simulate. Aggiornato {ora(adesso)}.")
    giro = prossimo_giro(probabili.partite, adesso) if args.prossimo_giro else None
    if giro is not None:
        info.append(
            f"Ultimo aggiornamento prima della giornata: {ora(giro)}, 45 minuti prima della prima partita "
            "(è il consiglio che resta per tutta la giornata)."
        )
    rapporto = crea(risultato, modello, mondo, probabili.partite, regole, alternative, adesso, info, avvisi, analisi)
    if formazione is not None:
        c = bloccata.consiglio
        rapporto.bloccata = rapporto.giornata_iniziata = True
        rapporto.punteggio, rapporto.punteggio_basso, rapporto.punteggio_alto = c.punteggio, c.basso, c.alto
    elif rapporto.giornata_iniziata:
        rapporto.ricalcolata = True
    else:
        consiglio = rs.consiglio_da_rapporto(rapporto, modello, probabili.partite, analisi.giornata if analisi else None, adesso)
        if consiglio is not None:
            rs.registra(storico, consiglio)
            af.registra_probabili(affidabilita, consiglio.chiave, probabili, stati_fotmob(probabili, formazioni or {}))
            della_giornata = [t[0] for t in (_trova_quote(quote or [], p) for p in probabili.partite) if t]
            if della_giornata:
                try:
                    registra_al_blocco(consiglio.chiave, della_giornata, adesso)
                except OSError as e:
                    rapporto.avvisi.append(f"Non riesco a salvare le quote della giornata ({e}).")
            rapporto.versioni = confronta_versioni(consiglio, modello, mondo, regole, risultato.formazione)
            rapporto.invariato_dal = ora(datetime.fromisoformat(consiglio.invariato_dal))
        if args.prossimo_giro and rapporto.inizio_iso:
            # Con il workflow l'ultimo giro parte 45 minuti prima della prima partita: la pagina avvisa se manca.
            finale = datetime.fromisoformat(rapporto.inizio_iso) - ANTICIPO_ULTIMO_GIRO
            rapporto.ultimo_giro, rapporto.ultimo_giro_iso = ora(finale), finale.isoformat()
            rapporto.finestra_sveglia_ore = FINESTRA_SVEGLIA.total_seconds() / 3600
    rapporto.storico = giornate_giocate(storico, adesso)
    rapporto.affidabilita = af.riepilogo(affidabilita, {DUBBIO: P_TITOLARE_IN_DUBBIO, INDISPONIBILE: 0.0})
    rapporto.affidabilita_fotmob = af.riepilogo_fotmob(affidabilita, {DUBBIO: P_TITOLARE_IN_DUBBIO, INDISPONIBILE: 0.0})
    rapporto.giornate_affidabilita = len(affidabilita.giornate)
    try:
        rs.salva_storico(storico)
        af.salva(affidabilita)
    except OSError as e:
        rapporto.avvisi.append(f"Non riesco a salvare lo storico dei consigli ({e}).")
    stampa(rapporto, args.dettagli)
    if args.pagina:
        from fanta.pagina import scrivi

        scrivi(rapporto, args.pagina)
        # Storico e conteggi delle probabili anche sulla pagina: se la cache si perde, il workflow li riprende da lì.
        for file in (rs.FILE_STORICO, af.FILE):
            if file.exists():
                shutil.copy(file, Path(args.pagina) / file.name)
        print(f"Pagina scritta in {args.pagina}")
    if args.prossimo_giro:
        if giro is not None:
            args.prossimo_giro.write_text(giro.astimezone(timezone.utc).isoformat(), encoding="utf-8")
        else:
            args.prossimo_giro.unlink(missing_ok=True)
    return 0
