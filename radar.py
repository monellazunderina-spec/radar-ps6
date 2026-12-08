#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Radar PS6 — controllo automatico delle notizie su PS6, sul caro chip e sui preordini.

Gira su GitHub Actions. Non usa nessuna intelligenza artificiale, nessuna chiave a
pagamento e nessun account: solo feed RSS pubblici e qualche pagina sorvegliata.

Cosa fa, ogni volta che parte:
  1. legge quello che ha già visto (visti.json) e i dati della pagina (docs/dati.json);
  2. interroga le fonti;
  3. scarta i doppioni (stesso indirizzo oppure stesso titolo da un altro sito);
  4. decide tema, attendibilita e importanza con delle regole scritte qui sotto;
  5. aggiorna docs/dati.json, che e' quello che la pagina mostra;
  6. manda una notifica sul telefono con ntfy.sh, solo se c'e' qualcosa che conta.

Si cambia tutto da qui: le fonti stanno in FONTI e SENTINELLE, le parole che decidono
l'importanza stanno nel blocco PAROLE.
"""

import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import feedparser
import requests

# ----------------------------------------------------------------------------
# Impostazioni generali
# ----------------------------------------------------------------------------

ROMA = ZoneInfo("Europe/Rome")
QUI = os.path.dirname(os.path.abspath(__file__))
FILE_DATI = os.path.join(QUI, "docs", "dati.json")
FILE_VISTI = os.path.join(QUI, "visti.json")

MAX_NOTIZIE = 400          # quante notizie tiene la pagina
MAX_VISTI = 8000           # quante chiavi ricorda, per non riproporre vecchie notizie
ATTESA = 20                # secondi di pazienza per ogni fonte
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
NTFY_TOPIC = (os.environ.get("NTFY_TOPIC") or "").strip()
REPO = (os.environ.get("GITHUB_REPOSITORY") or "").strip()

# ----------------------------------------------------------------------------
# Le parole che decidono. Cambiale senza paura: sono solo elenchi.
# ----------------------------------------------------------------------------

P_PS6 = ("ps6", "ps 6", "playstation 6", "playstation6")

# Sony, quando annuncera' la console, NON scrivera' «PS6»: scrivera' «the future of
# PlayStation», «the next PlayStation console», «la prossima generazione». Senza queste
# parole il radar si farebbe scappare l'annuncio piu' importante di tutti.
P_NUOVA = ("next playstation", "next-gen playstation", "next gen playstation",
           "next generation playstation", "next-generation playstation",
           "next playstation console", "next-generation console", "next gen console",
           "next generation console", "next-generation hardware", "next-gen hardware",
           "future of playstation", "futuro di playstation", "futuro della playstation",
           "prossima playstation", "nuova playstation", "prossima console sony",
           "prossima console", "nuova console sony", "nuova generazione di console",
           "prossima generazione di console", "console di prossima generazione")

# Solo i grandi appuntamenti: e' li' che si annuncia una console, non nei post sui giochi.
P_GRANDE_EVENTO = ("state of play", "playstation showcase", "showcase")

# preordini: "aperti" fa scattare l'allarme rosso, "pronti" fa scattare il giallo
P_PRE_APERTI = ("preordini aperti", "preordini sono aperti", "preordine aperto", "preordinabile",
                "disponibile per il preordine", "preordina ora", "preordina adesso",
                "preorders are live", "preorders live", "pre-orders are live", "preorder now",
                "pre-order now", "preorders open", "pre-orders open", "preorders have opened",
                "ora in preordine", "aperti i preordini", "go live")
P_PRE_PRONTI = ("preordini apriranno", "apertura dei preordini", "data dei preordini",
                "quando aprono i preordini", "quando si preordina", "preorder date",
                "preorders start", "preorders begin", "preorders will open", "pre-order date",
                "avvisami", "notify me", "iscriviti per essere avvisato", "registrazione per il preordine",
                "preorder registration", "invito per il preordine", "queue")
P_PRE = P_PRE_APERTI + P_PRE_PRONTI + ("preordin", "pre-ordin", "preorder", "pre-order", "prenotazion")

P_CHIP = ("dram", "nand", "gddr", "hbm", "memorie", "memoria", " ram", "ram ", "chip",
          "wafer", "foundry", "trendforce", "prezzi della memoria", "memory price",
          "memory prices", "caro chip", "costo delle memorie")

P_EVENTO = ("state of play", "playstation showcase", "showcase", "presentazione",
            "evento", "conferenza", "reveal", "annuncio")

P_UFFICIALE = ("sony annuncia", "annuncio ufficiale", "ufficialmente", "è ufficiale",
               "diventa ufficiale", "ora ufficiale", "sony conferma", "confermato da sony",
               "officially", "sony announces", "sony confirms", "official", "comunicato")

P_ANALISI = ("analisi", "analista", "analisti", "analyst", "forecast", "previsione",
             "previsioni", "stima", "stime", "trendforce", "counterpoint", "omdia",
             "idc", "report", "ricerca di mercato")

P_VOCE = ("rumor", "indiscrezion", "leak", "insider", "si dice", "secondo un",
          "sembra che", "reportedly", "allegedly", "voce di corridoio", "trapelat")

P_DATA_PREZZO = ("data di uscita", "data d'uscita", "release date", "prezzo", "price",
                 "costera", "quanto costa", "euro", "dollari", "lancio fissato")

P_RINVIO = ("rinvio", "rinviata", "rinviato", "slitta", "slittamento", "delay", "delayed",
            "postponed", "aumento di prezzo", "price increase", "piu' caro")

# Domini di cui ci si fida. Il primo gruppo e' Sony stessa: la' e' tutto ufficiale.
DOMINI_UFFICIALI = ("blog.playstation.com", "blog.it.playstation.com", "playstation.com",
                    "direct.playstation.com", "sonyinteractive.com", "sie.com", "sony.com",
                    "sony.net")

DOMINI_SERI = ("bloomberg.com", "reuters.com", "nikkei.com", "ft.com", "wsj.com",
               "videogameschronicle.com", "eurogamer.it", "eurogamer.net", "digitalfoundry.net",
               "multiplayer.it", "spaziogames.it", "everyeye.it", "smartworld.it",
               "tuttotech.net", "punto-informatico.it", "hdblog.it", "dday.it", "tomshw.it",
               "hwupgrade.it", "techradar.com", "theverge.com", "arstechnica.com",
               "gamesindustry.biz", "ign.com", "gamespot.com", "pushsquare.com",
               "trendforce.com", "notebookcheck.net", "engadget.com", "polygon.com",
               "kotaku.com", "gematsu.com", "ilsole24ore.com", "corriere.it", "repubblica.it",
               "ansa.it", "wired.it", "dealabs.com", "insider-gaming.com",
               # aggiunti dopo il primo controllo vero, visti tra i risultati
               "extremetech.com", "wccftech.com", "screenrant.com", "techzilla.it",
               "gamingpark.it", "videogamer.com", "tweaktown.com", "guru3d.com",
               "pcgamer.com", "vg247.com", "gamesradar.com", "digitaltrends.com",
               "tomshardware.com", "overclock3d.net", "gamereactor.it", "igizmo.it",
               "ilfattoquotidiano.it", "lastampa.it", "sole24ore.com", "androidworld.it",
               "gamesource.it", "gamesvillage.it", "ps5brasil.com", "videogiochi.com")

# Siti che tirano solo clic: le loro notizie restano fuori.
DOMINI_NO = ("msn.com", "news.google.com/topics", "youtube.com", "facebook.com", "x.com",
             "twitter.com", "reddit.com", "quora.com", "pinterest.")

# ----------------------------------------------------------------------------
# Le fonti
# ----------------------------------------------------------------------------

def gnews(query, lingua="it"):
    """Indirizzo di una ricerca su Google News in formato RSS. Senza chiavi, senza limiti."""
    from urllib.parse import quote
    q = quote(query, safe=":+")
    if lingua == "it":
        return f"https://news.google.com/rss/search?q={q}&hl=it&gl=IT&ceid=IT:it"
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


FONTI = [
    # --- la spina dorsale: Google News, che raccoglie tutti i siti in una volta ---
    {"nome": "Google News (PS6, italiano)", "tema": "ps6",
     "url": gnews('"PlayStation 6" OR "PS6" when:3d', "it")},
    {"nome": "Google News (PS6, inglese)", "tema": "ps6",
     "url": gnews('"PlayStation 6" OR "PS6" when:3d', "en")},
    {"nome": "Google News (preordini, italiano)", "tema": "preordini",
     "url": gnews('("PS6" OR "PlayStation 6") (preordini OR preordine OR prenotazione OR avvisami) when:5d', "it")},
    {"nome": "Google News (preordini, inglese)", "tema": "preordini",
     "url": gnews('("PS6" OR "PlayStation 6") (preorder OR "pre-order" OR preorders) when:5d', "en")},
    {"nome": "Google News (caro chip, italiano)", "tema": "chip",
     "url": gnews('(DRAM OR RAM OR memorie OR NAND) (prezzi OR aumento OR carenza) (console OR PlayStation OR Sony) when:5d', "it")},
    {"nome": "Google News (caro chip, inglese)", "tema": "chip",
     "url": gnews('(DRAM OR NAND OR memory) (price OR prices OR shortage) (console OR PlayStation OR Sony) when:5d', "en")},
    {"nome": "Google News (eventi Sony)", "tema": "ps6",
     "url": gnews('Sony PlayStation ("State of Play" OR showcase OR presentazione) when:3d', "it")},

    # --- fonti dirette. Se una smette di rispondere, la pagina lo dice. ---
    {"nome": "PlayStation Blog Italia", "tema": "ps6", "ufficiale": True,
     "url": "https://blog.it.playstation.com/feed/", "solo_se_pertinente": True},
    {"nome": "PlayStation Blog", "tema": "ps6", "ufficiale": True,
     "url": "https://blog.playstation.com/feed/", "solo_se_pertinente": True},
    {"nome": "Video Games Chronicle", "tema": "ps6",
     "url": "https://www.videogameschronicle.com/feed/", "solo_se_pertinente": True},
    {"nome": "Multiplayer.it", "tema": "ps6",
     "url": "https://multiplayer.it/feed/rss/news/", "solo_se_pertinente": True},
    # Eurogamer.it e TrendForce avevano feed diretti che non rispondevano
    # (nessuna voce e 404 al primo controllo vero): li prendo da Google News.
    {"nome": "TrendForce (via Google News)", "tema": "chip",
     "url": gnews('site:trendforce.com (DRAM OR NAND OR memory) when:7d', "en")},
    {"nome": "Eurogamer e Multiplayer (via Google News)", "tema": "ps6",
     "url": gnews('(site:eurogamer.it OR site:multiplayer.it OR site:spaziogames.it) '
                  '("PS6" OR "PlayStation 6") when:7d', "it")},
]

# Pagine sorvegliate: si guarda se compare la PS6 dove si compra.
# "controllo" e' una parola che DEVE esserci perche' il controllo valga: se manca,
# vuol dire che l'indirizzo e' cambiato o che il negozio ci ha bloccati, e la pagina
# lo segnala come «da controllare» invece di dire falsamente «nessun segnale».
#
# ATTENZIONE, lezione imparata sul campo: NON si cerca dentro l'HTML grezzo.
# Cercavo la stringa "ps6" in tutta la pagina di Amazon: in un megabyte di codice
# minificato quelle tre lettere compaiono per caso (dentro token, nomi di classi,
# dati codificati), e il 8 dicembre 2026 hanno fatto scattare un falso «PREORDINA
# ADESSO». Ora si guarda solo il testo visibile e si pretendono parole intere.
#
P_SENTINELLA = (r"\bplaystation\s*6\b", r"\bps\s*6\b", r"\bplaystation\s*six\b")

SENTINELLE = [
    {"nome": "PlayStation Direct", "url": "https://direct.playstation.com/it-it/",
     "controllo": "playstation"},
    {"nome": "Amazon.it", "url": "https://www.amazon.it/s?k=playstation+6",
     "controllo": "playstation"},
    # MediaWorld (403), GameStop (irraggiungibile) e Unieuro (pagina diversa) bloccano
    # i programmi automatici: al primo controllo erano tutti e tre rossi. Tolti, perche'
    # tre righe sempre rosse insegnano solo a non guardare piu' il pannello. Per quei
    # negozi vale l'email «Avvisami», che arriva da loro e non dipende da qui.
]

FASI = ["Voci", "Annunciata", "Data e prezzo", "Preordini", "Al lancio"]

# ----------------------------------------------------------------------------
# Attrezzi
# ----------------------------------------------------------------------------

def adesso():
    return datetime.now(ROMA)


def iso(d=None):
    return (d or adesso()).replace(microsecond=0).isoformat()


def piatto(s):
    """Minuscolo, senza accenti e senza apostrofi, spazi normali.

    Toglie anche gli apostrofi, e li toglie da tutte e due le parti del confronto:
    cosi' «e' ufficiale», «è ufficiale» e «e ufficiale» diventano la stessa cosa, e
    uno schema scritto con l'apostrofo non smette di funzionare per un accento.
    """
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("’", "").replace("‘", "").replace("'", "").replace("`", "")
    s = s.replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).lower().strip()


def pulisci(s, taglia=0):
    s = re.sub(r"<[^>]+>", " ", str(s or ""))
    s = (s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"')
          .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">")
          .replace("&#8217;", "'").replace("&hellip;", "…"))
    s = re.sub(r"\s+", " ", s).strip()
    if taglia and len(s) > taglia:
        s = s[:taglia].rsplit(" ", 1)[0] + "…"
    return s


def dominio(url):
    m = re.match(r"https?://([^/]+)", str(url or ""))
    return (m.group(1).lower().removeprefix("www.") if m else "")


def indirizzo_pagina():
    """L'indirizzo del sito pubblicato, ricavato dal nome del repository.

    Serve perche' toccando la notifica si deve aprire il RADAR, non il magazzino
    del codice su GitHub: li' ci sono le istruzioni tecniche, non le notizie.
    """
    if not REPO or "/" not in REPO:
        return ""
    utente, nome = REPO.split("/", 1)
    if nome.lower() == f"{utente.lower()}.github.io":
        return f"https://{nome.lower()}/"
    return f"https://{utente.lower()}.github.io/{nome}/"


def radice(dominio_intero):
    """«videogameschronicle.com» -> «videogameschronicle»."""
    return dominio_intero.split(".")[0]


def in_elenco(dom, nome, elenco):
    """Vero se il dominio o il NOME dell'editore corrispondono a un sito dell'elenco.

    Il nome serve perche' Google News a volte da' solo quello: «Everyeye» deve
    valere quanto «everyeye.it», altrimenti una fonte seria passa per sconosciuta.
    """
    if dom and any(d in dom for d in elenco):
        return True
    n = re.sub(r"[^a-z0-9]", "", piatto(nome))
    if len(n) < 4:
        return False
    for d in elenco:
        r = radice(d)
        if len(r) >= 4 and (n == r or (len(n) > 5 and n in r) or (len(r) > 5 and r in n)):
            return True
    return False


def chiave_url(url):
    """Stessa regola che usava il Radar su Claude, cosi' le notizie travasate combaciano."""
    u = re.sub(r"^https?://", "", str(url or "")).removeprefix("www.")
    return re.sub(r"[^A-Za-z0-9\-._]", "_", u)[:120]


