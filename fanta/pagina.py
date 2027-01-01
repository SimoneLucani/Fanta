"""Pagina web del consiglio, pensata per il telefono.

Scrive in una cartella:
- index.html: tutta la pagina, senza file esterni (stili compresi);
- rapporto.json: gli stessi dati, per chi volesse usarli altrove;
- manifest, icone e service worker: la pagina si può aggiungere alla schermata Home e si apre anche
  senza rete, con l'ultimo consiglio scaricato.
"""

from __future__ import annotations

import json
import os
import shutil
from html import escape
from pathlib import Path

from fanta.config import RUOLI
from fanta.modello import PESO_QUOTE_SQUADRE
from fanta.ottimizzatore import SOGLIA_EQUIVALENTE
from fanta.rapporto import Giocatore, GiornataGiocata, PartitaRapporto, Rapporto, testo_scelta
from fanta.resoconto import EsitoGiocatore, Posto

STATICI = Path(__file__).parent / "web"
NOMI_RUOLI = {"P": "Portieri", "D": "Difensori", "C": "Centrocampisti", "A": "Attaccanti"}


def _e(x) -> str:
    return escape(str(x))


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{100 * x:.0f}%"


def _num(x: float | None, cifre: int = 1) -> str:
    return "–" if x is None else f"{x:.{cifre}f}".replace(".", ",").replace("-", "−")


def _fv(x: float | None) -> str:
    """Un fantavoto vero: 7 -> "7", 5.5 -> "5,5"."""
    return "–" if x is None else f"{x:g}".replace(".", ",").replace("-", "−")


def _diff(x: float, cifre: int = 2) -> str:
    return ("+" if x >= 0 else "") + _num(x, cifre)


def _classe_titolare(p: float) -> str:
    if p >= 0.85:
        return "sicuro"
    if p >= 0.5:
        return "incerto"
    return "rischio"


def _partita_breve(g: Giocatore) -> str:
    if not g.gioca:
        return "non gioca"
    return f"{'vs' if g.in_casa else '@'} {g.avversario}"


def _esiti(r: Rapporto) -> dict[str, EsitoGiocatore]:
    """Com'è andata ai giocatori nella giornata in corso, se la formazione è quella bloccata a inizio giornata."""
    if not (r.bloccata and r.storico and r.storico[0].resoconto):
        return {}
    return {e.nome: e for e in r.storico[0].resoconto.giocatori}


def _campo(r: Rapporto) -> str:
    in_switch = {s: b for s, b in r.switch}
    esiti = _esiti(r)
    righe = []
    for ruolo in ("A", "C", "D", "P"):
        celle = []
        for i in r.titolari[ruolo]:
            g = r.g(i)
            switch = (
                f'<span class="sw" title="switch con {_e(r.g(in_switch[i]).nome)}">⇄ {_e(r.g(in_switch[i]).nome)}</span>'
                if i in in_switch
                else ""
            )
            e = esiti.get(g.nome)
            if e is not None and e.a_voto:  # ha già giocato: fantavoto e voto veri
                valore = f'<span class="fv">{_fv(e.fantavoto)}</span>'
                sotto = f'<span class="tit voto">voto {_fv(e.voto)}</span>'
            elif e is not None and e.stato in ("non ha giocato", "senza voto"):
                valore = '<span class="fv">–</span>'
                sotto = f'<span class="tit rischio">{"senza voto" if e.stato == "senza voto" else "non ha giocato"}</span>'
            else:
                valore = f'<span class="fv{" atteso" if esiti else ""}">{_num(g.fv_se_gioca)}</span>'
                sotto = f'<span class="tit {_classe_titolare(g.p_titolare)}">{_pct(g.p_titolare)}</span>'
            dubbio = " dubbio" if e is None and g.p_titolare < 0.5 else ""
            celle.append(
                f'<button type="button" class="pedina r-{ruolo}{dubbio}" data-g="{i}" aria-label="Scheda di {_e(g.nome)}">'
                f'<span class="gettone">{valore}{sotto}</span>'
                f'<span class="nome{" lungo" if len(g.nome) > 9 else ""}">{_e(g.nome)}</span>'
                f'<span class="avv">{_e(_partita_breve(g))}</span>'
                f"{switch}</button>"
            )
        righe.append(f'<div class="linea">{"".join(celle)}</div>')
    return f'<div class="campo">{"".join(righe)}</div>'


def _posto(p: Posto) -> str:
    if p.come == "da giocare":
        nome = _e(p.consigliato) if p.chi == p.consigliato else f"{_e(p.consigliato)} → {_e(p.chi)}"
        return (
            f'<li class="attesa"><span class="ruolo">{p.ruolo}</span><span class="chi"><b>{nome}</b>'
            '<span class="piccolo">deve ancora giocare</span></span><span class="fvs">–</span></li>'
        )
    if p.come == "nessuno":
        return (
            f'<li><span class="ruolo">{p.ruolo}</span><span class="chi"><b>{_e(p.consigliato)}</b>'
            '<span class="piccolo">senza voto, e nessuno in panchina a voto</span></span><span class="fvs">0</span></li>'
        )
    nome = _e(p.consigliato) if p.chi == p.consigliato else f"{_e(p.consigliato)} → {_e(p.chi)}"
    dettagli = [] if p.come == "titolare" else [p.come]
    dettagli += [f"voto {_fv(p.voto)}"] + p.eventi
    return (
        f'<li><span class="ruolo">{p.ruolo}</span><span class="chi"><b>{nome}</b>'
        f'<span class="piccolo">{_e(" · ".join(dettagli))}</span></span><span class="fvs">{_fv(p.fantavoto)}</span></li>'
    )


def _storico(storico: list[GiornataGiocata]) -> str:
    con_voti = [g for g in storico if g.resoconto is not None]
    if len(con_voti) < 2:
        return ""
    righe = "".join(
        f"<tr><td>{_e(g.breve)}</td><td>{_fv(g.resoconto.punti)}{'' if g.resoconto.completo else '*'}</td>"
        f"<td>{_num(g.previsti)}</td><td>{_fv(g.resoconto.massimo)}</td></tr>"
        for g in con_voti
    )
    finite = [g for g in con_voti if g.resoconto.completo]
    media = ""
    if finite:
        fatti = sum(g.resoconto.punti for g in finite) / len(finite)
        previsti = sum(g.previsti for g in finite) / len(finite)
        media = f"<tr class=\"media\"><td>Media ({len(finite)} finite)</td><td>{_num(fatti)}</td><td>{_num(previsti)}</td><td></td></tr>"
    nota = "Massimo: i punti della formazione migliore col senno di poi."
    if len(finite) < len(con_voti):
        nota += " * Punti finora: mancano partite o voti."
    return (
        '<table class="confronto storico"><caption>Le giornate</caption>'
        f"<tr><th></th><th>Fatti</th><th>Previsti</th><th>Massimo</th></tr>{righe}{media}</table>"
        f'<p class="nota">{nota}</p>'
    )


def _affidabilita(r: Rapporto) -> str:
    """Quanto ci hanno preso le probabili di SOS Fanta nelle giornate giocate, e la probabilità che usa il modello."""
    if not r.affidabilita:
        return ""
    righe = "".join(
        f"<tr><td>{_e(x.fascia)}</td><td>{x.giocatori}</td><td>{_pct(x.titolari)}</td><td>{_pct(x.usata)}</td></tr>"
        for x in r.affidabilita
    )
    giornate = "giornata" if r.giornate_affidabilita == 1 else "giornate"
    fotmob = ""
    if r.affidabilita_fotmob:
        righe_f = "".join(
            f"<tr><td>{_e(x.stato)}</td><td>{x.giocatori}</td><td>{_pct(x.sos)}</td><td>{_pct(x.titolari)}</td></tr>"
            for x in r.affidabilita_fotmob
        )
        fotmob = (
            '<table class="confronto"><tr><th>FotMob</th><th>Giocatori</th><th>SOS Fanta</th><th>Titolari</th></tr>'
            f"{righe_f}</table>"
            '<p class="nota">Quando FotMob diceva così: la probabilità media che dava SOS Fanta e quanti sono partiti '
            "titolari davvero. Questi conteggi correggono quanto FotMob sposta le percentuali di SOS Fanta.</p>"
        )
    return (
        f'<details class="affidabilita"><summary>Quanto ci prendono le probabili ({r.giornate_affidabilita} {giornate})</summary>'
        '<table class="confronto"><tr><th>SOS Fanta</th><th>Giocatori</th><th>Titolari</th><th>Usata</th></tr>'
        f"{righe}</table>"
        '<p class="nota">Titolari: quanti sono partiti titolari davvero. Usata: la probabilità di partire titolare che usa '
        "il consiglio, tra quella di SOS Fanta e quella vera: più giornate si contano, più conta quella vera.</p>"
        f"{fotmob}</details>"
    )


