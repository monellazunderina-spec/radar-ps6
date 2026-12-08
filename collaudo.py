#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Collaudo del Radar PS6, senza rete: si danno notizie finte e si guarda cosa decide."""
import json, os, shutil, sys, time

sys.path.insert(0, "/home/claude/radar-ps6")
import radar

# Il collaudo lavora su copie usa-e-getta. Prima scriveva sul docs/dati.json vero
# e lo lasciava nello stato dell'ultimo giro di prova: una volta ha cancellato una
# pulizia appena fatta, e un'altra ha messo il semaforo su «adesso» nei dati veri.
radar.FILE_DATI = "/tmp/claude-0/collaudo_dati.json"
radar.FILE_VISTI = "/tmp/claude-0/collaudo_visti.json"

# Seme FISSO del collaudo. Deve restare separato dai dati veri: quando lo copiavo
# dalla pagina viva, un giro di prova che accendeva il semaforo finiva nel seme e
# da li' in poi i collaudi partivano gia' a «adesso», fallendo senza motivo.
SEME = "/home/claude/seme_collaudo.json"
ESITI = []


def voce(titolo, url, giorni=0, riassunto="", editore=""):
    t = time.gmtime(time.time() - giorni * 86400)
    v = {"title": titolo, "link": url, "summary": riassunto, "published_parsed": t}
    if editore:
        v["source"] = {"title": editore}
    return v


def giro(nome, per_fonte, sentinelle_trovano=(), azzera=False):
    """Fa partire un controllo con delle notizie finte e restituisce cosa e' cambiato."""
    if azzera:
        shutil.copy(SEME, radar.FILE_DATI)
        if os.path.exists(radar.FILE_VISTI):
            os.remove(radar.FILE_VISTI)

    radar.leggi_feed = lambda url: (per_fonte.get(url, []), "")
    radar.guarda_sentinelle = lambda: [
        {"nome": s["nome"], "url": s["url"], "trovato": s["nome"] in sentinelle_trovano,
         "stato": "PS6 compare nella pagina" if s["nome"] in sentinelle_trovano else "nessun segnale"}
        for s in radar.SENTINELLE]

    avvisi = []
    radar.manda_notifica = lambda t, c, p="default", k="", g="": avvisi.append((p, t, c)) or True

    prima = json.load(open(radar.FILE_DATI, encoding="utf-8"))
    radar.main()
    dopo = json.load(open(radar.FILE_DATI, encoding="utf-8"))

    nuove = [n for n in dopo["notizie"]
             if n["url"] not in {x["url"] for x in prima["notizie"]}]
    print(f"\n{'='*78}\n{nome}\n{'='*78}")
    print(f"semaforo: {prima['stato']['preordine']} -> {dopo['stato']['preordine']}"
          f"   |   fase: {prima['stato']['fase']} -> {dopo['stato']['fase']}")
    print(f"notizie nuove accettate: {len(nuove)}")
    for n in nuove:
        print(f"   · [{n['tema']:9}] [{n['tag']:14}] [{n['importanza']:6}] {n['titolo'][:62]}")
    if avvisi:
        for p, t, c in avvisi:
            print(f"NOTIFICA ({p}): {t}\n          {c.replace(chr(10), chr(10) + '          ')}")
    else:
        print("NOTIFICA: nessuna")
    return dopo, nuove, avvisi


def controlla(descrizione, condizione):
    ESITI.append((descrizione, bool(condizione)))
    print(("  OK   " if condizione else "  NO   ") + descrizione)


U = {f["nome"]: f["url"] for f in radar.FONTI}