FERMA = {"il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "di", "a", "da", "in",
         "con", "su", "per", "tra", "fra", "e", "ed", "o", "ma", "che", "non", "del",
         "della", "dei", "delle", "al", "alla", "ai", "dal", "nel", "nella", "si", "sono",
         "e'", "the", "of", "to", "and", "for", "in", "on", "is", "are", "be", "will",
         "with", "as", "at", "by", "it", "its", "this", "that", "from", "has", "have"}


def parole_chiave(titolo):
    t = re.sub(r"[^a-z0-9 ]", " ", piatto(titolo))
    return {w for w in t.split() if len(w) > 2 and w not in FERMA}


def somiglianza(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def contiene(testo, parole):
    """Vero se nel testo c'e' almeno una delle parole. Appiattisce anche gli schemi,
    cosi' accenti e apostrofi non possono piu' far fallire un confronto."""
    t = piatto(testo)
    return any(p in t for p in (piatto(x) for x in parole) if p)


def data_di(voce):
    for campo in ("published_parsed", "updated_parsed"):
        t = voce.get(campo)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc).astimezone(ROMA).strftime("%Y-%m-%d")
            except Exception:
                pass
    return adesso().strftime("%Y-%m-%d")


# ----------------------------------------------------------------------------
# Lettura delle fonti
# ----------------------------------------------------------------------------