def _andata(r: Rapporto) -> str:
    """Com'è andata l'ultima giornata iniziata: quella in corso, con la formazione bloccata, o quella scorsa."""
    if not r.storico:
        return ""
    g = r.storico[0]
    titolo = "Com'è andata"
    previsti = f"previsti {_num(g.previsti)} (8 volte su 10 tra {g.basso:.0f} e {g.alto:.0f})"
    x = g.resoconto
    if x is None:
        corpo = f'<p class="nota">Consiglio di {_e(g.consiglio_del)} ({_e(g.modulo)}): {previsti}. Ancora nessun voto ufficiale.</p>'
        return f'<section class="scheda andata"><h2>{titolo}</h2><p class="piccolo">{_e(g.titolo)}</p>{corpo}{_storico(r.storico)}</section>'
    if x.completo:
        stato = f"Tutte le {x.partite_totali} partite con i voti ufficiali."
    else:
        stato = f"{x.partite_con_voti} {'partita' if x.partite_con_voti == 1 else 'partite'} su {x.partite_totali} con i voti ufficiali"
        stato += f"; {x.da_giocare} {'posto aspetta' if x.da_giocare == 1 else 'posti aspettano'} ancora la partita." if x.da_giocare else "."
    if x.modificatore is None:
        modificatore = "Modificatore difesa: si vede quando hanno giocato portiere e difensori."
    else:
        modificatore = f"Modificatore difesa: {'+' if x.modificatore > 0 else ''}{_fv(x.modificatore)}."
    senno = ""
    if x.massimo is not None and x.formazione_massima:
        nomi = "; ".join(", ".join(x.formazione_massima[ruolo]) for ruolo in RUOLI if x.formazione_massima[ruolo])
        senno = (
            f'<p class="nota">Col senno di poi: <b>{_fv(x.massimo)}</b> punti con il {_e(x.modulo_massimo)} '
            f"({_e(nomi)}), la formazione migliore possibile sapendo già i voti.</p>"
        )
    return f"""
<section class="scheda andata">
  <h2>{titolo}</h2>
  <p class="piccolo">{_e(g.titolo)} · consiglio di {_e(g.consiglio_del)}</p>
  <div class="punti">
    <span class="totale">{_fv(x.punti)}</span>
    <span class="sotto">{"punti" if x.completo else "punti finora"} · {previsti}</span>
  </div>
  <p class="nota">{_e(stato)} {_e(modificatore)}</p>
  <details class="posti"><summary>Posto per posto</summary><ul class="posti">{"".join(_posto(p) for p in x.posti)}</ul></details>
  {senno}
  {_storico(r.storico)}
  <p class="nota">Voti ufficiali di Leghe Fantacalcio, dagli articoli di SOS Fanta. Punti con le regole della lega: switch,
  sostituzioni dalla panchina e modificatore.</p>
</section>"""


def _riepilogo(r: Rapporto) -> str:
    massimo = max(r.distribuzione_gol_fanta) or 1
    barre = "".join(
        f'<div class="barra"><div class="riempi" style="height:{100 * p / massimo:.0f}%"></div>'
        f'<span class="val">{_pct(p)}</span>'
        f'<span class="etichetta">{k}{"+" if k == len(r.distribuzione_gol_fanta) - 1 else ""}</span></div>'
        for k, p in enumerate(r.distribuzione_gol_fanta)
    )
    modificatore = (
        f'<div class="dato"><span class="grande">+{_num(r.modificatore_medio, 2)}</span>'
        f'<span>modificatore medio<br>scatta {_pct(r.p_modificatore)} delle volte</span></div>'
        if r.modificatore_medio is not None
        else ""
    )
    rischio = (
        f'<p class="nota">Rischio di giocare in meno di 11: {_pct(r.rischio_meno_di_11)}</p>'
        if r.rischio_meno_di_11 > 0.005
        else ""
    )
    return f"""
<section class="scheda riepilogo">
  <h2>Previsione</h2>
  <div class="punti">
    <span class="modulo">{_e(r.modulo)}</span>
    <span class="totale">{_num(r.punteggio)}</span>
    <span class="sotto">punti attesi · 8 volte su 10 tra {r.punteggio_basso:.0f} e {r.punteggio_alto:.0f}</span>
  </div>
  <div class="dati">
    <div class="dato"><span class="grande">{_num(r.gol_fanta_attesi, 2)}</span><span>gol attesi al fantacalcio<br>(primo a {r.soglia_primo_gol:g}, poi ogni {r.punti_per_gol:g})</span></div>
    {modificatore}
  </div>
  <div class="distribuzione" aria-label="Probabilità di 0, 1, 2, 3, 4 o più gol">{barre}</div>
  {rischio}
</section>"""


def testo_leghe(r: Rapporto) -> str:
    """La formazione da inserire su Leghe, come testo semplice (per il tasto Copia)."""
    righe = [f"Modulo {r.modulo}"]
    for ruolo in RUOLI:
        righe.append(f"{ruolo}: " + ", ".join(r.g(i).nome for i in r.titolari[ruolo]))
    righe.append("Panchina, in quest'ordine:")
    for ruolo in RUOLI:
        if r.panchina[ruolo]:
            righe.append(f"{ruolo}: " + ", ".join(r.g(i).nome for i in r.panchina[ruolo]))
    for s_, b_ in r.switch:
        righe.append(f"Switch: {r.g(s_).nome} ⇄ {r.g(b_).nome}")
    return "\n".join(righe)


def _leghe(r: Rapporto) -> str:
    """Promemoria per inserire la formazione su Leghe, passo per passo, con il tasto per copiarla."""
    if r.giornata_iniziata or r.bloccata:
        return ""

    def nomi(indici: list[int]) -> str:
        return ", ".join(_e(r.g(i).nome) for i in indici) or "–"

    titolari = "".join(
        f'<div class="riga-leghe"><span class="ruolo-badge piccolo-badge r-{ruolo}">{ruolo}</span><span>{nomi(r.titolari[ruolo])}</span></div>'
        for ruolo in RUOLI
    )
    panchina = "".join(
        f'<div class="riga-leghe"><span class="ruolo-badge piccolo-badge r-{ruolo}">{ruolo}</span><span>{nomi(r.panchina[ruolo])}</span></div>'
        for ruolo in RUOLI if r.panchina[ruolo]
    )
    switch = "".join(
        f"<p><b>{_e(r.g(s_).nome)} ⇄ {_e(r.g(b_).nome)}</b>: se {_e(r.g(s_).nome)} non parte titolare, gioca "
        f"{_e(r.g(b_).nome)}.</p>"
        for s_, b_ in r.switch
    ) or "<p>Nessuno.</p>"
    return f"""<section class="scheda leghe">
  <div class="riga-titolo"><h2>Da inserire su Leghe</h2>
  <button type="button" class="copia" data-copia="testo-leghe">Copia</button></div>
  <ol class="passi">
    <li><span class="passo">Modulo</span><b class="modulo">{_e(r.modulo)}</b></li>
    <li><span class="passo">Titolari</span>{titolari}</li>
    <li><span class="passo">Panchina, in quest'ordine</span>{panchina}</li>
    <li><span class="passo">Switch</span>{switch}</li>
  </ol>
  <textarea id="testo-leghe" class="nascosto" readonly aria-hidden="true" tabindex="-1">{_e(testo_leghe(r))}</textarea>
</section>"""


def _panchina(r: Rapporto) -> str:
    """Tutta la panchina sotto il campo, ruolo per ruolo in ordine di ingresso, con il fantavoto previsto se gioca."""
    esiti = _esiti(r)

    def voce(n: int, i: int) -> str:
        g = r.g(i)
        e = esiti.get(g.nome)
        lontano = ""
        if e is not None and e.a_voto:
            valore, sotto = _fv(e.fantavoto), f"voto {_fv(e.voto)}"
            classe = "voto"
        elif e is not None and e.stato in ("non ha giocato", "senza voto"):
            valore, sotto, classe = "–", e.stato, "rischio"
        else:
            valore, sotto = _num(g.fv_se_gioca), f"{_pct(g.p_voto)} a voto"
            classe = _classe_titolare(g.p_voto)
            lontano = " lontano" if g.p_voto < 0.3 else ""
        return (
            f'<button type="button" class="panchinaro{lontano}" data-g="{i}" aria-label="Scheda di {_e(g.nome)}">'
            f'<span class="ord">{n}</span><span class="chi"><span class="nome">{_e(g.nome)}</span>'
            f'<span class="piccolo">{_e(_partita_breve(g))}</span></span>'
            f'<span class="valore"><span class="fv">{valore}</span><span class="pv {classe}">{_e(sotto)}</span></span></button>'
        )

    gruppi = "".join(
        f'<div class="panca-ruolo"><span class="ruolo-badge r-{ruolo}" title="{NOMI_RUOLI[ruolo]}">{ruolo}</span>'
        f'<div class="panca-giocatori">{"".join(voce(n, i) for n, i in enumerate(r.panchina[ruolo], 1)) or "<span class=piccolo>nessuno</span>"}</div></div>'
        for ruolo in RUOLI
    )
    nota = (
        "Entra il primo del ruolo che ha preso voto. A destra il fantavoto vero di chi ha già giocato o, per gli altri, "
        "quello previsto se gioca e la probabilità che prenda voto."
        if esiti else
        "Entra il primo del ruolo che ha preso voto. A destra il fantavoto previsto se gioca e la probabilità che "
        "prenda voto; sbiaditi quelli che giocano poco probabilmente."
    )
    return (
        '<div class="panca-campo"><div class="panca-testa"><h2>Panchina</h2>'
        '<span class="piccolo">in ordine di ingresso</span></div>'
        f'{gruppi}<p class="nota">{nota}</p></div>'
    )


def _barra(etichetta: str, p: float | None) -> str:
    if p is None:
        return ""
    return (
        f'<div class="prob"><span class="et">{_e(etichetta)}</span>'
        f'<span class="traccia"><i style="width:{min(100.0, 100 * p):.1f}%"></i></span>'
        f'<span class="v">{_pct(p) if p >= 0.01 or p == 0 else "<1%"}</span></div>'
    )


def _dove(r: Rapporto, i: int) -> str:
    """Il posto del giocatore nella formazione consigliata."""
    g = r.g(i)
    for s, b in r.switch:
        if s == i:
            return f"Titolare, con switch: se non parte titolare gioca {r.g(b).nome}"
        if b == i:
            return f"In panchina, ed entra con lo switch se {r.g(s).nome} non parte titolare"
    if i in r.titolari[g.ruolo]:
        return "Titolare"
    if i in r.panchina[g.ruolo]:
        n = r.panchina[g.ruolo].index(i) + 1
        return f"In panchina: {n}° dei {NOMI_RUOLI[g.ruolo].lower()} a entrare"
    return "Fuori dalla formazione"


