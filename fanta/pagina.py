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
from fanta.rapporto import Giocatore, PartitaRapporto, Rapporto, testo_scelta

STATICI = Path(__file__).parent / "web"
NOMI_RUOLI = {"P": "Portieri", "D": "Difensori", "C": "Centrocampisti", "A": "Attaccanti"}


def _e(x) -> str:
    return escape(str(x))


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{100 * x:.0f}%"


def _num(x: float | None, cifre: int = 1) -> str:
    return "–" if x is None else f"{x:.{cifre}f}".replace(".", ",").replace("-", "−")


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


def _campo(r: Rapporto) -> str:
    in_switch = {s: b for s, b in r.switch}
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
            celle.append(
                f'<div class="pedina">'
                f'<span class="fv">{_num(g.fv_atteso)}</span>'
                f'<span class="nome">{_e(g.nome)}</span>'
                f'<span class="avv">{_e(_partita_breve(g))}</span>'
                f'<span class="tit {_classe_titolare(g.p_titolare)}">{_pct(g.p_titolare)}</span>'
                f"{switch}</div>"
            )
        righe.append(f'<div class="linea">{"".join(celle)}</div>')
    return f'<div class="campo">{"".join(righe)}</div>'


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


def _switch(r: Rapporto) -> str:
    if not r.switch:
        return ""
    voci = "".join(
        f"<li><b>{_e(r.g(s).nome)} ⇄ {_e(r.g(b).nome)}</b>: se {_e(r.g(s).nome)} non parte titolare, gioca {_e(r.g(b).nome)}.</li>"
        for s, b in r.switch
    )
    return f'<section class="scheda"><h2>Switch</h2><ul class="semplice">{voci}</ul></section>'


def _panchina(r: Rapporto) -> str:
    gruppi = []
    for ruolo in RUOLI:
        voci = "".join(
            f'<li><span class="ord">{n}</span><span class="nome">{_e(r.g(i).nome)}</span>'
            f'<span class="piccolo">{_e(_partita_breve(r.g(i)))}</span>'
            f'<span class="tit {_classe_titolare(r.g(i).p_voto)}">{_pct(r.g(i).p_voto)}</span></li>'
            for n, i in enumerate(r.panchina[ruolo], 1)
        )
        gruppi.append(f'<div class="gruppo"><h3>{ruolo}</h3><ol class="panca">{voci or "<li>–</li>"}</ol></div>')
    return (
        '<section class="scheda"><h2>Panchina</h2>'
        '<p class="nota">Ordine di ingresso ruolo per ruolo. A destra la probabilità che prenda voto.</p>'
        f'{"".join(gruppi)}</section>'
    )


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
  <div class="esiti">1 {_pct(p.p_casa)} · X {_pct(p.p_pareggio)} · 2 {_pct(p.p_trasferta)}{chip}</div>
</div></summary>
<div class="dettaglio">
<p class="piccolo">{_e(p.inizio or "")}{possesso}</p>
<dl>
<dt>Risultato più probabile</dt><dd>{_e(p.risultato)} ({_pct(p.p_risultato)})</dd>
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
        '<p class="nota">Gol attesi di ogni squadra, probabilità di 1, X e 2 e, in grassetto, i tuoi giocatori tra gli 11 '
        "consigliati. Tocca una partita per i dettagli: da quali fasi di gioco arrivano i gol attesi e i numeri delle "
        f"due squadre. Quando ci sono le quote, i gol attesi sono per il {100 * PESO_QUOTE_SQUADRE:.0f}% dalle quote e per il "
        f"{100 * (1 - PESO_QUOTE_SQUADRE):.0f}% dal modello tattico. "
        "PPDA: passaggi lasciati fare all'avversario nella sua metà campo per ogni contrasto, intercetto o fallo "
        "(più basso = pressing più intenso).</p>"
        f'{"".join(_partita(p) for p in con_miei)}{altre_html}</section>'
    )