# ---------------------------------------------------------------- giro 1
# Giornata normale: un annuncio ufficiale, la stessa notizia ripresa da 3 siti,
# una notizia sul caro chip, e due cose che NON devono entrare.
g1 = {
    U["PlayStation Blog"]: [
        voce("A Look at the Future of PlayStation", "https://blog.playstation.com/2026/12/07/future-of-playstation/",
             0, "Sony shares the first details of the next PlayStation console."),
        voce("Astro Bot update out now", "https://blog.playstation.com/2026/12/07/astro-bot-update/",
             0, "A new level for Astro Bot."),                                    # non pertinente
    ],
    U["Google News (PS6, italiano)"]: [
        voce("Sony svela il futuro di PlayStation: PS6 è ufficiale - Multiplayer.it",
             "https://multiplayer.it/notizie/ps6-ufficiale-sony.html", 0,
             "Sony ha confermato di essere al lavoro sulla prossima console.", "Multiplayer.it"),
        voce("PS6 è ufficiale: Sony svela il futuro di PlayStation - Everyeye",
             "https://www.everyeye.it/notizie/ps6-ufficiale-futuro-playstation.html", 0,
             "Arriva la conferma da Sony.", "Everyeye"),                            # doppione
        voce("Sony conferma il futuro di PlayStation, PS6 ufficiale - SpazioGames",
             "https://www.spaziogames.it/ps6-ufficiale-sony-conferma/", 0,
             "La conferma ufficiale.", "SpazioGames"),                              # doppione
    ],
    U["Google News (caro chip, italiano)"]: [
        voce("DRAM: i prezzi salgono ancora, console a rischio aumento - HDblog",
             "https://www.hdblog.it/dram-prezzi-console-2026/", 1,
             "I prezzi della DRAM continuano a salire e le console potrebbero costare di più.", "HDblog"),
        voce("Nuovo frigorifero smart: prezzi delle memorie in calo - Sconti.com",
             "https://sconti.com/frigorifero-smart-offerta/", 1,
             "Offerta sul frigorifero.", "Sconti.com"),                             # non pertinente
    ],
}
d1, n1, a1 = giro("GIRO 1 — giornata normale, con doppioni e rumore", g1, azzera=True)
print()
controlla("l'annuncio sul blog Sony entra ANCHE SE non dice mai «PS6»",
          any("blog.playstation.com/2026/12/07/future" in n["url"] for n in n1))
controlla("quell'annuncio e' marcato «ufficiale» e «alta»",
          any("future-of-playstation" in n["url"] and n["tag"] == "ufficiale"
              and n["importanza"] == "alta" for n in n1))
controlla("la stessa notizia ripresa da 3 siti italiani entra una volta sola",
          sum(1 for n in n1 if n["url"] in (
              "https://multiplayer.it/notizie/ps6-ufficiale-sony.html",
              "https://www.everyeye.it/notizie/ps6-ufficiale-futuro-playstation.html",
              "https://www.spaziogames.it/ps6-ufficiale-sony-conferma/")) == 1)
controlla("il gioco Astro Bot non entra (non parla di PS6)",
          not any("astro" in n["titolo"].lower() for n in n1))
controlla("il frigorifero non entra (non parla di console)",
          not any("frigorifero" in n["titolo"].lower() for n in n1))
controlla("la notizia sulla DRAM entra nel tema «chip»",
          any(n["tema"] == "chip" for n in n1))
controlla("arriva una notifica di priorita' alta", a1 and a1[0][0] in ("high", "urgent"))
controlla("la fase sale da 1 a 2 (annunciata)", d1["stato"]["fase"] >= 2)

# ---------------------------------------------------------------- giro 2
# Le stesse notizie, di nuovo: non deve entrare niente e non deve avvisare.
d2, n2, a2 = giro("GIRO 2 — le stesse notizie una seconda volta", g1)
print()
controlla("nessuna notizia nuova al secondo passaggio", len(n2) == 0)
controlla("nessuna notifica al secondo passaggio", len(a2) == 0)
controlla("le notizie di prima sono ancora in pagina", len(d2["notizie"]) == len(d1["notizie"]))

# ---------------------------------------------------------------- giro 3
# Annunciata la data dei preordini: il semaforo deve diventare giallo.
g3 = {U["Google News (preordini, italiano)"]: [
    voce("PS6: i preordini apriranno il 4 marzo alle 23:00 - Multiplayer.it",
         "https://multiplayer.it/notizie/ps6-preordini-4-marzo.html", 0,
         "Sony ha comunicato la data di apertura dei preordini su PlayStation Direct.", "Multiplayer.it")]}
d3, n3, a3 = giro("GIRO 3 — annunciata la data dei preordini", g3)
print()
controlla("il semaforo passa a «preparati»", d3["stato"]["preordine"] == "preparati")
controlla("la notifica e' di priorita' alta", a3 and a3[0][0] == "high")
controlla("il testo del semaforo dice di preparare account e carta",
          "account" in d3["stato"]["cosaFare"].lower())

# ---------------------------------------------------------------- giro 4
# Giornata muta subito dopo: il semaforo NON deve tornare indietro.
d4, n4, a4 = giro("GIRO 4 — giornata muta dopo il giallo", {})
print()
controlla("il semaforo resta «preparati», non torna a «non-ancora»",
          d4["stato"]["preordine"] == "preparati")
controlla("nessuna notifica in una giornata muta", len(a4) == 0)