def _scheda_giocatore(r: Rapporto, g: Giocatore, esiti: dict[str, EsitoGiocatore]) -> str:
    portiere = g.ruolo == "P"
    quando = " · ".join(x for x in (g.squadra, _partita_breve(g), g.inizio or "") if x)
    e = esiti.get(g.nome)
    oggi = ""
    if e is not None:
        testo = (f"fantavoto <b>{_fv(e.fantavoto)}</b> (voto {_fv(e.voto)}" + "".join(f", {_e(x)}" for x in e.eventi) + ")"
                 if e.a_voto else _e(e.stato))
        oggi = f'<div class="oggi">Questa giornata: {testo}</div>'
    forbice = (f"8 volte su 10 tra {_fv(g.fv_basso)} e {_fv(g.fv_alto)}"
               if g.fv_basso is not None and g.fv_alto is not None else "")
    cifre = (
        f'<div class="cifra principale"><span class="grande">{_num(g.fv_se_gioca)}</span>'
        f'<span>fantavoto previsto se gioca</span>{f"<small>{forbice}</small>" if forbice else ""}</div>'
        + "".join(
            f'<div class="cifra"><span class="grande {_classe_titolare(p)}">{_pct(p)}</span><span>{_e(k)}</span></div>'
            for k, p in (("parte titolare", g.p_titolare), ("prende voto", g.p_voto))
        )
    )
    if portiere:
        barre = _barra("Porta inviolata", g.p_porta_inviolata_se_gioca)
    else:
        barre = _barra("Gol", g.p_gol_se_gioca) + _barra("Assist", g.p_assist_se_gioca)
    barre += _barra("Ammonizione", g.p_giallo_se_gioca) + _barra("Espulsione", g.p_rosso_se_gioca)
    se_gioca = [("Voto in pagella", _num(g.voto_se_gioca, 2))]
    if g.minuti_da_titolare:
        se_gioca.append(("Minuti previsti da titolare", f"{g.minuti_da_titolare:.0f}'"))
    fonti = [("Stato su SOS Fanta", g.stato or "–")]
    if g.fotmob:
        cambio = (f" · titolare {_pct(g.p_titolare_sos)} → {_pct(g.p_titolare)}"
                  if g.p_titolare_sos is not None and round(g.p_titolare_sos, 2) != round(g.p_titolare, 2) else "")
        fonti.append(("Su FotMob", g.fotmob + cambio))
    if not portiere:
        fonti.append(("Quote: gol / assist se gioca", f"{_pct(g.quota_gol)} / {_pct(g.quota_assist)}"))
    fonti += [
        ("Media Voto / Fanta Media Leghe", f"{_num(g.media_voto, 2)} / {_num(g.fanta_media, 2)}"
         + (f" ({g.partite_a_voto} partite)" if g.partite_a_voto else "")),
        ("Medie da", g.fonte_medie or "–"),
        ("Fantavoto medio, con 0 se non gioca", _num(g.fv_atteso, 2)),
    ]
    if g.nome_fotmob and g.nome_fotmob != g.nome:
        fonti.append(("Nome su FotMob", g.nome_fotmob))
    dl = lambda righe: "".join(f"<dt>{_e(k)}</dt><dd>{_e(v)}</dd>" for k, v in righe)  # noqa: E731
    return f"""<dialog class="foglio" id="g-{g.indice}" aria-labelledby="g-{g.indice}-t">
<div class="foglio-dentro">
  <div class="foglio-testa">
    <span class="ruolo-badge r-{g.ruolo}">{g.ruolo}</span>
    <div class="foglio-titolo"><h2 id="g-{g.indice}-t">{_e(g.nome)}</h2><p class="piccolo">{_e(quando)}</p></div>
    <button type="button" class="chiudi" data-chiudi aria-label="Chiudi">✕</button>
  </div>
  <p class="dove">{_e(_dove(r, g.indice))}</p>
  {oggi}
  <div class="cifre">{cifre}</div>
  <h3>Se prende voto</h3>
  <div class="probs">{barre}</div>
  <dl>{dl(se_gioca)}</dl>
  <h3>Da dove vengono i numeri</h3>
  <dl>{dl(fonti)}</dl>
  <p class="nota">Il fantavoto previsto e le probabilità «se prende voto» contano solo le simulazioni in cui gioca;
  quanto spesso gioca lo dicono «parte titolare» e «prende voto». Il fantavoto medio con 0 se non gioca è quello che
  usa la scelta della formazione insieme alle sostituzioni.</p>
</div>
</dialog>"""


def _schede(r: Rapporto) -> str:
    esiti = _esiti(r)
    return "".join(_scheda_giocatore(r, g, esiti) for g in r.giocatori)


def _alternative(r: Rapporto) -> str:
    if not r.alternative:
        corpo = "<p>Nessuna: con questo modulo ogni cambio costa di più.</p>"
    else:
        corpo = '<ul class="alternative">' + "".join(
            f'<li><span>{_e(testo_scelta(r, s))}</span><span class="diff">{_diff(s.differenza)}</span></li>'
            for s in r.alternative[:12]
        ) + "</ul>"
    return (
        '<section class="scheda"><h2>Scelte quasi equivalenti</h2>'
        f'<p class="nota">Costano meno di {_num(SOGLIA_EQUIVALENTE)} punti: sono dentro il margine di incertezza, '
        f"vanno bene anche queste.</p>{corpo}</section>"
    )


def _moduli(r: Rapporto) -> str:
    migliore = r.moduli[0][1] if r.moduli else 0
    voci = "".join(
        f'<li><span>{_e(m)}</span><span class="diff">{_num(v)}'
        f'{"" if abs(v - migliore) < 1e-9 else f" ({_diff(v - migliore, 1)})"}</span></li>'
        for m, v in r.moduli
    )
    return f'<section class="scheda"><h2>Moduli</h2><ul class="alternative">{voci}</ul></section>'


def _valore_indicatore(nome: str, valore: float) -> str:
    if nome in ("Possesso", "Campo occupato", "Duelli aerei vinti"):
        return f"{valore:.0f}%"
    if nome == "Pressing (PPDA)":
        return _num(valore, 1)
    return _num(valore, 2)


def _risultati(p: PartitaRapporto) -> str:
    return " · ".join(f"{_e(r)} <i>{_pct(x)}</i>" for r, x in p.risultati)


def _partita(p: PartitaRapporto) -> str:
    c, t = p.casa, p.trasferta
    miei = [(n, x) for s in (c, t) for n, x in s.miei]
    chip = (
        '<span class="miei">' + ", ".join(f"<b>{_e(n)}</b>" if x else _e(n) for n, x in miei) + "</span>" if miei else ""
    )
    barra = (
        f'<div class="barra1x2" aria-hidden="true"><span class="u" style="width:{100 * p.p_casa:.1f}%"></span>'
        f'<span class="x" style="width:{100 * p.p_pareggio:.1f}%"></span>'
        f'<span class="d" style="width:{100 * p.p_trasferta:.1f}%"></span></div>'
    )
    riga_fasi = ""
    if c.fasi and t.fasi:
        riga_fasi = "".join(
            f"<tr><td>{_e(f.capitalize())}</td><td>{_num(c.fasi.get(f), 2)}</td><td>{_num(t.fasi.get(f), 2)}</td></tr>"
            for f in c.fasi
        )
        riga_fasi = (
            '<table class="confronto"><caption>Da dove arrivano i gol attesi</caption>'
            f"<tr><th></th><th>{_e(c.nome)}</th><th>{_e(t.nome)}</th></tr>{riga_fasi}</table>"
        )
    riga_ind = ""
    if c.indicatori and t.indicatori:
        righe = []
        for nome in c.indicatori:
            if nome not in t.indicatori:
                continue
            (vc, pc), (vt, pt) = c.indicatori[nome], t.indicatori[nome]
            righe.append(
                f"<tr><td>{_e(nome)}</td><td>{_valore_indicatore(nome, vc)} <span class=\"posto\">{pc}ª</span></td>"
                f"<td>{_valore_indicatore(nome, vt)} <span class=\"posto\">{pt}ª</span></td></tr>"
            )
        riga_ind = (
            '<table class="confronto"><caption>Numeri della stagione, a partita (posizione in Serie A)</caption>'
            f"<tr><th></th><th>{_e(c.nome)}</th><th>{_e(t.nome)}</th></tr>{''.join(righe)}</table>"
        )
    fonti = ""
    if c.gol_modello is not None and t.gol_modello is not None:
        nome_modello = "Modello tattico" if "tattico" in p.fonte else "Formula semplice"
        fonti += f"<dt>{nome_modello}</dt><dd>{_num(c.gol_modello, 2)} – {_num(t.gol_modello, 2)}</dd>"
    if c.gol_quote is not None and t.gol_quote is not None:
        fonti += f"<dt>Quote dei bookmaker</dt><dd>{_num(c.gol_quote, 2)} – {_num(t.gol_quote, 2)}</dd>"
    note = "".join(f"<li>{_e(n)}</li>" for n in p.note)
    possesso = f" · possesso atteso {p.possesso_casa:.0f}% – {100 - p.possesso_casa:.0f}%" if p.possesso_casa is not None else ""
    return f"""<details class="partita">
<summary><div class="incontro">
  <div class="riga-incontro"><span class="squadre">{_e(c.nome)} – {_e(t.nome)}</span>
  <span class="golatt">{_num(c.gol_attesi)} – {_num(t.gol_attesi)}</span></div>
  {barra}
  <div class="esiti">1 {_pct(p.p_casa)} · X {_pct(p.p_pareggio)} · 2 {_pct(p.p_trasferta)}</div>
  <div class="risultati"><span>Risultati più probabili</span> {_risultati(p)}</div>{chip}
</div></summary>
<div class="dettaglio">
<p class="piccolo">{_e(p.inizio or "")}{possesso}</p>
<dl>
<dt>Porta inviolata</dt><dd>{_e(c.nome)} {_pct(c.porta_inviolata)} · {_e(t.nome)} {_pct(t.porta_inviolata)}</dd>
<dt>Più di 2,5 gol</dt><dd>{_pct(p.p_over)}</dd>
{fonti}
</dl>
{riga_fasi}
{riga_ind}
{f'<ul class="semplice note">{note}</ul>' if note else ""}
</div>
</details>"""