def leggi_feed(url):
    try:
        r = requests.get(url, timeout=ATTESA, headers={
            "User-Agent": UA,
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        })
        if r.status_code != 200:
            return None, f"risposta {r.status_code}"
        d = feedparser.parse(r.content)
        if not d.entries:
            return [], "nessuna voce"
        return d.entries, ""
    except requests.Timeout:
        return None, "troppo lenta"
    except Exception as e:
        return None, type(e).__name__


def notizia_da_voce(voce, fonte):
    """Trasforma una voce di feed nella forma che usa la pagina."""
    titolo = pulisci(voce.get("title"), 180)
    url = (voce.get("link") or "").strip()
    if not titolo or not url.startswith("http"):
        return None

    # Google News scrive «Titolo - Editore» e mette l'editore anche a parte.
    editore, dom_editore = "", ""
    src = voce.get("source")
    if isinstance(src, dict):
        editore = pulisci(src.get("title"))
        # ATTENZIONE: con Google News il link e' un rimando di news.google.com.
        # Il sito vero sta qui dentro. Senza questa riga ogni notizia risulterebbe
        # pubblicata da «news.google.com», nessuna fonte sarebbe riconosciuta come
        # seria e nessuna notifica partirebbe mai.
        dom_editore = dominio(src.get("href") or src.get("url") or "")
        if dom_editore in ("news.google.com", "google.com"):
            dom_editore = ""
    if editore and titolo.endswith(" - " + editore):
        titolo = titolo[: -len(" - " + editore)].strip()
    elif " - " in titolo and not editore:
        testa, coda = titolo.rsplit(" - ", 1)
        if len(coda) < 40 and len(testa) > 25:
            titolo, editore = testa.strip(), coda.strip()

    riassunto = pulisci(voce.get("summary") or voce.get("description"), 260)
    if piatto(riassunto) == piatto(titolo):
        riassunto = ""

    return {
        "titolo": titolo,
        "url": url,
        "fonte": editore or fonte.get("nome", dominio(url)) or dominio(url),
        "dominio": dom_editore or dominio(url),
        "riassunto": riassunto,
        "data": data_di(voce),
        "trovata": iso(),
        "tema": fonte.get("tema", "ps6"),
        "ufficiale_per_dominio": bool(fonte.get("ufficiale")),
    }