# ---------------------------------------------------------------- giro 5
# Preordini aperti davvero: rosso, priorita' massima.
g5 = {U["Google News (preordini, inglese)"]: [
    voce("PS6 preorders are live now at PlayStation Direct - VGC",
         "https://www.videogameschronicle.com/news/ps6-preorders-live/", 0,
         "Preorders for PlayStation 6 have opened.", "VGC")]}
d5, n5, a5 = giro("GIRO 5 — preordini aperti", g5)
print()
controlla("il semaforo passa a «adesso»", d5["stato"]["preordine"] == "adesso")
controlla("la notifica e' «urgent»", a5 and a5[0][0] == "urgent")
controlla("il titolo della notifica grida PREORDINA ADESSO",
          a5 and "PREORDINA ADESSO" in a5[0][1])
controlla("la fase arriva a 4 (preordini)", d5["stato"]["fase"] >= 4)

# ---------------------------------------------------------------- giro 6
# La sentinella del negozio vede comparire la PS6: deve bastare da sola.
d6, n6, a6 = giro("GIRO 6 — PRIMO avvistamento su Amazon: potrebbe essere un abbaglio",
                  {}, sentinelle_trovano=("Amazon.it",), azzera=True)
print()
controlla("al primo avvistamento NON grida «adesso»",
          d6["stato"]["preordine"] != "adesso")
controlla("passa al giallo «preparati»", d6["stato"]["preordine"] == "preparati")
controlla("avvisa comunque subito, senza aspettare", bool(a6))
controlla("il messaggio nomina Amazon", a6 and "Amazon" in a6[0][2])
controlla("il messaggio avverte che puo' essere un falso allarme",
          a6 and "falso allarme" in a6[0][2])

d7, n7, a7 = giro("GIRO 7 — SECONDO avvistamento di fila: stavolta e' vero", {},
                  sentinelle_trovano=("Amazon.it",))
print()
controlla("alla seconda conferma passa a «adesso»", d7["stato"]["preordine"] == "adesso")
controlla("la notifica e' «urgent»", a7 and a7[0][0] == "urgent")
controlla("il motivo dice che e' confermato due volte",
          a7 and "due volte" in a7[0][2])

d8, n8, a8 = giro("GIRO 8 — il negozio non mostra piu' niente", {})
print()
controlla("il semaforo non torna indietro da solo", d8["stato"]["preordine"] == "adesso")
controlla("il contatore delle conferme di Amazon si azzera",
          d8["stato"].get("confermeNegozi", {}).get("Amazon.it") == 0)

# --------------------------------------------------- il difetto dell'8 dicembre
print(f"\n{'='*78}\nIL FALSO ALLARME DELL'8 DICEMBRE PUO' RIPETERSI?\n{'='*78}")
import re as _re
def vede_ps6(html):
    t = radar.testo_visibile(html)
    return any(_re.search(p, t) for p in radar.P_SENTINELLA)

controlla("«ps6» dentro uno <script> NON fa scattare l'allarme",
          not vede_ps6('<html><head><script>var a="x7ps6qz";b.ps6_tracking=1;</script>'
                       '<style>.ps6-grid{color:red}</style></head>'
                       '<body><h1>PlayStation 5</h1><p>playstation</p></body></html>'))
controlla("«ps6» dentro un attributo NON fa scattare l'allarme",
          not vede_ps6('<body><div class="ps6" data-id="ps6-123"><p>playstation 5</p></div></body>'))
controlla("«ps6» attaccato ad altre lettere NON conta (xps6y)",
          not vede_ps6('<body><p>modello xps6y playstation</p></body>'))
controlla("«PlayStation 6» nel testo visibile SI'",
          vede_ps6('<body><h2>PlayStation 6 Console</h2><p>playstation</p></body>'))
controlla("«PS6» come parola intera nel testo visibile SI'",
          vede_ps6('<body><h2>Preordina PS6 oggi</h2></body>'))

# ---------------------------------------------------------------- resoconto
print("\n" + "=" * 78)
falliti = [d for d, ok in ESITI if not ok]
print(f"COLLAUDO: {len(ESITI) - len(falliti)} su {len(ESITI)} verifiche superate")
for d in falliti:
    print("  FALLITA:", d)
for f in (radar.FILE_DATI, radar.FILE_VISTI):
    if os.path.exists(f):
        os.remove(f)
print("file di prova cancellati. docs/dati.json non e' mai stato toccato.")
sys.exit(1 if falliti else 0)