def _partite(r: Rapporto) -> str:
    if not r.partite:
        return ""
    con_miei = [p for p in r.partite if p.casa.miei or p.trasferta.miei]
    altre = [p for p in r.partite if not (p.casa.miei or p.trasferta.miei)]
    altre_html = (
        f'<h3>Le altre partite</h3>{"".join(_partita(p) for p in altre)}' if altre else ""
    )
    return (
        '<section class="scheda partite"><h2>Analisi delle partite</h2>'
        '<p class="nota">Gol attesi, probabilità di 1, X e 2 e i tuoi giocatori (in grassetto quelli tra gli 11). '
        "Tocca una partita per i dettagli.</p>"
        '<details class="come"><summary>Come leggere i numeri</summary><p class="nota">'
        "Nei dettagli di ogni partita: da quali fasi di gioco arrivano i gol attesi e i numeri delle "
        f"due squadre. Quando ci sono le quote, i gol attesi sono per il {100 * PESO_QUOTE_SQUADRE:.0f}% dalle quote e per il "
        f"{100 * (1 - PESO_QUOTE_SQUADRE):.0f}% dal modello tattico. "
        "PPDA: passaggi lasciati fare all'avversario nella sua metà campo per ogni contrasto, intercetto o fallo "
        "(più basso = pressing più intenso).</p></details>"
        f'{"".join(_partita(p) for p in con_miei)}{altre_html}</section>'
    )


def _rosa(r: Rapporto) -> str:
    in_campo = {i for v in r.titolari.values() for i in v}
    gruppi = []
    for ruolo in RUOLI:
        voci = "".join(
            f'<button type="button" class="riga-g{" lontano" if g.p_voto < 0.3 else ""}" data-g="{g.indice}">'
            f'<span class="ruolo-badge piccolo-badge r-{ruolo}">{ruolo}</span>'
            f'<span class="chi"><span class="nome">{_e(g.nome)}'
            f'{" <span class=campo-segno>in campo</span>" if g.indice in in_campo else ""}</span>'
            f'<span class="piccolo">{_e(g.squadra)} · {_e(_partita_breve(g))}</span></span>'
            f'<span class="tit {_classe_titolare(g.p_titolare)}">{_pct(g.p_titolare)}</span>'
            f'<span class="fvs">{_num(g.fv_se_gioca)}</span></button>'
            for g in sorted((g for g in r.giocatori if g.ruolo == ruolo), key=lambda g: (g.p_voto < 0.3, -g.fv_se_gioca))
        )
        gruppi.append(f"<h3>{NOMI_RUOLI[ruolo]}</h3><div class=\"lista-g\">{voci}</div>")
    return (
        '<section class="scheda rosa"><h2>Tutta la rosa</h2>'
        '<p class="nota">Probabilità di partire titolare e fantavoto previsto se gioca; in fondo e sbiaditi quelli '
        "che giocano poco probabilmente. Tocca un giocatore per la sua scheda.</p>"
        f'{"".join(gruppi)}</section>'
    )


def _stato(r: Rapporto) -> str:
    prossima = "Il consiglio per la prossima arriva quando SOS Fanta pubblica le nuove probabili formazioni."
    if r.bloccata and r.storico:
        return (
            f'<div class="stato iniziata">Giornata in corso: la formazione è quella consigliata <b>{_e(r.storico[0].consiglio_del)}</b>, '
            f"prima della prima partita, e resta questa fino alla fine della giornata. {prossima}</div>"
        )
    if r.ricalcolata:
        return (
            f'<div class="stato iniziata">La giornata è iniziata ({_e(r.inizio_giornata)}) e non c\'è un consiglio salvato '
            "prima della prima partita: questa formazione è ricalcolata a giornata in corso e serve solo come confronto. "
            f"{prossima}</div>"
        )
    if r.giornata_iniziata:
        return f'<div class="stato iniziata">La giornata è iniziata ({_e(r.inizio_giornata)}). Il consiglio per la prossima arriva quando SOS Fanta pubblica le nuove probabili formazioni.</div>'
    return ""


def _consegna(r: Rapporto) -> str:
    """Entro quando inserire la formazione, in alto: solo prima della giornata."""
    if r.giornata_iniziata or r.bloccata or r.ricalcolata or not r.inizio_giornata:
        return ""
    conto = f'<span class="mancano" data-quando="{_e(r.inizio_iso)}"></span>' if r.inizio_iso else ""
    return (
        '<p class="consegna"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 12m-8 0a8 8 0 1 0 16 0a8 8 0 1 0 -16 0 '
        f'M12 8v4l2.5 2.5"/></svg><span>Consegna entro <b>{_e(r.inizio_giornata)}</b>{conto}</span></p>'
    )


def _perdita(v) -> str:
    """Cosa fare se su Leghe c'è questa versione."""
    if v.perdita is None:
        return "la rosa è cambiata: inserisci la formazione da capo."
    if not v.differenze:
        return "è uguale a quella di adesso."
    if v.conviene:
        return f"conviene aggiornarla: +{_num(v.perdita, 2)} punti attesi."
    return f"puoi anche lasciarla: vale solo {_num(v.perdita, 2)} punti in meno."


def _versioni(r: Rapporto) -> str:
    """Se un giro successivo ha cambiato il consiglio: cosa cambiare su Leghe e se conviene farlo."""
    if r.giornata_iniziata or r.bloccata:
        return ""
    if not r.versioni:
        if not r.invariato_dal:
            return ""
        return (
            '<p class="invariata"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>'
            f'<span>Formazione invariata dal {_e(r.invariato_dal)}: se l\'hai inserita dopo, sei a posto.</span></p>'
        )
    v, altre = r.versioni[0], r.versioni[1:]
    elenco = ""
    if altre:
        righe = "".join(
            f"<li><b>Dal {_e(x.dal)} al {_e(x.al)}</b>: {_e('; '.join(x.differenze) or 'nessuna differenza')}. "
            f"Se su Leghe hai questa, {_e(_perdita(x))}</li>"
            for x in altre
        )
        elenco = (
            f'<details class="versioni"><summary>Formazioni consigliate ancora prima ({len(altre)})</summary>'
            f'<ul class="semplice">{righe}</ul></details>'
        )
    return (
        f'<div class="cambi{" forte" if v.conviene else ""}"><b>Formazione cambiata {_e(r.invariato_dal)}.</b> '
        f"Rispetto a quella consigliata prima (dal {_e(v.dal)}): {_e('; '.join(v.differenze))}. "
        f"<b>Se l'hai già inserita su Leghe, {_e(_perdita(v))}</b>{elenco}</div>"
    )


def _allarmi(r: Rapporto, repo: str | None) -> str:
    """Avvisi che la pagina mostra da sola, guardando l'ora del telefono: manca l'ultimo giro prima della giornata,
    oppure i giri automatici prima della giornata non sono partiti o si sono fermati (GitHub ne salta molti).
    Solo con il workflow, che fa partire l'ultimo giro 45 minuti prima della prima partita."""
    if r.giornata_iniziata or not (r.ultimo_giro_iso and r.inizio_iso and r.creato_iso):
        return ""
    if repo:
        azione = (
            f'Tocca <a href="https://github.com/{_e(repo)}/actions/workflows/consiglio.yml">Aggiorna adesso</a> '
            "(poi <i>Run workflow</i>)"
        )
    else:
        azione = "Lancia di nuovo il programma"
    return (
        f'<div class="allarmi" data-creato="{_e(r.creato_iso)}" data-inizio="{_e(r.inizio_iso)}" '
        f'data-ultimo-giro="{_e(r.ultimo_giro_iso)}" data-finestra="{r.finestra_sveglia_ore:g}">'
        f'<div class="stato allarme" data-caso="ultimo" hidden><b>Manca l\'ultimo aggiornamento</b>, previsto per '
        f"{_e(r.ultimo_giro)}: GitHub non l'ha fatto partire. {azione} e ricarica la pagina dopo 2-3 minuti. "
        "Se non fai in tempo, va bene la formazione qui sotto.</div>"
        '<div class="stato allarme" data-caso="partenza" hidden><b>Gli aggiornamenti prima della giornata non sono '
        f"partiti</b>: GitHub salta spesso i giri programmati. {azione} una volta: da lì ripartono da soli fino "
        "all'ultimo, 45 minuti prima della prima partita.</div>"
        '<div class="stato allarme" data-caso="fermo" hidden><b>Il consiglio non si aggiorna da <span class="ore"></span> '
        f"ore</b>, ma prima della giornata dovrebbe farlo almeno ogni 6. {azione} per farlo ripartire.</div>"
        "</div>"
    )


def _testata(r: Rapporto) -> str:
    x = r.storico[0].resoconto if r.bloccata and r.storico else None
    dato = lambda v, k, c="": f'<div class="t-dato{c}"><b>{v}</b><span>{k}</span></div>'  # noqa: E731
    celle = [dato(_e(r.modulo), "modulo", " modulo-t")]
    if x is not None:
        celle.append(dato(_num(r.punteggio), "previsti"))
        celle.append(dato(_fv(x.punti), "punti" if x.completo else "punti finora", " punti-t"))
    else:
        celle.append(dato(_num(r.gol_fanta_attesi, 1), "gol fanta attesi"))
        celle.append(dato(_num(r.punteggio), "punti previsti" if r.bloccata else "punti attesi", " punti-t"))
    return f'<div class="testata">{"".join(celle)}</div>'


def _legenda(r: Rapporto) -> str:
    chip = ('(<span class="tit sicuro">sicuro</span> <span class="tit incerto">incerto</span> '
            '<span class="tit rischio">a rischio</span>)')
    if _esiti(r):
        return (
            '<p class="nota legenda">Numero in alto: fantavoto vero; in grigio quello previsto se gioca per chi deve ancora giocare. '
            f"In basso: voto in pagella o, per chi deve ancora giocare, probabilità di partire titolare {chip}. "
            "Tocca un giocatore per la sua scheda.</p>"
        )
    return (f'<p class="nota legenda">Numero in alto: fantavoto previsto se gioca. In basso: probabilità di partire '
            f"titolare {chip}. Tocca un giocatore per la sua scheda.</p>")