def pertinente(n):
    """Tiene fuori il rumore, senza farsi scappare il pesce grosso."""
    testo = n["titolo"] + " " + n["riassunto"]
    dom = n.get("dominio") or dominio(n["url"])
    ufficiale = n.get("ufficiale_per_dominio") or in_elenco(dom, n["fonte"], DOMINI_UFFICIALI)

    # dice «PS6» o «PlayStation 6»: passa sempre
    if contiene(testo, P_PS6):
        return True
    # parla della prossima console senza nominarla: passa se e' Sony a parlare,
    # o se la notizia nomina Sony o PlayStation
    if contiene(testo, P_NUOVA) and (ufficiale or contiene(testo, ("playstation", "sony"))):
        return True
    # sul blog di Sony passano anche i preordini e i grandi eventi: e' li' che si annuncia
    if ufficiale and contiene(testo, P_PRE + P_GRANDE_EVENTO):
        return True
    # caro chip: solo se tocca le console
    if n["tema"] == "chip" and contiene(testo, P_CHIP) and contiene(
            testo, ("console", "playstation", "sony", "xbox", "ps5", "ps6")):
        return True
    return False


def classifica(n):
    """Decide attendibilita' e importanza. Nessuna IA: solo le regole qui sopra."""
    testo = n["titolo"] + " " + n["riassunto"]
    dom = n.get("dominio") or dominio(n["url"])
    ufficiale_sony = n.get("ufficiale_per_dominio") or in_elenco(dom, n["fonte"], DOMINI_UFFICIALI)
    serio = ufficiale_sony or in_elenco(dom, n["fonte"], DOMINI_SERI)

    # tema
    if contiene(testo, P_PRE):
        n["tema"] = "preordini"
    elif contiene(testo, P_CHIP) and not contiene(testo, P_PS6):
        n["tema"] = "chip"
    elif n["tema"] not in ("ps6", "chip", "preordini"):
        n["tema"] = "ps6"

    # attendibilita'
    if ufficiale_sony or (serio and contiene(testo, P_UFFICIALE) and not contiene(testo, P_VOCE)):
        n["tag"] = "ufficiale"
    elif contiene(testo, P_ANALISI) and not contiene(testo, P_VOCE):
        n["tag"] = "analisi"
    else:
        n["tag"] = "indiscrezione"

    # importanza
    if ufficiale_sony and contiene(testo, P_PS6 + P_NUOVA + P_GRANDE_EVENTO):
        n["importanza"] = "alta"
    elif contiene(testo, P_PRE_APERTI) or contiene(testo, P_PRE_PRONTI):
        n["importanza"] = "alta"
    elif n["tag"] == "ufficiale" and contiene(testo, P_DATA_PREZZO + P_EVENTO):
        n["importanza"] = "alta"
    elif serio and contiene(testo, P_RINVIO):
        n["importanza"] = "alta"
    elif serio and (contiene(testo, P_DATA_PREZZO) or n["tema"] == "chip"):
        n["importanza"] = "media"
    elif serio:
        n["importanza"] = "media"
    else:
        n["importanza"] = "bassa"

    n.pop("ufficiale_per_dominio", None)
    n.pop("dominio", None)
    return n