def _rosa(r: Rapporto) -> str:
    in_campo = {i for v in r.titolari.values() for i in v}
    gruppi = []
    for ruolo in RUOLI:
        voci = []
        for g in sorted((g for g in r.giocatori if g.ruolo == ruolo), key=lambda g: -g.fv_atteso):
            portiere = ruolo == "P"
            righe = [
                ("Partita", f"{_partita_breve(g)}" + (f" · {g.inizio}" if g.inizio else "")),
                ("Titolare (SOS Fanta)", _pct(g.p_titolare)),
                ("Prende voto", _pct(g.p_voto)),
                ("Voto se gioca", _num(g.voto_se_gioca, 2)),
                ("Fantavoto se gioca", _num(g.fv_se_gioca, 2)),
            ]
            if portiere:
                righe.append(("Porta inviolata", _pct(g.p_porta_inviolata)))
            else:
                righe += [
                    ("Gol (almeno uno)", _pct(g.p_gol)),
                    ("Assist (almeno uno)", _pct(g.p_assist)),
                    ("Quote: gol / assist se gioca", f"{_pct(g.quota_gol)} / {_pct(g.quota_assist)}"),
                ]
            righe += [
                ("Media Voto / Fanta Media Leghe", f"{_num(g.media_voto, 2)} / {_num(g.fanta_media, 2)}"
                 + (f" ({g.partite_a_voto} partite)" if g.partite_a_voto else "")),
                ("Medie da", g.fonte_medie),
                ("Stato SOS Fanta", g.stato),
            ]
            tabella = "".join(f"<dt>{_e(k)}</dt><dd>{_e(v)}</dd>" for k, v in righe)
            segno = ' <span class="campo-segno">in campo</span>' if g.indice in in_campo else ""
            voci.append(
                f'<details><summary><span class="nome">{_e(g.nome)}{segno}</span>'
                f'<span class="piccolo">{_e(g.squadra)}</span>'
                f'<span class="fvs">{_num(g.fv_atteso)}</span></summary><dl>{tabella}</dl></details>'
            )
        gruppi.append(f"<h3>{NOMI_RUOLI[ruolo]}</h3>{''.join(voci)}")
    return (
        '<section class="scheda rosa"><h2>Tutta la rosa</h2>'
        '<p class="nota">A destra il fantavoto atteso, contando 0 quando non gioca. Tocca un giocatore per i dettagli.</p>'
        f'{"".join(gruppi)}</section>'
    )


def _stato(r: Rapporto) -> str:
    if r.giornata_iniziata:
        return f'<div class="stato iniziata">La giornata è iniziata ({_e(r.inizio_giornata)}). Il consiglio per la prossima arriva quando SOS Fanta pubblica le nuove probabili formazioni.</div>'
    if r.inizio_giornata:
        return f'<div class="stato">Consegna la formazione prima di <b>{_e(r.inizio_giornata)}</b></div>'
    return ""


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
    return f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Formazione {_e(r.modulo)} · {_num(r.punteggio)} punti</title>
<meta name="theme-color" content="#14532d">
<link rel="manifest" href="manifest.webmanifest">
<link rel="icon" href="icona-192.png">
<link rel="apple-touch-icon" href="icona-180.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Formazione">
<style>{STILE}</style>
</head>
<body>
<header>
  <h1>Formazione consigliata</h1>
  <p class="periodo">{periodo}</p>
  <p class="aggiornato">Aggiornato {_e(r.creato)}</p>
</header>
<main>
{_stato(r)}
<section class="scheda pulita">
<div class="testata"><span class="modulo">{_e(r.modulo)}</span><span><b>{_num(r.punteggio)}</b> punti attesi</span></div>
{_campo(r)}
<p class="nota legenda">Numero in alto: fantavoto atteso. In basso: probabilità di partire titolare
(<span class="tit sicuro">sicuro</span> <span class="tit incerto">incerto</span> <span class="tit rischio">a rischio</span>).</p>
</section>
{_switch(r)}
{_riepilogo(r)}
{_panchina(r)}
{_alternative(r)}
{_moduli(r)}
{avvisi}
{_partite(r)}
{_rosa(r)}
{aggiorna}
<section class="scheda info"><h2>Dati usati</h2><ul class="semplice">{info}</ul>
<p class="nota">Probabili formazioni da SOS Fanta, statistiche e partite da FotMob, quote da The Odds API, medie dall'export di Leghe Fantacalcio.
Effetti sul voto, medie di ruolo e peso del rating FotMob ricavati dai voti ufficiali delle stagioni passate; modello tattico
delle partite tarato e verificato sulle partite delle stagioni passate.</p></section>
</main>
<script>
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");
</script>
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