ICONE = {
    "formazione": '<path d="M4 4h16v16H4z M4 12h16 M12 12m-3 0a3 3 0 1 0 6 0a3 3 0 1 0 -6 0"/>',
    "previsione": '<path d="M4 20V10 M10 20V4 M16 20v-7 M22 20H2"/>',
    "partite": '<path d="M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0 -18 0 M12 7l4 3-1.5 4.5h-5L8 10z"/>',
    "rosa": '<path d="M9 8m-3.5 0a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0 -7 0 M2 20c0-4 3-6 7-6s7 2 7 6 M16 4.5a3.5 3.5 0 0 1 0 7 M18 14c2.5.6 4 2.6 4 6"/>',
    "altro": '<path d="M5 12h.01 M12 12h.01 M19 12h.01"/>',
}


def _vista(nome: str, contenuto: str) -> str:
    return f'<div class="vista" id="vista-{nome}" data-vista="{nome}">{contenuto}</div>'


def _navigazione(viste: list[tuple[str, str]], segnalate: set[str]) -> str:
    voci = "".join(
        f'<button type="button" class="tab" data-tab="{nome}" aria-controls="vista-{nome}">'
        f'<svg viewBox="0 0 24 24" aria-hidden="true">{ICONE[nome]}</svg>'
        f'<span>{_e(etichetta)}</span>{"<i class=punto></i>" if nome in segnalate else ""}</button>'
        for nome, etichetta in viste
    )
    return f'<nav class="schede-nav" aria-label="Sezioni">{voci}</nav>'


def html(r: Rapporto, repo: str | None = None) -> str:
    avvisi = (
        '<section class="scheda avvisi"><h2>Avvisi</h2><ul class="semplice">'
        + "".join(f"<li>{_e(a)}</li>" for a in r.avvisi)
        + "</ul></section>"
        if r.avvisi
        else ""
    )
    aggiorna = ""
    if repo:
        aggiorna = f"""
<section class="scheda">
  <h2>Aggiornare</h2>
  <ul class="semplice">
    <li>Il consiglio si aggiorna da solo più volte al giorno.</li>
    <li><a href="https://github.com/{_e(repo)}/actions/workflows/consiglio.yml">Aggiorna adesso</a>: tocca <i>Run workflow</i>, poi ricarica questa pagina dopo 2-3 minuti.</li>
    <li><a href="https://github.com/{_e(repo)}/upload/main/rosa">Carica un nuovo export della rosa</a> da Leghe (file CSV, senza rinominarlo): il consiglio si ricalcola da solo.</li>
  </ul>
</section>"""
    info = "".join(f"<li>{_e(x)}</li>" for x in r.info)
    periodo = f"{_e(r.inizio_giornata)} → {_e(r.fine_giornata)}" if r.inizio_giornata else ""
    formazione = f"""{_versioni(r)}
<section class="scheda pulita">
{_testata(r)}
{_campo(r)}
{_legenda(r)}
{_panchina(r)}
</section>
{_andata(r) if r.bloccata else ""}
{_leghe(r)}"""
    viste = [("formazione", "Formazione", formazione)]
    if not r.bloccata:
        viste.append(("previsione", "Previsione", f"{_riepilogo(r)}{_andata(r)}{_alternative(r)}{_moduli(r)}"))
    viste += [
        ("partite", "Partite", _partite(r) or '<section class="scheda"><p>Nessuna partita.</p></section>'),
        ("rosa", "Rosa", _rosa(r)),
        ("altro", "Altro", f"""{avvisi}
{aggiorna}
<section class="scheda info"><h2>Dati usati</h2><ul class="semplice">{info}</ul>
{_affidabilita(r)}
<p class="nota">Probabili formazioni da SOS Fanta, statistiche e partite da FotMob, quote da The Odds API, medie dall'export di Leghe Fantacalcio.
Effetti sul voto, medie di ruolo e peso del rating FotMob ricavati dai voti ufficiali delle stagioni passate; modello tattico
delle partite tarato e verificato sulle partite delle stagioni passate.</p></section>"""),
    ]
    segnalate = {"altro"} if r.avvisi else set()
    return f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Formazione {_e(r.modulo)} · {_num(r.punteggio)} punti</title>
<meta name="theme-color" content="#0f3d22">
<link rel="manifest" href="manifest.webmanifest">
<link rel="icon" href="icona-192.png">
<link rel="apple-touch-icon" href="icona-180.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Formazione">
<script>document.documentElement.classList.add("js")</script>
<style>{STILE}</style>
</head>
<body>
<header>
  <div class="testa-dentro">
    <div class="testa-riga">
      <p class="occhiello">Fantacalcio · consiglio</p>
      <button type="button" class="ricarica" data-ricarica aria-label="Ricarica la pagina">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 5.7 M20 4v7h-7"/></svg></button>
    </div>
    <h1>Formazione consigliata</h1>
    <p class="periodo">{periodo}</p>
    {_consegna(r)}
    <p class="aggiornato">Aggiornato {_e(r.creato)}</p>
  </div>
</header>
<main>
{_allarmi(r, repo)}
{_stato(r)}
{"".join(_vista(nome, contenuto) for nome, _, contenuto in viste)}
</main>
{_navigazione([(nome, etichetta) for nome, etichetta, _ in viste], segnalate)}
<div class="avviso-copia" role="status" aria-live="polite"></div>
{_schede(r)}
{SCRIPT}
</body>
</html>
"""


def scrivi(r: Rapporto, cartella: Path, repo: str | None = None) -> None:
    cartella = Path(cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    repo = repo or os.environ.get("GITHUB_REPOSITORY")
    (cartella / "index.html").write_text(html(r, repo), encoding="utf-8")
    (cartella / "rapporto.json").write_text(
        json.dumps(r.come_dizionario(), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    for f in STATICI.iterdir():
        if f.is_file():
            shutil.copy(f, cartella / f.name)


SCRIPT = """<script>
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");
(function () {
  // Quanto manca alla consegna e avvisi sugli aggiornamenti: si ricalcolano ogni 30 secondi con l'ora del telefono.
  var MIN = 60000, ORA = 60 * MIN;
  function tra(ms) {
    var minuti = Math.max(1, Math.round(ms / MIN));
    if (minuti < 60) return minuti === 1 ? "tra un minuto" : "tra " + minuti + " minuti";
    var ore = Math.floor(minuti / 60), giorni = Math.floor(ore / 24), m = minuti % 60;
    if (giorni >= 2) return "tra " + giorni + " giorni";
    if (giorni === 1) return "tra un giorno" + (ore > 24 ? " e " + (ore - 24) + (ore === 25 ? " ora" : " ore") : "");
    return "tra " + (ore === 1 ? "un'ora" : ore + " ore") + (ore < 3 && m ? " e " + m + (m === 1 ? " minuto" : " minuti") : "");
  }
  function aggiorna() {
    var adesso = Date.now();
    document.querySelectorAll(".mancano[data-quando]").forEach(function (el) {
      var quando = Date.parse(el.dataset.quando);
      el.textContent = quando > adesso ? " · " + tra(quando - adesso) : "";
    });
    var a = document.querySelector(".allarmi");
    if (!a) return;
    var creato = Date.parse(a.dataset.creato), inizio = Date.parse(a.dataset.inizio), giro = Date.parse(a.dataset.ultimoGiro);
    var finestra = (parseFloat(a.dataset.finestra) || 120) * ORA;  // come cli.FINESTRA_SVEGLIA
    var caso = "";
    if (adesso < inizio) {
      // Come in cli.prossimo_giro: un giro partito meno di 10 minuti prima dell'ultimo vale già come ultimo.
      if (adesso >= giro + 10 * MIN && creato < giro - 10 * MIN) caso = "ultimo";
      else if (creato < inizio - finestra && adesso >= inizio - finestra + 4 * ORA) caso = "partenza";
      else if (creato >= inizio - finestra && adesso - creato > 6.5 * ORA) caso = "fermo";
    }
    a.querySelectorAll("[data-caso]").forEach(function (el) { el.hidden = el.dataset.caso !== caso; });
    var ore = a.querySelector(".ore");
    if (ore) ore.textContent = Math.floor((adesso - creato) / ORA);
  }
  aggiorna();
  setInterval(aggiorna, 30000);
})();
(function () {
  // Schede dei giocatori: si aprono toccando un giocatore, si chiudono con la ✕, toccando fuori o con Esc.
  function apri(id) {
    var d = document.getElementById(id);
    if (!d) return;
    if (typeof d.showModal === "function") d.showModal(); else d.setAttribute("open", "");
    if (history.replaceState) history.replaceState(null, "", "#" + id);
  }
  function chiudi(d) {
    if (typeof d.close === "function") d.close(); else d.removeAttribute("open");
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-g]");
    if (b) { apri("g-" + b.dataset.g); return; }
    var d = ev.target.closest("dialog.foglio");
    if (d && (ev.target === d || ev.target.closest("[data-chiudi]"))) chiudi(d);
  });
  document.querySelectorAll("dialog.foglio").forEach(function (d) {
    d.addEventListener("close", function () {
      if (location.hash === "#" + d.id && history.replaceState) history.replaceState(null, "", location.pathname + location.search);
    });
  });
  if (/^#g-[0-9]+$/.test(location.hash)) apri(location.hash.slice(1));

  // Trascinando la scheda verso il basso si chiude.
  document.querySelectorAll(".foglio-dentro").forEach(function (f) {
    var y0 = null, dy = 0;
    f.addEventListener("touchstart", function (ev) {
      y0 = f.scrollTop <= 0 ? ev.touches[0].clientY : null; dy = 0;
    }, { passive: true });
    f.addEventListener("touchmove", function (ev) {
      if (y0 === null) return;
      dy = Math.max(0, ev.touches[0].clientY - y0);
      f.style.transition = "none";
      f.style.transform = dy ? "translateY(" + dy + "px)" : "";
    }, { passive: true });
    f.addEventListener("touchend", function () {
      if (y0 === null) return;
      f.style.transition = ""; f.style.transform = "";
      if (dy > 90) chiudi(f.closest("dialog"));
      y0 = null;
    });
  });
})();
(function () {
  // Sezioni come le schede di una app; si ricorda l'ultima aperta.
  var tabs = document.querySelectorAll(".tab"), viste = document.querySelectorAll(".vista");
  function mostra(nome, scorri) {
    var c = document.getElementById("vista-" + nome);
    if (!c) { nome = "formazione"; }
    viste.forEach(function (v) { v.classList.toggle("attiva", v.dataset.vista === nome); });
    tabs.forEach(function (t) {
      var si = t.dataset.tab === nome;
      t.classList.toggle("attiva", si);
      if (si) t.setAttribute("aria-current", "page"); else t.removeAttribute("aria-current");
    });
    try { sessionStorage.setItem("vista", nome); } catch (e) {}
    if (scorri) window.scrollTo({ top: 0, behavior: "smooth" });
  }
  tabs.forEach(function (t) { t.addEventListener("click", function () { mostra(t.dataset.tab, true); }); });
  var iniziale = "formazione";
  try { iniziale = sessionStorage.getItem("vista") || iniziale; } catch (e) {}
  mostra(iniziale, false);

  // Copia della formazione da inserire su Leghe.
  var avviso = document.querySelector(".avviso-copia"), timer = null;
  function dici(testo) {
    if (!avviso) return;
    avviso.textContent = testo; avviso.classList.add("visibile");
    clearTimeout(timer); timer = setTimeout(function () { avviso.classList.remove("visibile"); }, 2200);
  }
  document.querySelectorAll("[data-copia]").forEach(function (b) {
    b.addEventListener("click", function () {
      var t = document.getElementById(b.dataset.copia);
      if (!t) return;
      var fatto = function () { dici("Formazione copiata"); b.textContent = "Copiata ✓"; setTimeout(function () { b.textContent = "Copia"; }, 2200); };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(t.value).then(fatto, function () { dici("Non riesco a copiare"); });
      } else {
        t.classList.remove("nascosto"); t.select();
        try { document.execCommand("copy"); fatto(); } catch (e) { dici("Non riesco a copiare"); }
        t.classList.add("nascosto");
      }
    });
  });
  document.querySelectorAll("[data-ricarica]").forEach(function (b) {
    b.addEventListener("click", function () { b.classList.add("gira"); location.reload(); });
  });
})();
</script>"""


STILE = """
:root {
  color-scheme: light dark;
  --sfondo: #f2f4f7; --scheda: #ffffff; --scheda2: #f6f7f9; --testo: #101828; --tenue: #667085; --linea: #e6e9ee;
  --ombra: 0 1px 2px rgba(16,24,40,.05), 0 8px 24px -12px rgba(16,24,40,.12);
  --verde: #0b8a4a; --verde-chiaro: #e3f6eb; --accento: #0b8a4a; --testa1: #04150d; --testa2: #0a3a22;
  --campo1: #2b7a45; --campo2: #2f8149; --riga-campo: rgba(255,255,255,.55);
  --pedina: #ffffff; --pedina-testo: #101828;
  --sicuro: #12a05a; --incerto: #e08a00; --rischio: #e23b3b; --stato: #e3f6eb; --iniziata: #fff3dc;
  --pari: #c4cad3; --fuori: #2f6db5;
  --r-P: #f29d0c; --r-D: #16a35a; --r-C: #2f6fe4; --r-A: #e5443b;
}
@media (prefers-color-scheme: dark) {
  :root {
    --sfondo: #0a0e13; --scheda: #121820; --scheda2: #19212b; --testo: #eaf0f6; --tenue: #8d99aa; --linea: #222c38;
    --ombra: 0 1px 0 rgba(255,255,255,.03) inset, 0 10px 30px -18px rgba(0,0,0,.8);
    --verde: #3ddc84; --verde-chiaro: #10301f; --accento: #3ddc84; --testa1: #04100a; --testa2: #0b2c1b;
    --campo1: #17492a; --campo2: #1a5030; --riga-campo: rgba(255,255,255,.32);
    --pedina: #19212b; --pedina-testo: #eaf0f6;
    --sicuro: #3ddc84; --incerto: #ffb547; --rischio: #ff6b6b; --stato: #10301f; --iniziata: #33270f;
    --pari: #3a4552; --fuori: #7fb0ec;
    --r-P: #ffb02e; --r-D: #2fcf78; --r-C: #5b93ff; --r-A: #ff6259;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; background: var(--sfondo); color: var(--testo);
  font: 15px/1.45 -apple-system, BlinkMacSystemFont, "SF Pro Text", Inter, "Segoe UI", Roboto, "Helvetica Neue", sans-serif;
  -webkit-font-smoothing: antialiased; font-feature-settings: "tnum" 1, "cv11" 1;
  padding: 0 env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left); }