# ----------------------------------------------------------------------------
# Pagine sorvegliate
# ----------------------------------------------------------------------------

def testo_visibile(html):
    """Butta via script, fogli di stile e tutti i tag: resta quello che si legge.

    E' il cuore della correzione del falso allarme: dentro <script> e negli
    attributi c'e' di tutto, e cercarci parole porta solo a sbagliare.
    """
    h = re.sub(r"(?is)<(script|style|noscript|template)[^>]*>.*?</\1>", " ", html)
    h = re.sub(r"(?is)<!--.*?-->", " ", h)
    h = re.sub(r"(?s)<[^>]+>", " ", h)
    return piatto(pulisci(h))


def guarda_sentinelle():
    esiti = []
    for s in SENTINELLE:
        e = {"nome": s["nome"], "url": s["url"], "stato": "", "trovato": False}
        try:
            r = requests.get(s["url"], timeout=ATTESA, headers={
                "User-Agent": UA,
                "Accept-Language": "it-IT,it;q=0.9",
                "Accept": "text/html,application/xhtml+xml",
            })
            if r.status_code != 200:
                e["stato"] = f"da controllare (risposta {r.status_code})"
            else:
                testo = testo_visibile(r.text)
                if s["controllo"] and s["controllo"] not in testo:
                    e["stato"] = "da controllare (pagina diversa dal previsto)"
                elif any(re.search(p, testo) for p in P_SENTINELLA):
                    e["stato"] = "PS6 compare nella pagina"
                    e["trovato"] = True
                else:
                    e["stato"] = "nessun segnale"
        except requests.Timeout:
            e["stato"] = "da controllare (troppo lenta)"
        except Exception:
            e["stato"] = "da controllare (non raggiungibile)"
        esiti.append(e)
    return esiti