STILE = """
:root {
  --sfondo: #f3f4f1; --scheda: #ffffff; --testo: #1c1f1d; --tenue: #636b66; --linea: #e3e6e2;
  --verde: #14532d; --campo1: #2f7d46; --campo2: #2a7340; --pedina: #ffffffee; --pedina-testo: #1c1f1d;
  --sicuro: #1f7a3d; --incerto: #b26b00; --rischio: #b42318; --stato: #e8f3ec; --iniziata: #fdf1dc;
  --pari: #b4bbb6; --fuori: #2f6db5;
}
@media (prefers-color-scheme: dark) {
  :root {
    --sfondo: #111412; --scheda: #1b1f1c; --testo: #e8ebe8; --tenue: #9aa39d; --linea: #2c322e;
    --verde: #86d19c; --campo1: #1d4d2c; --campo2: #1a4527; --pedina: #1b1f1cee; --pedina-testo: #e8ebe8;
    --sicuro: #6fcf8a; --incerto: #f0b44c; --rischio: #f2857a; --stato: #183323; --iniziata: #3a2e14;
    --pari: #5d6661; --fuori: #7fb0ec;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--sfondo); color: var(--testo);
  font: 15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left); }
header { padding: 20px 16px 8px; }
h1 { font-size: 22px; margin: 0; }
h2 { font-size: 16px; margin: 0 0 8px; }
h3 { font-size: 13px; margin: 14px 0 6px; color: var(--tenue); text-transform: uppercase; letter-spacing: .04em; }
.periodo, .aggiornato { margin: 2px 0 0; color: var(--tenue); font-size: 13px; }
main { padding: 0 12px 32px; max-width: 640px; margin: 0 auto; }
.scheda { background: var(--scheda); border-radius: 14px; padding: 14px; margin: 12px 0;
  box-shadow: 0 1px 2px rgba(0,0,0,.06); }
.scheda.pulita { padding: 8px; }
.testata { display: flex; justify-content: space-between; align-items: baseline; padding: 4px 6px 8px; font-size: 15px; }
.testata .modulo { font-size: 20px; }
.stato { background: var(--stato); border-radius: 12px; padding: 10px 14px; margin: 8px 0; font-size: 14px; }
.stato.iniziata { background: var(--iniziata); }
.nota { color: var(--tenue); font-size: 13px; margin: 6px 0 0; }
.riepilogo .punti { display: flex; flex-direction: column; align-items: flex-start; }
.modulo { font-weight: 700; color: var(--verde); font-size: 15px; }
.totale { font-size: 44px; font-weight: 750; line-height: 1.05; font-variant-numeric: tabular-nums; }
.sotto { color: var(--tenue); font-size: 13px; }
.dati { display: flex; gap: 18px; margin-top: 14px; flex-wrap: wrap; }
.dato { display: flex; gap: 8px; align-items: center; font-size: 12px; color: var(--tenue); }
.dato .grande { font-size: 22px; font-weight: 700; color: var(--testo); font-variant-numeric: tabular-nums; }
.distribuzione { display: flex; gap: 8px; align-items: flex-end; height: 92px; margin-top: 14px; }
.barra { flex: 1; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center;
  position: relative; padding-bottom: 18px; }
.barra .riempi { width: 100%; background: var(--verde); opacity: .85; border-radius: 6px 6px 2px 2px; min-height: 2px; }
.barra .val { font-size: 11px; color: var(--tenue); order: -1; }
.barra .etichetta { position: absolute; bottom: 0; font-size: 12px; font-weight: 600; }
.campo { background: repeating-linear-gradient(180deg, var(--campo1) 0 44px, var(--campo2) 44px 88px);
  border-radius: 10px; padding: 12px 4px; display: flex; flex-direction: column; gap: 12px; }
.linea { display: flex; justify-content: space-evenly; gap: 4px; }
.pedina { flex: 1 1 0; max-width: 92px; min-width: 0; background: var(--pedina); color: var(--pedina-testo);
  border-radius: 10px; padding: 6px 4px; display: flex; flex-direction: column; align-items: center; text-align: center; }
.pedina .fv { font-weight: 750; font-size: 16px; font-variant-numeric: tabular-nums; }
.pedina .nome { font-weight: 600; font-size: 12px; line-height: 1.15; overflow-wrap: anywhere; }
.pedina .avv { font-size: 10.5px; color: var(--tenue); line-height: 1.2; overflow-wrap: anywhere; }
.pedina .sw { font-size: 10.5px; color: var(--verde); font-weight: 600; margin-top: 2px; }
.tit { font-size: 11px; font-weight: 700; border-radius: 999px; padding: 0 6px; margin-top: 3px; color: #fff; }
.tit.sicuro { background: var(--sicuro); } .tit.incerto { background: var(--incerto); } .tit.rischio { background: var(--rischio); }
@media (prefers-color-scheme: dark) { .tit { color: #111; } }
.legenda .tit { font-size: 10px; }
ul.semplice { margin: 0; padding-left: 18px; } ul.semplice li { margin: 4px 0; }
ol.panca { list-style: none; margin: 0; padding: 0; }
ol.panca li, ul.alternative li { display: flex; align-items: center; gap: 8px; padding: 7px 0; border-top: 1px solid var(--linea); }
ol.panca li:first-child, ul.alternative li:first-child { border-top: 0; }
.ord { width: 20px; color: var(--tenue); font-variant-numeric: tabular-nums; }
.panca .nome { flex: 1; font-weight: 600; }
.piccolo { color: var(--tenue); font-size: 12px; }
.panca .tit { margin: 0; }
ul.alternative { list-style: none; margin: 0; padding: 0; }
ul.alternative li { justify-content: space-between; }
.diff { font-variant-numeric: tabular-nums; color: var(--tenue); white-space: nowrap; }
details { border-top: 1px solid var(--linea); }
summary { display: flex; align-items: center; gap: 8px; padding: 9px 0; cursor: pointer; list-style: none; }
summary::-webkit-details-marker { display: none; }
summary .nome { flex: 1; font-weight: 600; }
.fvs { font-weight: 700; font-variant-numeric: tabular-nums; min-width: 2.5em; text-align: right; }
.campo-segno { font-size: 10px; font-weight: 700; color: var(--verde); border: 1px solid var(--verde);
  border-radius: 999px; padding: 0 5px; margin-left: 4px; vertical-align: 2px; }
dl { display: grid; grid-template-columns: 1fr auto; gap: 4px 12px; margin: 0 0 10px; font-size: 13px; }
dt { color: var(--tenue); } dd { margin: 0; text-align: right; font-variant-numeric: tabular-nums; }
a { color: var(--verde); font-weight: 600; }
.avvisi { border-left: 4px solid var(--incerto); }
.partite summary { display: block; }
.incontro { display: flex; flex-direction: column; gap: 5px; }
.riga-incontro { display: flex; justify-content: space-between; gap: 10px; align-items: baseline; }
.squadre { font-weight: 600; }
.golatt { font-weight: 750; font-variant-numeric: tabular-nums; white-space: nowrap; }
.barra1x2 { display: flex; height: 6px; border-radius: 3px; overflow: hidden; background: var(--linea); }
.barra1x2 .u { background: var(--verde); } .barra1x2 .x { background: var(--pari); } .barra1x2 .d { background: var(--fuori); }
.esiti { font-size: 12px; color: var(--tenue); font-variant-numeric: tabular-nums; }
.miei { display: block; color: var(--testo); margin-top: 2px; }
.miei b { font-weight: 650; }
.dettaglio { padding: 2px 0 12px; }
.dettaglio dl { margin-top: 6px; }
table.confronto { width: 100%; border-collapse: collapse; font-size: 13px; margin: 8px 0; font-variant-numeric: tabular-nums; }
table.confronto caption { text-align: left; color: var(--tenue); font-size: 12px; font-weight: 600; padding-bottom: 4px; }
table.confronto th { font-weight: 600; text-align: right; padding: 3px 0 3px 8px; overflow-wrap: anywhere; }
table.confronto td { text-align: right; padding: 3px 0 3px 8px; border-top: 1px solid var(--linea); white-space: nowrap; }
table.confronto td:first-child { text-align: left; color: var(--tenue); padding-left: 0; white-space: normal; }
.posto { color: var(--tenue); font-size: 11px; }
ul.note { margin-top: 8px; font-size: 13px; }
"""