body:has(dialog[open]) { overflow: hidden; }
header { color: #fff; padding: calc(env(safe-area-inset-top) + 14px) 18px 46px;
  background:
    radial-gradient(120% 90% at 100% 0%, rgba(61,220,132,.28), transparent 55%),
    radial-gradient(80% 70% at 0% 100%, rgba(47,111,228,.18), transparent 60%),
    linear-gradient(160deg, var(--testa1), var(--testa2)); }
.testa-riga { display: flex; align-items: center; justify-content: space-between; }
.ricarica { width: 36px; height: 36px; border-radius: 50%; border: 0; background: rgba(255,255,255,.14); color: #fff;
  display: inline-flex; align-items: center; justify-content: center; cursor: pointer; -webkit-tap-highlight-color: transparent; }
.ricarica svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; }
.ricarica.gira svg { animation: gira .8s linear infinite; }
@keyframes gira { to { transform: rotate(360deg); } }
.testa-dentro { max-width: 640px; margin: 0 auto; }
.occhiello { margin: 0; font-size: 11px; font-weight: 750; letter-spacing: .14em; text-transform: uppercase; color: #8ef0b8; }
h1 { font-size: 28px; line-height: 1.1; margin: 6px 0 0; letter-spacing: -.025em; font-weight: 800; }
h2 { font-size: 18px; margin: 0 0 8px; letter-spacing: -.015em; font-weight: 750; }
h3 { font-size: 12px; margin: 16px 0 6px; color: var(--tenue); text-transform: uppercase; letter-spacing: .06em; }
header .periodo, header .aggiornato { margin: 4px 0 0; color: rgba(255,255,255,.78); font-size: 13px; }
header .aggiornato { font-size: 12px; color: rgba(255,255,255,.62); }
.consegna { display: inline-flex; align-items: center; gap: 7px; margin: 14px 0 2px; padding: 7px 13px 7px 10px;
  border-radius: 999px; background: rgba(255,255,255,.1); border: 1px solid rgba(255,255,255,.16); font-size: 13.5px; color: #fff;
  -webkit-backdrop-filter: blur(8px); backdrop-filter: blur(8px); }
.consegna b { font-weight: 750; }
.consegna svg { flex: none; width: 17px; height: 17px; fill: none; stroke: currentColor; stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; }
.consegna .mancano { color: #fff; opacity: .85; }
main { padding: 0 12px 40px; max-width: 640px; margin: -30px auto 0; position: relative; }
.js main { padding-bottom: calc(96px + env(safe-area-inset-bottom)); }
.js .vista:not(.attiva) { display: none; }
.vista.attiva { animation: entra .18s ease-out; }
@keyframes entra { from { opacity: .3; transform: translateY(6px); } to { opacity: 1; transform: none; } }

/* Barra delle sezioni, in basso come in una app */
.schede-nav { display: none; }
.js .schede-nav { display: flex; position: fixed; left: 0; right: 0; bottom: 0; z-index: 10; justify-content: center;
  padding: 6px 8px calc(6px + env(safe-area-inset-bottom)); background: color-mix(in srgb, var(--scheda) 88%, transparent);
  -webkit-backdrop-filter: saturate(1.6) blur(14px); backdrop-filter: saturate(1.6) blur(14px);
  border-top: 1px solid var(--linea); }
.tab { position: relative; flex: 1; max-width: 120px; display: flex; flex-direction: column; align-items: center; gap: 2px;
  background: none; border: 0; padding: 6px 2px; border-radius: 12px; color: var(--tenue); font-size: 11px; font-weight: 650;
  cursor: pointer; -webkit-tap-highlight-color: transparent; }
.tab svg { width: 24px; height: 24px; fill: none; stroke: currentColor; stroke-width: 1.9; stroke-linecap: round; stroke-linejoin: round; }
.tab.attiva { color: var(--verde); }
.tab.attiva svg { background: var(--verde-chiaro); border-radius: 999px; width: 52px; padding: 0 14px; box-sizing: content-box; margin: 0 -14px; }
.tab .punto { position: absolute; top: 5px; right: calc(50% - 16px); width: 8px; height: 8px; border-radius: 50%; background: var(--rischio); }

/* Da inserire su Leghe */
.riga-titolo { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 4px; }
.riga-titolo h2 { margin: 0; }
.copia { border: 0; border-radius: 999px; padding: 8px 16px; background: var(--verde); color: var(--scheda); font-weight: 750;
  font-size: 14px; cursor: pointer; -webkit-tap-highlight-color: transparent; min-width: 92px; }
.copia:active { transform: scale(.96); }
ol.passi { list-style: none; counter-reset: passo; margin: 8px 0 0; padding: 0; }
ol.passi > li { counter-increment: passo; position: relative; padding: 10px 0 10px 34px; border-top: 1px solid var(--linea); }
ol.passi > li:first-child { border-top: 0; }
ol.passi > li::before { content: counter(passo); position: absolute; left: 0; top: 9px; width: 24px; height: 24px; border-radius: 50%;
  background: var(--sfondo); color: var(--tenue); font-size: 12px; font-weight: 800; display: flex; align-items: center; justify-content: center; }
.passo { display: block; font-size: 12px; font-weight: 700; color: var(--tenue); text-transform: uppercase; letter-spacing: .05em; margin-bottom: 4px; }
ol.passi .modulo { font-size: 20px; }
ol.passi p { margin: 0; }
.riga-leghe { display: flex; gap: 8px; align-items: flex-start; padding: 3px 0; font-weight: 600; }
.riga-leghe .ruolo-badge { margin-top: 0; }
.nascosto { position: absolute; left: -9999px; width: 1px; height: 1px; opacity: 0; }
.avviso-copia { position: fixed; left: 50%; bottom: calc(86px + env(safe-area-inset-bottom)); transform: translate(-50%, 20px);
  background: var(--testo); color: var(--scheda); padding: 9px 16px; border-radius: 999px; font-size: 14px; font-weight: 650;
  opacity: 0; pointer-events: none; transition: opacity .2s, transform .2s; z-index: 20; }
.avviso-copia.visibile { opacity: 1; transform: translate(-50%, 0); }
.scheda { background: var(--scheda); border-radius: 22px; padding: 18px; margin: 12px 0; box-shadow: var(--ombra);
  border: 1px solid var(--linea); }
.scheda.pulita { padding: 12px 10px 10px; }
.testata { display: grid; grid-template-columns: 1fr auto 1fr; align-items: end; padding: 4px 8px 12px; }
.t-dato { display: flex; flex-direction: column; align-items: center; font-size: 11.5px; color: var(--tenue); line-height: 1.2; }
.t-dato b { color: var(--testo); font-size: 22px; line-height: 1.1; font-weight: 800; font-variant-numeric: tabular-nums; letter-spacing: -.02em; }
.t-dato span { text-transform: uppercase; letter-spacing: .06em; font-size: 10.5px; font-weight: 650; margin-top: 2px; }
.t-dato:first-child { align-items: flex-start; } .t-dato:last-child { align-items: flex-end; }
.t-dato.modulo-t b { color: var(--verde); }
.t-dato.punti-t b { font-size: 32px; color: var(--accento); }
.stato { background: var(--stato); border-radius: 14px; padding: 11px 14px; margin: 10px 0; font-size: 14px; box-shadow: var(--ombra); }
main > .stato:first-child, main > .allarmi + .stato { margin-top: 0; }
.stato.iniziata { background: var(--iniziata); }
.stato.allarme { background: var(--iniziata); border-left: 4px solid var(--rischio); }
.mancano { color: var(--tenue); white-space: nowrap; }
.invariata { display: flex; gap: 8px; align-items: flex-start; background: var(--scheda); color: var(--tenue); font-size: 13px;
  border-radius: 14px; padding: 9px 12px; margin: 0 0 10px; box-shadow: var(--ombra); }
.invariata svg { flex: none; width: 18px; height: 18px; fill: none; stroke: var(--sicuro); stroke-width: 2.6; stroke-linecap: round; stroke-linejoin: round; }
.cambi { background: var(--scheda); border-left: 4px solid var(--pari); border-radius: 14px; padding: 11px 14px;
  margin: 10px 0; font-size: 14px; box-shadow: var(--ombra); }
.cambi.forte { background: var(--iniziata); border-left-color: var(--incerto); }
.cambi details.versioni { margin-top: 8px; }
.cambi details.versioni > summary { font-weight: 600; color: var(--verde); }
.cambi ul.semplice li { margin: 4px 0; }
.nota { color: var(--tenue); font-size: 13px; margin: 8px 0 0; }
.riepilogo .punti { display: flex; flex-direction: column; align-items: flex-start; }
.modulo { font-weight: 750; color: var(--verde); font-size: 15px; }
.totale { color: var(--accento); font-size: 52px; font-weight: 850; line-height: 1.05; letter-spacing: -.02em; font-variant-numeric: tabular-nums; }
.sotto { color: var(--tenue); font-size: 13px; }
.dati { display: flex; gap: 18px; margin-top: 14px; flex-wrap: wrap; }
.dato { display: flex; gap: 8px; align-items: center; font-size: 12px; color: var(--tenue); }
.dato .grande { font-size: 22px; font-weight: 750; color: var(--testo); font-variant-numeric: tabular-nums; }
.distribuzione { display: flex; gap: 8px; align-items: flex-end; height: 96px; margin-top: 16px; }
.barra { flex: 1; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center;
  position: relative; padding-bottom: 18px; }
.barra .riempi { width: 100%; background: linear-gradient(180deg, var(--testa2), var(--verde)); border-radius: 8px 8px 3px 3px; min-height: 2px; }
.barra .val { font-size: 11px; color: var(--tenue); order: -1; }
.barra .etichetta { position: absolute; bottom: 0; font-size: 12px; font-weight: 650; }

/* Campo */
.campo { position: relative; overflow: hidden; border-radius: 16px; padding: 22px 4px 18px; display: flex; flex-direction: column; gap: 16px;
  background:
    linear-gradient(var(--riga-campo), var(--riga-campo)) center / 100% 1.5px no-repeat,
    radial-gradient(circle at 50% 50%, transparent 0 46px, var(--riga-campo) 46.5px 48px, transparent 48.5px),
    radial-gradient(circle at 50% 50%, var(--riga-campo) 0 3px, transparent 3.5px),
    repeating-linear-gradient(180deg, var(--campo1) 0 52px, var(--campo2) 52px 104px);
  box-shadow: inset 0 0 0 1.5px var(--riga-campo), inset 0 0 60px rgba(0,0,0,.25); }
.campo::before, .campo::after { content: ""; position: absolute; left: 24%; right: 24%; height: 50px; border: 1.5px solid var(--riga-campo); pointer-events: none; }
.campo::before { top: -1.5px; }
.campo::after { bottom: -1.5px; }
.linea { display: flex; justify-content: space-evenly; gap: 4px; position: relative; z-index: 1; }
button { font: inherit; color: inherit; }
.pedina { flex: 1 1 0; max-width: 92px; min-width: 0; background: none; border: 0; padding: 0 2px; color: #fff;
  display: flex; flex-direction: column; align-items: center; text-align: center; cursor: pointer;
  transition: transform .12s ease; -webkit-tap-highlight-color: transparent; }
.pedina:active, .panchinaro:active, .riga-g:active { transform: scale(.95); }
.pedina.r-P { --ruolo: var(--r-P); } .pedina.r-D { --ruolo: var(--r-D); } .pedina.r-C { --ruolo: var(--r-C); } .pedina.r-A { --ruolo: var(--r-A); }
.gettone { position: relative; width: 52px; height: 52px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
  background: radial-gradient(circle at 32% 26%, color-mix(in srgb, var(--ruolo) 55%, #fff), var(--ruolo) 62%, color-mix(in srgb, var(--ruolo) 70%, #000));
  box-shadow: 0 0 0 2.5px rgba(255,255,255,.9), 0 6px 14px rgba(0,0,0,.35); margin-bottom: 11px; }
.pedina .fv { color: #fff; font-weight: 850; font-size: 18px; line-height: 1; letter-spacing: -.02em; font-variant-numeric: tabular-nums;
  text-shadow: 0 1px 2px rgba(0,0,0,.35); }
.pedina .fv.atteso { opacity: .75; font-weight: 700; }
.pedina .tit { position: absolute; left: 50%; bottom: -9px; transform: translateX(-50%); margin: 0; font-size: 10px; padding: 1px 6px;
  box-shadow: 0 0 0 2px var(--campo1); }
.pedina.dubbio .gettone { box-shadow: 0 0 0 2.5px var(--rischio), 0 0 0 5px rgba(255,255,255,.35), 0 6px 14px rgba(0,0,0,.35); }
.pedina .nome { font-weight: 750; font-size: 12px; line-height: 1.15; max-width: 100%; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis; padding: 2px 5px; border-radius: 6px;
  background: rgba(0,0,0,.38); -webkit-backdrop-filter: blur(4px); backdrop-filter: blur(4px); }
.pedina .nome.lungo { font-size: 10.5px; letter-spacing: -.01em; }
.pedina .avv { font-size: 10.5px; color: rgba(255,255,255,.82); line-height: 1.2; overflow-wrap: anywhere; margin-top: 2px;
  text-shadow: 0 1px 2px rgba(0,0,0,.5); }
.pedina .sw { font-size: 10px; color: #fff; font-weight: 700; margin-top: 3px; padding: 1px 6px; border-radius: 999px;
  background: color-mix(in srgb, var(--accento) 45%, rgba(0,0,0,.4)); }
.lontano { opacity: .5; }
.tit { font-size: 11px; font-weight: 800; border-radius: 999px; padding: 1px 7px; margin-top: 4px; color: #fff; white-space: nowrap;
  font-variant-numeric: tabular-nums; }
.tit.sicuro { background: var(--sicuro); } .tit.incerto { background: var(--incerto); } .tit.rischio { background: var(--rischio); }
.tit.voto { background: #101828; }
@media (prefers-color-scheme: dark) { .tit { color: #06110a; } .tit.voto { background: #eaf0f6; } }
.legenda { padding: 0 4px; }
.legenda .tit { font-size: 10px; }

/* Panchina sotto il campo */
.panca-campo { border-top: 1px solid var(--linea); margin-top: 12px; padding: 12px 4px 2px; }
.panca-ruolo { display: flex; gap: 10px; align-items: flex-start; padding: 6px 0; }
.panca-ruolo + .panca-ruolo { border-top: 1px dashed var(--linea); }
.ruolo-badge { flex: none; width: 26px; height: 26px; border-radius: 8px; display: inline-flex; align-items: center; justify-content: center;
  font-weight: 800; font-size: 13px; color: #fff; background: var(--verde); margin-top: 6px; }
.ruolo-badge.r-P { background: var(--r-P); } .ruolo-badge.r-D { background: var(--r-D); }
.ruolo-badge.r-C { background: var(--r-C); } .ruolo-badge.r-A { background: var(--r-A); }
@media (prefers-color-scheme: dark) { .ruolo-badge { color: #111; } }
.piccolo-badge { width: 22px; height: 22px; font-size: 11px; border-radius: 7px; margin-top: 0; }
.panca-giocatori { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.panchinaro, .riga-g { display: flex; align-items: center; gap: 10px; width: 100%; text-align: left; background: none; border: 0;
  padding: 7px 4px; border-radius: 10px; cursor: pointer; transition: transform .12s ease, background .12s;
  -webkit-tap-highlight-color: transparent; }
.panchinaro:hover, .riga-g:hover { background: var(--sfondo); }
.panchinaro .ord { width: 16px; color: var(--tenue); font-size: 12px; font-weight: 700; font-variant-numeric: tabular-nums; }
.chi { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.chi .nome { font-weight: 650; overflow-wrap: anywhere; }
.valore { display: flex; flex-direction: column; align-items: center; min-width: 66px; padding: 5px 8px; border-radius: 12px;
  background: var(--scheda2); border: 1px solid var(--linea); }
.valore .fv { font-weight: 850; font-size: 17px; font-variant-numeric: tabular-nums; line-height: 1.1; letter-spacing: -.02em; }
.pv { font-size: 11px; font-weight: 650; white-space: nowrap; }
.pv.sicuro { color: var(--sicuro); } .pv.incerto { color: var(--incerto); } .pv.rischio { color: var(--rischio); } .pv.voto { color: var(--tenue); }
.panca-campo h2 { font-size: 15px; margin: 0; }
.panca-testa { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 2px; }
.panca-campo .nota { margin-top: 6px; }

ul.semplice { margin: 0; padding-left: 18px; } ul.semplice li { margin: 5px 0; }
ul.alternative { list-style: none; margin: 0; padding: 0; }
ul.alternative li { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 0; border-top: 1px solid var(--linea); }
ul.alternative li:first-child { border-top: 0; }
.ord { width: 20px; color: var(--tenue); font-variant-numeric: tabular-nums; }
.piccolo { color: var(--tenue); font-size: 12px; }
.diff { font-variant-numeric: tabular-nums; color: var(--tenue); white-space: nowrap; font-weight: 600; }
details { border-top: 1px solid var(--linea); }
summary { display: flex; align-items: center; gap: 8px; padding: 10px 0; cursor: pointer; list-style: none; }
summary::-webkit-details-marker { display: none; }
summary .nome { flex: 1; font-weight: 600; }
.fvs { font-weight: 850; font-variant-numeric: tabular-nums; min-width: 3.2em; text-align: center; font-size: 16px; padding: 4px 6px;
  border-radius: 10px; background: var(--scheda2); border: 1px solid var(--linea); letter-spacing: -.02em; }
.campo-segno { font-size: 10px; font-weight: 750; color: var(--verde); background: var(--verde-chiaro);
  border-radius: 999px; padding: 1px 6px; margin-left: 4px; vertical-align: 2px; white-space: nowrap; }
.lista-g .riga-g { border-top: 1px solid var(--linea); border-radius: 0; }
.lista-g .riga-g:first-child { border-top: 0; }
.riga-g .tit { margin: 0; }
dl { display: grid; grid-template-columns: 1fr auto; gap: 6px 12px; margin: 0 0 10px; font-size: 13.5px; }
dt { color: var(--tenue); } dd { margin: 0; text-align: right; font-variant-numeric: tabular-nums; font-weight: 600; }
a { color: var(--verde); font-weight: 650; }
.avvisi { border-left: 4px solid var(--incerto); }
.partite summary { display: block; }
.incontro { display: flex; flex-direction: column; gap: 6px; }
.riga-incontro { display: flex; justify-content: space-between; gap: 10px; align-items: baseline; }
.squadre { font-weight: 650; }
.golatt { font-weight: 800; font-variant-numeric: tabular-nums; white-space: nowrap; }
.barra1x2 { display: flex; height: 7px; border-radius: 4px; overflow: hidden; background: var(--linea); }
.barra1x2 .u { background: var(--verde); } .barra1x2 .x { background: var(--pari); } .barra1x2 .d { background: var(--fuori); }
.esiti { font-size: 12px; color: var(--tenue); font-variant-numeric: tabular-nums; }
.miei { display: block; color: var(--testo); margin-top: 1px; font-size: 12px; }
.risultati { font-size: 12px; color: var(--testo); font-variant-numeric: tabular-nums; font-weight: 600; }
.risultati span, .risultati i { color: var(--tenue); font-weight: 400; font-style: normal; }
.miei b { font-weight: 650; }
.dettaglio { padding: 2px 0 12px; }
.dettaglio dl { margin-top: 6px; }
table.confronto { width: 100%; border-collapse: collapse; font-size: 13px; margin: 10px 0; font-variant-numeric: tabular-nums; }
table.confronto caption { text-align: left; color: var(--tenue); font-size: 12px; font-weight: 650; padding-bottom: 4px; }
table.confronto th { font-weight: 650; text-align: right; padding: 3px 0 3px 8px; overflow-wrap: anywhere; }
table.confronto td { text-align: right; padding: 4px 0 4px 8px; border-top: 1px solid var(--linea); white-space: nowrap; }
table.confronto td:first-child { text-align: left; color: var(--tenue); padding-left: 0; white-space: normal; }
.posto { color: var(--tenue); font-size: 11px; }
ul.note { margin-top: 8px; font-size: 13px; }
.andata .punti { display: flex; flex-direction: column; align-items: flex-start; margin-top: 6px; }
details.posti { margin-top: 8px; }
details.posti > summary { font-weight: 650; color: var(--verde); }
ul.posti { list-style: none; margin: 0 0 6px; padding: 0; }
ul.posti li { display: flex; align-items: center; gap: 8px; padding: 7px 0; border-top: 1px solid var(--linea); }
ul.posti li:first-child { border-top: 0; }
.posti .ruolo { width: 16px; color: var(--tenue); font-weight: 750; font-size: 12px; }
.posti .chi b { font-weight: 600; overflow-wrap: anywhere; }
.posti .attesa .chi b, .posti .attesa .fvs { color: var(--tenue); }
table.storico th { overflow-wrap: normal; white-space: nowrap; }
table.storico tr.media td { font-weight: 750; }
details.affidabilita { margin-top: 10px; }
details.come { border-top: 0; margin-bottom: 6px; }
details.come > summary { font-weight: 650; color: var(--verde); font-size: 13px; padding: 6px 0; }
details.come .nota { margin: 0 0 8px; }
details.affidabilita > summary { font-weight: 650; color: var(--verde); }
details.affidabilita th { white-space: nowrap; }

/* Scheda del giocatore */
dialog.foglio { padding: 0; border: 0; background: transparent; color: var(--testo); max-width: 560px; width: 100%;
  max-height: 100%; margin: auto auto 0; }
dialog.foglio::backdrop { background: rgba(5,15,9,.55); }
.foglio-dentro { transition: transform .2s ease; background: var(--scheda); border-radius: 22px 22px 0 0; padding: 10px 18px calc(22px + env(safe-area-inset-bottom));
  max-height: 88vh; overflow-y: auto; box-shadow: 0 -8px 30px rgba(0,0,0,.25); animation: sale .22s ease-out; }
.foglio-dentro::before { content: ""; display: block; width: 40px; height: 5px; border-radius: 3px; background: var(--linea); margin: 0 auto 12px; }
@keyframes sale { from { transform: translateY(40px); opacity: .4; } to { transform: none; opacity: 1; } }
@media (min-width: 600px) { dialog.foglio { margin: auto; } .foglio-dentro { border-radius: 22px; } }
.foglio-testa { display: flex; gap: 12px; align-items: flex-start; }
.foglio-testa .ruolo-badge { width: 40px; height: 40px; border-radius: 12px; font-size: 18px; margin-top: 2px; }
.foglio-titolo { flex: 1; min-width: 0; }
.foglio-titolo h2 { font-size: 22px; margin: 0; overflow-wrap: anywhere; }
.foglio-titolo .piccolo { margin: 2px 0 0; }
.chiudi { flex: none; width: 34px; height: 34px; border-radius: 50%; border: 0; background: var(--sfondo); color: var(--tenue);
  font-size: 15px; cursor: pointer; }
.dove { margin: 12px 0 0; font-size: 13.5px; font-weight: 650; color: var(--verde); background: var(--verde-chiaro);
  border-radius: 10px; padding: 7px 10px; }
.oggi { margin-top: 8px; font-size: 13.5px; background: var(--iniziata); border-radius: 10px; padding: 7px 10px; }
.cifre { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 14px; }
.cifra.principale { grid-column: 1 / -1; padding: 12px 8px; font-size: 13px; }
.cifra.principale .grande { font-size: 40px; line-height: 1; letter-spacing: -.02em; margin-bottom: 4px; }
.cifra small { font-size: 12px; margin-top: 3px; }
.cifra .grande.sicuro { color: var(--sicuro); } .cifra .grande.incerto { color: var(--incerto); } .cifra .grande.rischio { color: var(--rischio); }
.cifra { background: var(--scheda2); border: 1px solid var(--linea); border-radius: 12px; padding: 9px 4px; display: flex; flex-direction: column; align-items: center;
  text-align: center; font-size: 11px; color: var(--tenue); line-height: 1.2; }
.cifra .grande { font-size: 20px; font-weight: 800; color: var(--testo); font-variant-numeric: tabular-nums; margin-bottom: 2px; }
.probs { display: flex; flex-direction: column; gap: 7px; margin: 4px 0 12px; }
.prob { display: grid; grid-template-columns: 96px 1fr 42px; align-items: center; gap: 10px; font-size: 13.5px; }
.prob .et { color: var(--tenue); }
.prob .traccia { height: 8px; border-radius: 4px; background: var(--linea); overflow: hidden; }
.prob .traccia i { display: block; height: 100%; border-radius: 4px; background: linear-gradient(90deg, var(--testa2), var(--verde)); }
.prob .v { text-align: right; font-weight: 700; font-variant-numeric: tabular-nums; }
@media (prefers-reduced-motion: reduce) { .foglio-dentro { animation: none; } .pedina, .panchinaro, .riga-g { transition: none; } }
"""