# ----------------------------------------------------------------------------
# Semaforo e fase
# ----------------------------------------------------------------------------

def aggiorna_semaforo(stato, nuove, sentinelle):
    """Il semaforo sale da solo, ma non scende mai da solo: scendere e' una decisione
    tua, non di uno script. Si corregge a mano in docs/dati.json se serve."""
    ordine = ["non-ancora", "preparati", "adesso", "chiusi"]
    prima = stato.get("preordine", "non-ancora")
    if prima not in ordine:
        prima = "non-ancora"
    dopo = prima
    motivo = ""

    serie = [n for n in nuove if n["tag"] in ("ufficiale", "analisi") or n["importanza"] != "bassa"]

    # Due conferme di fila prima di gridare «adesso». Una pagina puo' ingannare una
    # volta sola per sbaglio, e gridare al lupo e' il modo piu' sicuro per far
    # ignorare l'avviso vero. Al primo avvistamento si passa al giallo e si avvisa
    # comunque subito, quindi non si perde tempo: cambia solo il tono.
    conferme = dict(stato.get("confermeNegozi") or {})
    for s in sentinelle:
        conferme[s["nome"]] = (conferme.get(s["nome"], 0) + 1) if s["trovato"] else 0
    stato["confermeNegozi"] = conferme
    colpiti = [s["nome"] for s in sentinelle if s["trovato"]]
    sicuri = [n for n in colpiti if conferme.get(n, 0) >= 2]
    avvistamento = bool(colpiti) and not sicuri and any(conferme[n] == 1 for n in colpiti)

    if sicuri:
        dopo = "adesso"
        motivo = f"PS6 e' comparsa su {', '.join(sicuri)}, confermato due volte di fila"
    elif colpiti:
        if prima == "non-ancora":
            dopo = "preparati"
        motivo = f"PS6 sembra comparsa su {', '.join(colpiti)}: vai a controllare di persona"
    else:
        for n in serie:
            if contiene(n["titolo"] + " " + n["riassunto"], P_PRE_APERTI):
                dopo, motivo = "adesso", n["titolo"]
                break
        else:
            for n in serie:
                t = n["titolo"] + " " + n["riassunto"]
                if contiene(t, P_PRE_PRONTI) or (n["tag"] == "ufficiale" and contiene(t, P_EVENTO)):
                    if prima == "non-ancora":
                        dopo, motivo = "preparati", n["titolo"]
                    break

    if ordine.index(dopo) < ordine.index(prima):
        dopo, motivo = prima, ""

    # la fase del percorso sale di conseguenza, mai all'indietro
    fase = int(stato.get("fase") or 1)
    if dopo == "adesso":
        fase = max(fase, 4)
    elif dopo == "preparati":
        fase = max(fase, 2)
    for n in nuove:
        t = n["titolo"] + " " + n["riassunto"]
        if n["tag"] == "ufficiale" and contiene(t, P_PS6 + P_NUOVA):
            fase = max(fase, 2)
            if contiene(t, P_DATA_PREZZO):
                fase = max(fase, 3)
    stato["fase"] = min(5, max(1, fase))
    return dopo, prima, motivo, avvistamento


def cosa_fare(semaforo, stato):
    if semaforo == "adesso":
        return ("I preordini sembrano aperti. Apri subito i negozi qui sotto, "
                "controlla di persona e preordina. Non fidarti di siti sconosciuti.")
    if semaforo == "preparati":
        return ("Ci siamo quasi: c'e' una data o una pagina «Avvisami». Controlla adesso "
                "account, indirizzo, carta e budget, cosi' il giorno dei preordini non perdi minuti.")
    if semaforo == "chiusi":
        return "I preordini sono esauriti. Resto in ascolto sui rifornimenti."
    return ("Non c'e' ancora niente da preordinare. Intanto prepara account, pagamento e "
            "budget con il piano qui sotto: ti avviso io quando cambia qualcosa.")


# ----------------------------------------------------------------------------
# Notifica
# ----------------------------------------------------------------------------

