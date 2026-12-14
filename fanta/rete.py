"""Download delle pagine con una piccola cache su disco, per non interrogare i siti a ogni avvio."""

from __future__ import annotations

import gzip
import hashlib
import time
from pathlib import Path

import requests

CARTELLA_CACHE = Path(__file__).resolve().parent.parent / ".cache"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


class ErroreRete(RuntimeError):
    def __init__(self, messaggio: str, stato: int | None = None):
        super().__init__(messaggio)
        self.stato = stato


# Intestazioni dell'ultima risposta scaricata davvero (non dalla cache), per indirizzo.
ULTIME_INTESTAZIONI: dict[str, dict[str, str]] = {}


def scarica(
    url: str,
    durata_cache_s: float = 3600,
    usa_cache: bool = True,
    intestazioni: dict[str, str] | None = None,
    solo_cache: bool = False,
    salva: bool = True,
) -> bytes:
    """Restituisce il contenuto di `url`, dalla cache se è più recente di `durata_cache_s` secondi.
    Con `solo_cache` non scarica mai: usa la copia in cache, di qualunque età, o dà errore.
    Con `salva` falso non tiene una copia (per pagine grandi di cui serve solo una parte)."""
    CARTELLA_CACHE.mkdir(exist_ok=True)
    file_cache = CARTELLA_CACHE / hashlib.sha1(url.encode()).hexdigest()
    if solo_cache:
        if file_cache.exists():
            return file_cache.read_bytes()
        raise ErroreRete(f"{url} non è in cache")
    if usa_cache and file_cache.exists() and time.time() - file_cache.stat().st_mtime < durata_cache_s:
        return file_cache.read_bytes()

    try:
        risposta = requests.get(url, headers={"User-Agent": USER_AGENT, **(intestazioni or {})}, timeout=30)
    except requests.RequestException as e:
        raise ErroreRete(f"Impossibile scaricare {url}: {e}") from e
    if risposta.status_code != 200:
        raise ErroreRete(f"Impossibile scaricare {url}: risposta HTTP {risposta.status_code}", risposta.status_code)
    ULTIME_INTESTAZIONI[url] = dict(risposta.headers)

    contenuto = risposta.content
    # Alcuni file di FotMob sono compressi senza dichiararlo nell'intestazione.
    if contenuto[:2] == b"\x1f\x8b":
        contenuto = gzip.decompress(contenuto)
    if salva:
        file_cache.write_bytes(contenuto)
    return contenuto