def manda_notifica(titolo, corpo, priorita="default", click="", tag="satellite"):
    """Restituisce una frase che dice com'e' andata: finisce nella pagina, sotto
    «Stato delle fonti». Senza, per sapere se una notifica e' partita bisognava
    aprire i registri di GitHub."""
    if not NTFY_TOPIC:
        print("[ntfy] NTFY_TOPIC non impostato: notifica non inviata.")
        return "il segreto NTFY_TOPIC non è impostato su GitHub"
    testa = {
        "Title": titolo.encode("utf-8"),
        "Priority": priorita,
        "Tags": tag,
        "Markdown": "no",
    }
    if click.startswith("https://"):
        testa["Click"] = click
    try:
        r = requests.post(f"{NTFY_SERVER}/{NTFY_TOPIC}",
                          data=corpo.encode("utf-8")[:3900],
                          headers=testa, timeout=ATTESA)
        ok = 200 <= r.status_code < 300
        esito = "inviata" if ok else f"rifiutata da ntfy (risposta {r.status_code})"
        print(f"[ntfy] {esito}")
        return esito
    except Exception as e:
        print(f"[ntfy] errore: {type(e).__name__}")
        return f"non partita ({type(e).__name__})"


def componi(nuove, semaforo, prima, motivo, pagina, avvistamento=False):
    """Il testo della notifica: poche righe, la cosa piu' importante per prima."""
    alte = [n for n in nuove if n["importanza"] == "alta"]
    medie = [n for n in nuove if n["importanza"] == "media"]
    forti = alte or medie

    if semaforo == "adesso" and semaforo != prima:
        prima_riga = "PS6 – PREORDINA ADESSO"
        corpo = (motivo or "I preordini sembrano aperti.") + "\nApri la pagina e controlla i negozi."
        return prima_riga, corpo, "urgent", (forti[0]["url"] if forti else pagina), "rotating_light"

    # Primo avvistamento in un negozio: va detto subito, ma dicendo anche che
    # potrebbe essere un abbaglio. Viene prima del messaggio generico di cambio
    # semaforo, altrimenti l'avvertenza si perderebbe.
    if avvistamento:
        return ("PS6: controlla i negozi", (motivo or "") +
                "\nE' il primo avvistamento e puo' essere un falso allarme: "
                "se e' vero te lo confermo al prossimo controllo.",
                "high", pagina, "warning")

    if semaforo != prima:
        nomi = {"preparati": "Preparati al preordine", "chiusi": "Preordini esauriti"}
        return ("PS6: " + nomi.get(semaforo, semaforo),
                (motivo or "") + "\n" + cosa_fare(semaforo, {}), "high",
                (forti[0]["url"] if forti else pagina), "warning")

    if alte:
        n = alte[0]
        resto = f"\n(e altre {len(nuove) - 1} novita')" if len(nuove) > 1 else ""
        return ("PS6: " + pulisci(n["titolo"], 90),
                (n["riassunto"] or n["fonte"]) + resto, "high", n["url"], "satellite")

    if medie:
        n = medie[0]
        resto = f"\n(e altre {len(nuove) - 1} novita')" if len(nuove) > 1 else ""
        return ("PS6: " + pulisci(n["titolo"], 90),
                (n["riassunto"] or n["fonte"]) + resto, "default", n["url"], "satellite")

    return "", "", "", "", ""


# ----------------------------------------------------------------------------
# Lettura e scrittura dei file
# ----------------------------------------------------------------------------

def carica(percorso, difetto):
    try:
        with open(percorso, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return difetto


def salva(percorso, roba):
    os.makedirs(os.path.dirname(percorso), exist_ok=True)
    tmp = percorso + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(roba, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    os.replace(tmp, percorso)


# ----------------------------------------------------------------------------
# Il controllo
# ----------------------------------------------------------------------------

def main():
    dati = carica(FILE_DATI, {})
    stato = dati.get("stato") or {}
    vecchie = dati.get("notizie") or []
    visti = set(carica(FILE_VISTI, {}).get("chiavi") or [])

    # le chiavi di quello che e' gia' in pagina contano come viste
    for n in vecchie:
        visti.add(chiave_url(n.get("url")))

    # titoli recenti, per riconoscere la stessa notizia ripresa da un altro sito
    limite = (adesso() - timedelta(days=10)).strftime("%Y-%m-%d")
    titoli_recenti = [parole_chiave(n.get("titolo")) for n in vecchie
                      if str(n.get("data", "")) >= limite]

    nuove, fonti_stato = [], []

    for fonte in FONTI:
        voci, errore = leggi_feed(fonte["url"])
        if voci is None:
            fonti_stato.append({"nome": fonte["nome"], "stato": "non raggiungibile: " + errore})
            print(f"[fonte] {fonte['nome']}: FERMA ({errore})")
            continue
        aggiunte, scartate = 0, 0
        for voce in voci[:60]:
            n = notizia_da_voce(voce, fonte)
            if not n:
                continue
            if any(d in (n["url"] + " " + n["fonte"]).lower() for d in DOMINI_NO):
                continue
            if fonte.get("solo_se_pertinente", True) and not pertinente(n):
                continue
            k = chiave_url(n["url"])
            if k in visti:
                continue
            tok = parole_chiave(n["titolo"])
            if any(somiglianza(tok, t) >= 0.55 for t in titoli_recenti):
                visti.add(k)
                continue
            classifica(n)
            # Dopo il primo controllo vero: «bassa» ormai vuol dire «sito che non
            # conosciamo», e sono quasi sempre aggregatori che riscrivono notizie
            # altrui. Riempivano la pagina di nulla, quindi restano fuori. Fanno
            # eccezione i preordini: li' conta la velocita', non chi lo scrive.
            if n["importanza"] == "bassa" and not contiene(n["titolo"] + " " + n["riassunto"], P_PRE):
                visti.add(k)
                scartate += 1
                continue
            n.pop("solo_se_pertinente", None)
            visti.add(k)
            titoli_recenti.append(tok)
            nuove.append(n)
            aggiunte += 1
        riga = (f"{len(voci)} voci, {aggiunte} nuove"
                + (f", {scartate} da siti sconosciuti" if scartate else "")) if voci else "nessuna voce"
        fonti_stato.append({"nome": fonte["nome"], "stato": riga})
        print(f"[fonte] {fonte['nome']}: {riga}")

    sentinelle = guarda_sentinelle()
    for s in sentinelle:
        print(f"[negozio] {s['nome']}: {s['stato']}")

    semaforo, prima, motivo, avvistamento = aggiorna_semaforo(stato, nuove, sentinelle)

    # --- aggiorna lo stato della pagina ---
    stato["preordine"] = semaforo
    stato["cosaFare"] = cosa_fare(semaforo, stato)
    stato["ultimoControllo"] = iso()
    stato["ogniMinuti"] = int(os.environ.get("OGNI_MINUTI", "30"))
    stato["fonti"] = fonti_stato
    stato["sentinelle"] = sentinelle
    if nuove:
        forte = sorted(nuove, key=lambda n: {"alta": 0, "media": 1, "bassa": 2}[n["importanza"]])[0]
        stato["novita"] = pulisci(forte["titolo"], 160)
    elif not stato.get("novita"):
        stato["novita"] = "Nessuna novita' importante."

    # i negozi tengono lo stato visto dalle sentinelle
    negozi = stato.get("negozi") or []
    per_nome = {s["nome"]: s for s in sentinelle}
    for neg in negozi:
        s = per_nome.get(neg.get("nome"))
        if s:
            neg["stato"] = ("PS6 disponibile: controlla" if s["trovato"]
                            else ("Nessun preordine" if s["stato"] == "nessun segnale" else s["stato"]))
    stato["negozi"] = negozi

    tutte = (nuove + vecchie)
    tutte.sort(key=lambda n: (str(n.get("data", "")), str(n.get("trovata", ""))), reverse=True)
    dati["stato"] = stato
    dati["notizie"] = tutte[:MAX_NOTIZIE]
    dati["generato"] = iso()
    if REPO:
        dati["repo"] = f"https://github.com/{REPO}"
        dati["pagina"] = indirizzo_pagina()

    # --- notifica (prima di salvare, cosi' l'esito finisce nella pagina) ---
    # Toccando la notifica si apre il Radar, mai il codice su GitHub.
    pagina = dati.get("pagina") or indirizzo_pagina()
    titolo, corpo, prio, click, tag = componi(nuove, semaforo, prima, motivo, pagina, avvistamento)
    if titolo:
        esito = manda_notifica(titolo, corpo, prio, click or pagina, tag)
        stato["ultimaNotifica"] = f"{esito} — «{pulisci(titolo, 70)}»"
    else:
        print("[esito] Nessuna novita' importante: niente notifica.")
        stato["ultimaNotifica"] = "nessuna: niente di importante da dire"

    # Notifica di prova: serve solo a controllare che il telefono suoni ancora.
    # Si accende dal pulsante «Run workflow», spuntando la casella.
    if (os.environ.get("PROVA") or "").strip().lower() in ("1", "true", "si", "yes", "on"):
        esito = manda_notifica(
            "PS6: prova riuscita",
            "Se leggi questo, le notifiche funzionano.\n"
            f"Controllo delle {stato['ultimoControllo'][11:16]}: "
            f"{len(nuove)} notizie nuove, {len(dati['notizie'])} in pagina.",
            "default", pagina, "white_check_mark")
        stato["ultimaNotifica"] = f"{esito} — notifica di prova"

    salva(FILE_DATI, dati)
    salva(FILE_VISTI, {"chiavi": sorted(visti)[-MAX_VISTI:]})

    print(f"[esito] {len(nuove)} notizie nuove, semaforo «{semaforo}», "
          f"{len(dati['notizie'])} in pagina.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # Un controllo che va male non deve far fallire il programma orario:
        # meglio saltare un giro che spegnere il radar.
        print(f"[errore] {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(0)
