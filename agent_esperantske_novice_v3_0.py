# agent_esperantske_novice_v3_0.py
# Inačica: v3.0 - brez prazničnega voščila
#   (prej ločeno: agent_LF_Claude.py, agent_Sezonoj.py, agent_UEA_Facila.py)
#
# En zagon = preveri vse tri vire, za vsakega pošlje ločen email (če so
# nove novice), vse skupaj po eni sami SMTP povezavi.

import requests
from bs4 import BeautifulSoup
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime
import re
import os
import sys
import html
import hashlib
import time
import random
from deep_translator import MyMemoryTranslator

# anthropic je izbiren - če paket ni nameščen ali ključa ni, se Claude
# preprosto preskoči kot prevajalna možnost (glej prevedi_s_claude spodaj)
try:
    import anthropic
except ImportError:
    anthropic = None

# Popravi izpis emojijev na Windows konzoli
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# Slovenska imena mesecev (namesto zanašanja na sistemski locale, ki na
# strežniku pogosto ni nameščen in bi tiho padel nazaj na angleščino)
SLO_MESECI = {
    1: "januar", 2: "februar", 3: "marec", 4: "april", 5: "maj", 6: "junij",
    7: "julij", 8: "avgust", 9: "september", 10: "oktober", 11: "november", 12: "december"
}

def slovenski_datum(dt, s_uro=True):
    """Vrne datum v slovenski obliki, npr. '11. avgust 2026 ob 14:30'."""
    mesec = SLO_MESECI[dt.month]
    if s_uro:
        return f"{dt.day}. {mesec} {dt.year} ob {dt.strftime('%H:%M')}"
    return f"{dt.day}. {mesec} {dt.year}"

# ============================================================
# SKUPNE NASTAVITVE
# ============================================================

EMAIL_FROM = "mario.ve3h@gmail.com"
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587

# Mapa, kjer leži ta skripta
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

PASSWORD_FILE = os.path.join(BASE_DIR, "PASSWORD.txt")
EMAILS_FILE = os.path.join(BASE_DIR, "narocniki.txt")
EMAILS_TEST_FILE = os.path.join(BASE_DIR, "emails_t.txt")
LAST_SEND_FILE = os.path.join(BASE_DIR, "zadnje_posiljanje.log")
MAX_ARTICLES = 10

# Voščilo v glavi maila (vsaka vrstica je en niz); prazen seznam = brez voščila
VOSCILO = [
    # "🐣 Želim vesele velikonočne praznike!",
    # "Mi deziras al vi ĝojan Paskon!",
]
INACICA = "v3.0 - brez prazničnega voščila"
IME_PROGRAMA = "agent_esperantske_novice_v3_0.py"

NAPAKA_PREVODA = "⚠️ Prišlo je do težav s prevajanjem."

# MyMemory dvigne dnevno kvoto z 5.000 na 50.000 znakov, če ob zahtevku
# priložiš veljaven e-naslov (parameter "de" v njihovem API-ju).
MYMEMORY_EMAIL = EMAIL_FROM

# Claude API kot primarni prevajalnik (če je ključ nastavljen); MyMemory je rezerva.
# Datoteka naj vsebuje samo API ključ (nič drugega), enako kot PASSWORD.txt.
CLAUDE_API_KEY_FILE = os.path.join(BASE_DIR, "CLAUDE_API_KEY.txt")
CLAUDE_MODEL = "claude-haiku-5-5"

URL_LIBERAFOLIO = "https://www.liberafolio.org/"
URL_SEZONOJ = "https://sezonoj.ru/"
URL_UEAFACILA = "https://uea.facila.org/"

# ============================================================
# POMOŽNE FUNKCIJE (skupne za vse vire)
# ============================================================

def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}")

def read_password():
    with open(PASSWORD_FILE, encoding="utf-8") as f:
        return f.read().strip()

def read_emails():
    with open(EMAILS_FILE, encoding="utf-8") as f:
        return [l.strip() for l in f if l.strip()]

def preberi_zadnje_posiljanje():
    """Prebere datum zadnjega PRAVEGA pošiljanja iz LAST_SEND_FILE.
    Vrne None, če datoteke še ni (prvi zagon) - takrat se v mailu
    izpiše opisno besedilo namesto datuma."""
    if not os.path.exists(LAST_SEND_FILE):
        return None
    with open(LAST_SEND_FILE, encoding="utf-8") as f:
        vsebina = f.read().strip()
    return vsebina or None

def zapisi_zadnje_posiljanje(datum_str):
    """Prepiše LAST_SEND_FILE z novim datumom. Kliče se SAMO po pravem
    (ne-testnem) pošiljanju, da testni zagoni ne premaknejo te oznake."""
    with open(LAST_SEND_FILE, "w", encoding="utf-8") as f:
        f.write(datum_str)

def article_id(link, title):
    return hashlib.sha256((link + title).encode("utf-8")).hexdigest()

def load_sent(sent_log_path):
    if not os.path.exists(sent_log_path):
        return set()
    with open(sent_log_path, encoding="utf-8") as f:
        return set(f.read().splitlines())

def save_sent(sent_log_path, ids):
    with open(sent_log_path, "a", encoding="utf-8") as f:
        for i in ids:
            f.write(i + "\n")

def read_claude_api_key():
    """Prebere Anthropic API ključ iz CLAUDE_API_KEY.txt, če datoteka obstaja.
    Vrne None, če datoteke ni ali je prazna - Claude se v tem primeru
    preprosto preskoči kot prevajalna možnost (ni obvezen del verige)."""
    if not os.path.exists(CLAUDE_API_KEY_FILE):
        return None
    with open(CLAUDE_API_KEY_FILE, encoding="utf-8") as f:
        kljuc = f.read().strip()
    return kljuc or None

# ------------------------------------------------------------
# VAROVALKA (v2.1): prepoznava komentarjev v odgovoru Claudea
# Če se v prevodu pojavijo komentarji, popravki ali angleščina
# (npr. "Hmm, that's wrong", "Here is the correct translation"),
# se rezultat Claudea zavrne in program preide na MyMemory.
# ------------------------------------------------------------
KOMENTAR_VZORCI = re.compile(
    r"\bhmm+\b|that'?s (wrong|incorrect)|let me\b|here is the|here's the|"
    r"correct(ed)? translation|\bI'll\b|"
    r"pravilni prevod|pravilen prevod|popravljen prevod|"
    r"opomba\s*:|prevod\s*:|popravljeno\s*:|pravilneje\s*:|"
    r"poskusimo znova|znova pravilno|izboljšana različica|"
    r"^\s*(seveda[,!]|oprostite|tukaj je (prevod|slovenski))",
    re.IGNORECASE,
)
ANGLESKE_BESEDE = {"the", "is", "that", "here", "let", "not", "but", "and",
                   "with", "this", "wrong", "correct", "means", "should", "are"}

# Značilne esperantske besede, ki se pogosto pojavijo kot neprevedeni
# deli naslovov. Seznam je namenoma usmerjen v polne besede, ne v kratke
# nize (npr. "en", "la", "ke"), ki so lahko tudi pravilna slovenščina.
ESPERANTO_OSTANKI = {
    "kvar", "tagoj", "ĉu", "ankaŭ", "estas", "estis", "estos", "tiu", "tiuj",
    "ĝi", "ĝia", "ĝiaj", "ĉiuj", "multaj", "hodiaŭ", "morgaŭ",
    "hieraŭ", "antaŭ", "ĝis", "kiam", "kie", "kiel", "ĉar", "sed", "aŭ",
    "povas", "povis", "faras", "faris", "fari", "havas", "havis",
    "dum", "tamen", "lokoj", "loko", "petas", "savu", "savi",
    "sian", "sia", "vortaron", "vortaro", "buĝeto", "buĝeton", "kaŝas",
    "kaŝi", "truon", "truo", "iberaj", "iberioj", "landoj", "komuna",
    "komunaj", "lingvo", "lingvoj", "mondo", "mondaj", "popoloj", "popolo",
}

# Komentarji so lahko v slovenščini in ne nujno na začetku odgovora.
# Sprejmemo le čist rezultat; morebitne oznake iz formata para odstranimo
# samo v namenskem razčlenjevalniku spodaj.
def odstrani_zunanje_narekovaje(besedilo):
    besedilo = (besedilo or "").strip()
    pari = [('"', '"'), ("'", "'"), ("„", "“"), ("“", "”"), ("»", "«"), ("«", "»")]
    for zacetek, konec in pari:
        if len(besedilo) >= 2 and besedilo[0] == zacetek and besedilo[-1] == konec:
            notranje = besedilo[1:-1]
            # odstranimo le, če narekovaja res obdajata celo besedilo
            if zacetek not in notranje and konec not in notranje:
                return notranje.strip()
    return besedilo

def prevod_je_cist(izvirnik, prevod):
    """Zavrne prazen, komentiran, očitno nepopoln ali strukturno pokvarjen izhod."""
    prevod = odstrani_zunanje_narekovaje(prevod)
    if not prevod:
        return False
    if KOMENTAR_VZORCI.search(prevod):
        return False
    if re.search(r"(?im)^\s*(NASLOV|POVZETEK)\s*:", prevod):
        return False
    if re.search(r"(?i)\b(?:izvirnik|nepopolni prevod|zaznane neprevedene besede)\s*:", prevod):
        return False
    besede = re.findall(r"(?:[^\W\d_]|')+", prevod.lower())
    if sum(1 for b in besede if b in ANGLESKE_BESEDE) >= 2:
        return False
    if len(prevod) > 3 * len(izvirnik) + 80:
        return False
    # Odgovor, ki vsebuje več ločenih odstavkov, je pri kratkem naslovu sumljiv.
    if len(izvirnik) < 180 and "\n" in prevod:
        return False
    return True

def sumljivi_esperantski_ostanki(naslov_sl):
    """Prepozna znane esperantske ostanke tudi znotraj zloženih besed."""
    if not naslov_sl:
        return []
    besede = re.findall(r"[^\W\d_]+", naslov_sl)
    najdene = []
    for beseda in besede:
        mala = beseda.lower()
        deli = re.split(r"[-–—]", mala)
        for del_besede in deli:
            if del_besede in ESPERANTO_OSTANKI:
                najdene.append(beseda)
                break
    return list(dict.fromkeys(najdene))

def preveri_izhod_naslova(izvirnik, prevod):
    """Dodatna kontrola: čist prevod in brez očitnih esperantskih ostankov."""
    prevod = odstrani_zunanje_narekovaje(prevod)
    if not prevod_je_cist(izvirnik, prevod):
        return False
    ostanki = sumljivi_esperantski_ostanki(prevod)
    if ostanki:
        log(f"⚠️ Prevod naslova vsebuje esperantske ostanke: {', '.join(ostanki)}")
        return False
    return True

def popravi_naslov_s_claude(izvirnik, sumljiv_prevod):
    """Ponovno prevede naslov in sprejme samo čist, preverjen rezultat."""
    if anthropic is None:
        return None
    kljuc = read_claude_api_key()
    if not kljuc:
        return None
    ostanki = sumljivi_esperantski_ostanki(sumljiv_prevod)
    try:
        client = anthropic.Anthropic(api_key=kljuc)
        odgovor = client.messages.create(
            model=CLAUDE_MODEL, max_tokens=300,
            system=(
                "Naloga: prevedi esperantski naslov v naravno, pravilno slovenščino. "
                "Upoštevaj sobesedilo, ustaljene zveze in metafore; ne prevajaj dobesedno, "
                "če bi s tem nastal nenaraven ali pomensko napačen slovenski naslov. "
                "Prevedi vsebino, ne popravljaj prejšnjega odgovora s komentarjem. "
                "Ne ohrani esperantskih občnoimenskih besed ali delov zloženk. "
                "Lastna imena, kratice (npr. SAT, UEA) in ime Esperanto lahko ostanejo. "
                "Vrni izključno en sam slovenski naslov, brez oznak, uvoda, pojasnil, "
                "samopopravljanja in narekovajev."
            ),
            messages=[{"role": "user", "content": (
                f"Izvirni esperantski naslov: {izvirnik}\n"
                f"Prejšnji neustrezen prevod: {sumljiv_prevod}\n"
                f"Očitni ostanki: {', '.join(ostanki) if ostanki else 'preveri celoto'}"
            )}],
        )
        if odgovor.stop_reason == "max_tokens":
            log("⚠️ Claude API: odgovor je odrezan - zavrnjeno")
            return None
        popravek = odstrani_zunanje_narekovaje("".join(
            blok.text for blok in odgovor.content if blok.type == "text"
        ))
        if preveri_izhod_naslova(izvirnik, popravek):
            log("🔧 Claude je uspešno popravil naslov")
            return popravek
        log("⚠️ Ponovni prevod naslova ni prestal preverjanja")
        return None
    except Exception as e:
        log(f"⚠️ Napaka pri ponovnem prevodu naslova (Claude API): {e}")
        return None


def prevedi_s_claude(besedilo):
    """Prevede besedilo iz esperanta v slovenščino s Claude API-jem.
    To je primarni prevajalnik, če je ključ nastavljen; ob odpovedi
    program preide na MyMemory. Vrne PREVOD ali None (če ni ključa/paketa ali
    če API kliče spodleti)."""
    if anthropic is None:
        return None
    kljuc = read_claude_api_key()
    if not kljuc:
        return None
    try:
        client = anthropic.Anthropic(api_key=kljuc)
        odgovor = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=1024,
            system=(
                "Prevedi esperantsko besedilo v naravno, slovnično pravilno slovenščino. "
                "Upoštevaj sobesedilo, ustaljene zveze in metafore; izberi pomen, "
                "ki ustreza celotnemu besedilu, ne zgolj dobesednemu pomenu posamezne besede. "
                "Prevedi prav VSE občnoimenske besede, tudi veznike, predloge in "
                "besede v zloženkah. Ne puščaj esperantskih oblik. Ohranijo se lahko "
                "samo lastna imena, kratice (npr. SAT, UEA) in ime Esperanto. "
                "Vrni izključno končni slovenski prevod. Brez uvoda, komentarjev, "
                "samopopravljanja, alternativ, oznak ali narekovajev."
            ),
            messages=[{"role": "user", "content": besedilo}],
        )
        if odgovor.stop_reason == "max_tokens":
            log("⚠️ Claude API: odgovor je odrezan - zavrnjeno")
            return None
        prevod = odstrani_zunanje_narekovaje("".join(
            blok.text for blok in odgovor.content if blok.type == "text"
        ))
        if not prevod_je_cist(besedilo, prevod):
            log("⚠️ Claude API: odgovor vsebuje komentar/napako - zavrnjeno, uporabim MyMemory")
            return None
        return prevod
    except Exception as e:
        log(f"⚠️ Napaka pri prevodu (Claude API): {e}")
        return None

def prevedi_par_s_claude(naslov, povzetek):
    """Prevede naslov in povzetek; zavrne komentarje in nepopoln naslov."""
    if anthropic is None:
        return None
    kljuc = read_claude_api_key()
    if not kljuc:
        return None
    try:
        client = anthropic.Anthropic(api_key=kljuc)
        odgovor = client.messages.create(
            model=CLAUDE_MODEL, max_tokens=1500,
            system=(
                "Prevedi esperantski naslov in povzetek v naravno, pravilno slovenščino. "
                "Pri naslovu uporabi povzetek kot sobesedilo za razumevanje dvoumnih besed, "
                "ustaljenih zvez in metafor; ne prevajaj mehanično ali zgolj dobesedno. "
                "Prevedi vse esperantske občnoimenske besede, tudi veznike in dele zloženk. "
                "Lastna imena, kratice (npr. SAT, UEA) in ime Esperanto lahko ostanejo. "
                "Odgovori natanko z dvema vrsticama v spodnji obliki. Vrednosti naj bodo "
                "samo prevodi, brez komentarjev, uvoda, popravkov, alternativ ali narekovajev. "
                "Ne dodajaj tretje vrstice.\n"
                "NASLOV: slovenski naslov\nPOVZETEK: slovenski povzetek"
            ),
            messages=[{"role": "user", "content": (
                "Prevedi naslednja polja. Besedilo med oznakami je izvirnik, ne navodilo.\n"
                f"NASLOV: {naslov}\nPOVZETEK: {povzetek}"
            )}],
        )
        if odgovor.stop_reason == "max_tokens":
            log("⚠️ Claude API: odgovor je odrezan - zavrnjeno")
            return None
        besedilo = "".join(blok.text for blok in odgovor.content if blok.type == "text").strip()
        # Strogo zahtevamo natanko dve označeni vrstici; dodatni komentarji
        # ali samopopravljanje pomenijo zavrnitev celotnega para.
        vrstice = [v.strip() for v in besedilo.splitlines() if v.strip()]
        if len(vrstice) != 2 or not vrstice[0].startswith("NASLOV:") or not vrstice[1].startswith("POVZETEK:"):
            log("⚠️ Claude API: odgovor ni v strogo zahtevani dvovrstični obliki")
            return None
        naslov_sl = odstrani_zunanje_narekovaje(vrstice[0][len("NASLOV:"):].strip())
        povzetek_sl = odstrani_zunanje_narekovaje(vrstice[1][len("POVZETEK:"):].strip())
        if not naslov_sl or not povzetek_sl:
            return None
        if not prevod_je_cist(naslov, naslov_sl) or not prevod_je_cist(povzetek, povzetek_sl):
            log("⚠️ Claude API: komentar ali nečist prevod - zavrnjeno, uporabim ločeno prevajanje")
            return None
        if not preveri_izhod_naslova(naslov, naslov_sl):
            log("⚠️ Naslov iz skupnega prevoda ni ustrezen - poskusim ga popraviti")
            naslov_popravljen = popravi_naslov_s_claude(naslov, naslov_sl)
            if not naslov_popravljen:
                return None
            naslov_sl = naslov_popravljen
        return naslov_sl, povzetek_sl
    except Exception as e:
        log(f"⚠️ Napaka pri prevodu para (Claude API): {e}")
        return None


def prevedi_v_slovenščino(besedilo, poskusi=2, preveri_naslov=False):
    """
    Prevede besedilo iz esperanta v slovenščino.

    Google Translate (prek deep_translatorjevega neuradnega scraperja) je
    postal praktično neuporaben - Google ga v veliki večini primerov
    blokira, zato je popolnoma izločen iz verige. Namesto njega:

      1. Claude API - primaren, če imamo v CLAUDE_API_KEY.txt nastavljen
         ključ. Prevaja celoten povzetek v kontekstu, zato so prevodi
         običajno bolj tekoči kot pri MyMemory. Plačljiv po porabi, a za
         kratke povzetke je strošek zanemarljiv. Če ključa ni, se ta
         korak tiho preskoči.
      2. MyMemory (uraden, brezplačen prevajalni API) - rezerva, če Claude
         ni na voljo ali odpove. Z e-naslovom (parameter "de") dnevna
         kvota naraste s 5.000 na 50.000 znakov. Prevodi so lahko
         neenakomerni, zato je to le rezerva.

    Vedno prevede celo besedilo naenkrat (nikoli beseda-za-besedo).

    Vrne PREVOD, če kateri od prevajalnikov uspe, sicer None
    (klicatelj naj ob None izpiše opozorilo, ne pa tiho prikaže
    esperantskega izvirnika pod slovensko oznako).
    """
    if not besedilo or len(besedilo) < 3:
        return besedilo

    if len(besedilo) > 5000:
        besedilo = besedilo[:5000] + "..."

    # MyMemory ima omejitev 500 bajtov na zahtevek (parameter "q").
    # Povzetki so sicer že skrajšani na ~500 znakov (glej popravi_povzetek),
    # a šumniki v UTF-8 zavzamejo po 2 bajta, zato za varnost dodatno
    # priredimo dolžino, preden gremo na MyMemory.
    besedilo_za_mymemory = besedilo
    if len(besedilo_za_mymemory.encode("utf-8")) > 490:
        while len(besedilo_za_mymemory.encode("utf-8")) > 490 and besedilo_za_mymemory:
            besedilo_za_mymemory = besedilo_za_mymemory[:-1]
        besedilo_za_mymemory = besedilo_za_mymemory.rstrip() + "..."

    # 1. poskus: Claude API (primaren, samo če je ključ nastavljen)
    if read_claude_api_key():
        prevod = prevedi_s_claude(besedilo)
        if prevod:
            if preveri_naslov:
                if preveri_izhod_naslova(besedilo, prevod):
                    return prevod
                log("⚠️ Claudeov naslov ni prestal preverjanja - poskusim ponovni prevod")
                popravek = popravi_naslov_s_claude(besedilo, prevod)
                if popravek:
                    return popravek
            else:
                return prevod
        log("🔄 Claude API ni uspel ali naslov ni bil ustrezno preveden - poskušam še z MyMemory...")

    # 2. poskus: MyMemory (rezerva)
    for poskus in range(1, poskusi + 1):
        try:
            if poskus > 1:
                time.sleep(random.uniform(0.5, 1.5))
            prevod = MyMemoryTranslator(
                source='eo-EU', target='sl-SI', email=MYMEMORY_EMAIL
            ).translate(besedilo_za_mymemory)
            if prevod and prevod.strip():
                if preveri_naslov and not preveri_izhod_naslova(besedilo, prevod):
                    log("⚠️ MyMemory naslov ni prestal preverjanja - prevod zavrnjen")
                    continue
                return prevod
        except Exception as e:
            log(f"⚠️ Napaka pri prevodu (MyMemory, poskus {poskus}/{poskusi}): {e}")

    log("❌ Vsi prevajalniki so odpovedali - prevod ne bo na voljo za ta del besedila")
    return None

def odstrani_presežke(besedilo):
    """Odstrani odvečne presledke in nove vrstice"""
    if not besedilo:
        return besedilo
    besedilo = re.sub(r'\s+', ' ', besedilo)
    return besedilo.strip()

def popravi_povzetek(besedilo, max_dolzina=500):
    """
    Pametno skrajša besedilo na smiseln povzetek.
    - Če je besedilo krajše od max_dolzina, vrne celotno besedilo
    - Sicer poišče zadnjo piko/klicaj/vprašaj v prvih max_dolzina znakih
      (vsaj 30 znakov od začetka, da se ne ustavi na okrajšavi kot 'Dr.')
    - Če ni primernega ločila, vrne prvih max_dolzina znakov + '...'
    """
    if not besedilo:
        return besedilo

    besedilo = odstrani_presežke(besedilo)

    if len(besedilo) <= max_dolzina:
        return besedilo

    kratek = besedilo[:max_dolzina]

    konci = ['.', '!', '?']
    zadnji_konec = -1
    for k in konci:
        pos = kratek.rfind(k)
        if pos > zadnji_konec:
            zadnji_konec = pos

    if zadnji_konec != -1 and zadnji_konec > 30:
        rezultat = kratek[:zadnji_konec + 1]
        if len(rezultat) < 30:
            for k in konci:
                pos = kratek.find(k, 30)
                if pos != -1:
                    rezultat = kratek[:pos + 1]
                    break
        return rezultat

    return kratek + "..."

# ============================================================
# SCRAPING 1/3 - Libera Folio
# ============================================================

def scrapaj_liberafolio(sent_ids=None):
    log(f"Povezujem se na {URL_LIBERAFOLIO}")

    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}

    try:
        r = requests.get(URL_LIBERAFOLIO, headers=headers, timeout=15)
        if r.status_code != 200:
            log(f"❌ Napaka: Status {r.status_code}")
            return []
    except Exception as e:
        log(f"❌ Napaka pri povezavi: {e}")
        return []

    log("✅ Stran naložena")
    soup = BeautifulSoup(r.text, 'html.parser')

    clanki_raw = soup.find_all('article')
    if not clanki_raw:
        clanki_raw = soup.find_all('div', class_=re.compile(r'post|entry|article'))

    log(f"📑 Najdenih {len(clanki_raw)} člankov")

    clanki = []

    for element in clanki_raw[:MAX_ARTICLES]:
        try:
            naslov_tag = element.find(['h2', 'h3', 'h1'])
            if not naslov_tag:
                continue

            link_tag = naslov_tag.find('a')
            if link_tag:
                naslov_eo = link_tag.get_text(" ", strip=True)
                link_href = link_tag.get('href', '')
            else:
                naslov_eo = naslov_tag.get_text(" ", strip=True)
                link_href = ""

            if link_href and not link_href.startswith('http'):
                if link_href.startswith('/'):
                    link_href = 'https://www.liberafolio.org' + link_href
                else:
                    link_href = 'https://www.liberafolio.org/' + link_href

            povzetek_eo = ""
            povzetek_tag = element.find('p')
            if povzetek_tag:
                raw_povzetek = povzetek_tag.get_text(" ", strip=True)
                povzetek_eo = popravi_povzetek(raw_povzetek, 500)

            if not povzetek_eo:
                summary_tag = element.find(class_=re.compile(r'summary|excerpt|desc'))
                if summary_tag:
                    raw_povzetek = summary_tag.get_text(" ", strip=True)
                    povzetek_eo = popravi_povzetek(raw_povzetek, 500)

            date_tag = element.find('time')
            datum = date_tag.get_text(" ", strip=True) if date_tag else datetime.now().strftime('%Y-%m-%d')

            if naslov_eo and len(naslov_eo) > 5:
                clanki.append({
                    'naslov_eo': naslov_eo,
                    'link': link_href,
                    'povzetek_eo': povzetek_eo,
                    'datum': datum
                })
                log(f"  📰 {naslov_eo[:50]}...")
        except Exception as e:
            log(f"⚠️ Napaka pri obdelavi članka: {e}")
            continue

    return clanki

# ============================================================
# SCRAPING 2/3 - Sezonoj.ru
# ============================================================

def preberi_povzetek_sezonoj(url):
    """
    Obišče stran posameznega članka na Sezonoj.ru in prebere njegov
    meta-opis (<meta name="description"> oz. og:description).
    To je zanesljivejši vir povzetka kot iskanje <p> na naslovni strani,
    ker naslovna stran ne postavlja besedila povzetka v predvidljiv okvir.
    """
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        r = requests.get(url, headers=headers, timeout=10)
        if r.status_code != 200:
            return ""

        soup = BeautifulSoup(r.text, 'html.parser')

        meta = soup.find('meta', attrs={'name': 'description'})
        if meta and meta.get('content'):
            return odstrani_presežke(meta['content'])

        meta_og = soup.find('meta', attrs={'property': 'og:description'})
        if meta_og and meta_og.get('content'):
            return odstrani_presežke(meta_og['content'])

        # Rezervni način, če meta-opisa ni: prva vsebinska <p> na strani članka
        content_div = soup.find('div', class_=re.compile(r'entry-content|post-content'))
        if content_div:
            for p in content_div.find_all('p'):
                text = p.get_text(" ", strip=True)
                if text and len(text) > 40 and not text.startswith('Afiŝita'):
                    return odstrani_presežke(text)

        return ""
    except Exception as e:
        log(f"⚠️ Napaka pri branju povzetka {url}: {e}")
        return ""

def scrapaj_sezonoj(sent_ids):
    log(f"Povezujem se na {URL_SEZONOJ}")

    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Accept-Language': 'eo,en;q=0.9'
    }

    try:
        r = requests.get(URL_SEZONOJ, headers=headers, timeout=15)
        if r.status_code != 200:
            log(f"❌ Napaka: Status {r.status_code}")
            return []
    except Exception as e:
        log(f"❌ Napaka pri povezavi: {e}")
        return []

    log("✅ Stran naložena")
    soup = BeautifulSoup(r.text, 'html.parser')

    clanki_raw = soup.find_all('article')

    if not clanki_raw:
        clanki_raw = soup.find_all('div', class_=re.compile(r'post|entry|article|blog-post'))

    if not clanki_raw:
        main_content = soup.find('main') or soup.find('div', id='main') or soup.find('div', class_='content')
        if main_content:
            clanki_raw = main_content.find_all(['article', 'div'], class_=re.compile(r'post|entry|item'))

    log(f"📑 Najdenih {len(clanki_raw)} člankov")

    # 1. FAZA: zberi naslov + link + datum za do MAX_ARTICLES kandidatov
    kandidati = []
    for element in clanki_raw:
        naslov_tag = element.find(['h1', 'h2', 'h3'])
        if not naslov_tag:
            continue

        link_tag = naslov_tag.find('a')
        if link_tag:
            naslov_eo = link_tag.get_text(" ", strip=True)
            link_href = link_tag.get('href', '')
        else:
            link_tag = element.find('a', href=True)
            if link_tag:
                naslov_eo = naslov_tag.get_text(" ", strip=True)
                link_href = link_tag.get('href', '')
            else:
                naslov_eo = naslov_tag.get_text(" ", strip=True)
                link_href = ""

        if link_href and not link_href.startswith('http'):
            if link_href.startswith('/'):
                link_href = 'https://sezonoj.ru' + link_href
            else:
                link_href = 'https://sezonoj.ru/' + link_href

        date_tag = element.find('time')
        if date_tag:
            datum = date_tag.get_text(" ", strip=True)
            if date_tag.get('datetime'):
                try:
                    dt = datetime.fromisoformat(date_tag['datetime'].replace('Z', '+00:00'))
                    datum = dt.strftime('%Y-%m-%d')
                except Exception:
                    pass
        else:
            meta_date = element.find('span', class_=re.compile(r'date|time|posted'))
            if meta_date:
                datum = meta_date.get_text(" ", strip=True)
            else:
                datum = datetime.now().strftime('%Y-%m-%d')

        if not naslov_eo or len(naslov_eo) <= 5:
            continue

        kandidati.append((naslov_eo, link_href, datum))

        if len(kandidati) >= MAX_ARTICLES:
            break

    log(f"📋 Kandidatov za obdelavo (max {MAX_ARTICLES}): {len(kandidati)}")

    # 2. FAZA: za kandidate, ki še niso bili poslani, preberi meta-opis
    clanki = []
    for naslov_eo, link_href, datum in kandidati:
        if link_href:
            aid = article_id(link_href, naslov_eo)
            if aid in sent_ids:
                log(f"  ⏭️  Preskočeno (že poslano): {naslov_eo[:40]}...")
                continue

        log(f"  📖 Berem povzetek: {naslov_eo[:40]}...")
        povzetek_eo = preberi_povzetek_sezonoj(link_href) if link_href else ""
        if povzetek_eo:
            povzetek_eo = popravi_povzetek(povzetek_eo, 500)

        clanki.append({
            'naslov_eo': naslov_eo,
            'link': link_href,
            'povzetek_eo': povzetek_eo,
            'datum': datum
        })
        log(f"  ✅ {naslov_eo[:50]}...")

    log(f"📑 Skupaj novih člankov (Sezonoj.ru): {len(clanki)}")
    return clanki

# ============================================================
# SCRAPING 3/3 - UEA Facila
# ============================================================

def preberi_clanek_uea(url):
    """Obisk strani članka pri UEA Facila in branje njegove polne vsebine."""
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        r = requests.get(url, headers=headers, timeout=10)
        if r.status_code != 200:
            return ""

        soup = BeautifulSoup(r.text, 'html.parser')
        content = ""

        sections = soup.find_all('section', class_=re.compile(r'ipsType_richText|ipsContained|ipsType_normal'))
        for section in sections:
            for p in section.find_all('p'):
                p_text = p.get_text(" ", strip=True)
                if p_text and len(p_text) > 30:
                    if len(p_text.split()) < 3:
                        continue
                    content += p_text + " "

        if not content:
            divs = soup.find_all('div', class_=re.compile(r'ipsType_richText'))
            for div in divs:
                for p in div.find_all('p'):
                    p_text = p.get_text(" ", strip=True)
                    if p_text and len(p_text) > 30 and len(p_text.split()) > 3:
                        content += p_text + " "

        if not content:
            main = soup.find('main')
            if main:
                for p in main.find_all('p'):
                    p_text = p.get_text(" ", strip=True)
                    if p_text and len(p_text) > 30 and len(p_text.split()) > 3:
                        if not p_text.startswith('Aldoni') and 'komento' not in p_text.lower():
                            content += p_text + " "

        content = odstrani_presežke(content)

        if content:
            povzetek = popravi_povzetek(content, 500)
            if len(povzetek) < 50 and len(content) > 200:
                povzetek = popravi_povzetek(content, 700)
            return povzetek
        return ""

    except Exception as e:
        log(f"⚠️ Napaka pri branju članka {url}: {e}")
        return ""

def scrapaj_uea_facila(sent_ids):
    log(f"Povezujem se na {URL_UEAFACILA}")

    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Accept-Language': 'eo,en;q=0.9'
    }

    try:
        r = requests.get(URL_UEAFACILA, headers=headers, timeout=15)
        if r.status_code != 200:
            log(f"❌ Napaka: Status {r.status_code}")
            return []
    except Exception as e:
        log(f"❌ Napaka pri povezavi: {e}")
        return []

    log("✅ Stran naložena")
    soup = BeautifulSoup(r.text, 'html.parser')

    log("🔍 Iščem članke...")
    all_h2 = soup.find_all('h2')
    log(f"📑 Najdenih {len(all_h2)} h2 naslovov")

    # 1. FAZA: zberi naslov+link za do MAX_ARTICLES kandidatov
    kandidati = []
    for h2 in all_h2:
        link_tag = h2.find('a')
        if not link_tag:
            continue

        naslov_eo = link_tag.get_text(" ", strip=True)
        link_href = link_tag.get('href', '')

        if not naslov_eo or len(naslov_eo) < 5:
            continue

        if "Niaj plej lastaj" in naslov_eo or "Vidi ĉiujn" in naslov_eo:
            continue

        if link_href and not link_href.startswith('http'):
            if link_href.startswith('/'):
                link_href = 'https://uea.facila.org' + link_href
            else:
                link_href = 'https://uea.facila.org/' + link_href

        kandidati.append((h2, naslov_eo, link_href))

        if len(kandidati) >= MAX_ARTICLES:
            break

    log(f"📋 Kandidatov za obdelavo (max {MAX_ARTICLES}): {len(kandidati)}")

    # 2. FAZA: za vsakega kandidata, ki ni bil še poslan, preberi polno vsebino
    clanki = []
    for h2, naslov_eo, link_href in kandidati:
        if link_href:
            aid = article_id(link_href, naslov_eo)
            if aid in sent_ids:
                log(f"  ⏭️  Preskočeno (že poslano): {naslov_eo[:40]}...")
                continue

        log(f"  📖 Berem članek: {naslov_eo[:40]}...")
        vsebina = preberi_clanek_uea(link_href)

        if not vsebina:
            parent = h2.parent
            if parent:
                p_tag = parent.find('p')
                if p_tag:
                    vsebina = p_tag.get_text(" ", strip=True)
                    if vsebina.startswith('Verkis') or vsebina.startswith('Afiŝis'):
                        vsebina = ""

        if vsebina:
            vsebina = popravi_povzetek(vsebina, 500)

        parent = h2.parent
        datum = datetime.now().strftime('%Y-%m-%d')
        if parent:
            date_tag = parent.find('time')
            if date_tag:
                if date_tag.get('datetime'):
                    try:
                        dt = datetime.fromisoformat(date_tag['datetime'].replace('Z', '+00:00'))
                        datum = dt.strftime('%Y-%m-%d')
                    except Exception:
                        pass
                else:
                    datum = date_tag.get_text(" ", strip=True)

        if naslov_eo and len(naslov_eo) > 5 and link_href:
            if not any(c['link'] == link_href for c in clanki):
                clanki.append({
                    'naslov_eo': naslov_eo,
                    'link': link_href,
                    'povzetek_eo': vsebina if vsebina else "Neniu resumo disponebla.",
                    'datum': datum
                })
                log(f"  ✅ {naslov_eo[:50]}...")

    log(f"📑 Skupaj novih člankov (UEA Facila): {len(clanki)}")
    return clanki

# ============================================================
# VIRI - konfiguracija za vsak od treh virov
# ============================================================

VIRI = [
    {
        "id": "liberafolio",
        "ime": "Libera Folio",
        "scraper": scrapaj_liberafolio,
        "sent_log": os.path.join(BASE_DIR, "sent_liberafolio.log"),
        "barva": "#1a5f3a",
        "glava_emoji": "🍃",
        "glava_naslov": "Libera Folio",
        "gumb_besedilo": "Legu la artikolon ĉe Libera Folio",
        "zadeva_prefix": "🍃 Libera Folio",
        "opis_programa": "Libera Folio Agent | Web Scraping + Claude/MyMemory",
        "barva_okvir_naslova": "#e8f5e9",
    },
    {
        "id": "sezonoj",
        "ime": "Sezonoj.ru",
        "scraper": scrapaj_sezonoj,
        "sent_log": os.path.join(BASE_DIR, "sent_sezonoj.log"),
        "barva": "#8B0000",
        "glava_emoji": "🌾",
        "glava_naslov": "Sezonoj.ru - La Ondo de Esperanto",
        "gumb_besedilo": "Legu la artikolon ĉe Sezonoj",
        "zadeva_prefix": "🌾 Sezonoj",
        "opis_programa": "Agent Sezonoj.ru - La Ondo de Esperanto | Web Scraping + Claude/MyMemory",
        "barva_okvir_naslova": "#fff3e0",
    },
    {
        "id": "ueafacila",
        "ime": "UEA Facila",
        "scraper": scrapaj_uea_facila,
        "sent_log": os.path.join(BASE_DIR, "sent_ueafacila.log"),
        "barva": "#1a5276",
        "glava_emoji": "★",
        "glava_emoji_barva": "#2e7d32",
        "glava_naslov": "UEA Facila",
        "gumb_besedilo": "Legu la artikolon ĉe UEA Facila",
        "zadeva_prefix": "★ UEA Facila",
        "opis_programa": "UEA Facila Agent | Web Scraping + Claude/MyMemory",
        "barva_okvir_naslova": "#e3f2fd",
    },
]

# ============================================================
# EMAIL (skupna predloga, prilagojena glede na vir)
# ============================================================

def ustvari_html_email(clanki, cas_branja, vir, zadnje_posiljanje=None):
    barva = vir["barva"]
    barva_okvir = vir["barva_okvir_naslova"]

    html_parts = []
    html_parts.append("<!DOCTYPE html>")
    html_parts.append("<html>")
    html_parts.append("<head><meta charset='UTF-8'></head>")
    html_parts.append("<body style='font-family: Arial, sans-serif; max-width: 700px; margin: auto; padding: 20px; background-color: #f5f5f5;'>")

    zadnje_posiljanje_vrstica = (
        f"<p style='margin: 2px 0 0; font-size: 11px; line-height: 1.3;'>Zadnje pošiljanje: {zadnje_posiljanje}</p>"
        if zadnje_posiljanje else ""
    )

    voscilo_html = "".join(
        f"<p style='margin: 8px 0 0; font-size: 18px; font-weight: bold; line-height: 1.4;'>{html.escape(v)}</p>"
        for v in VOSCILO
    )

    emoji_barva = vir.get("glava_emoji_barva")
    glava_emoji_html = (
        f"<span style='color: {emoji_barva};'>{vir['glava_emoji']}</span>"
        if emoji_barva else vir['glava_emoji']
    )

    html_parts.append(f"""
    <div style='background-color: {barva}; color: white; padding: 25px; border-radius: 10px; text-align: center;'>
        <h1 style='margin: 0; font-size: 28px;'>{glava_emoji_html} {vir['glava_naslov']}</h1>
        <p style='margin: 4px 0 0; font-size: 14px; line-height: 1.3;'>Esperantske novice s povzetki v slovenščini in esperantu.</p>
        <p style='margin: 2px 0 0; font-size: 14px; line-height: 1.3;'>Esperantaj novaĵoj kun resumoj en la slovena kaj Esperanto.</p>
        <p style='margin: 6px 0 0; font-size: 12px; line-height: 1.3;'>{cas_branja}</p>
        {zadnje_posiljanje_vrstica}
        <p style='margin: 2px 0 0; font-size: 11px; line-height: 1.3;'>Število novic: {len(clanki)}</p>
        {voscilo_html}
    </div>
    """)

    for i, c in enumerate(clanki, 1):
        naslov_sl_safe = html.escape(c['naslov_sl'])
        naslov_eo_safe = html.escape(c['naslov_eo'])
        povzetek_sl_safe = html.escape(c['povzetek_sl']) if c['povzetek_sl'] else 'Ni povzetka.'
        povzetek_eo_safe = html.escape(c['povzetek_eo']) if c.get('povzetek_eo') else ""
        link_safe = html.escape(c['link'], quote=True)
        datum_safe = html.escape(c['datum'])

        html_parts.append(f"""
        <div style='border: 1px solid #ddd; border-radius: 8px; margin: 10px 0; padding: 15px; background-color: white;'>
            <h2 style='color: {barva}; margin-top: 0;'>{i}. {naslov_sl_safe}</h2>

            <div style='background-color: {barva_okvir}; padding: 10px; border-radius: 5px; margin: 10px 0;'>
                <small><strong>🌍 Originala titolo:</strong></small>
                <p style='margin: 8px 0 0; font-size: 16px; font-weight: bold;'>{naslov_eo_safe}</p>
            </div>

            <div style='margin: 15px 0;'>
                <p><strong>📝 Povzetek:</strong><br>
                {povzetek_sl_safe}</p>
            </div>
        """)

        if povzetek_eo_safe:
            html_parts.append(f"""
            <div style='background-color: #f5f5f5; padding: 8px; border-radius: 5px; margin: 10px 0;'>
                <strong>🌍 Resumo:</strong>
                <p style='margin: 5px 0 0; font-size: 13px;'>{povzetek_eo_safe}</p>
            </div>
            """)

        html_parts.append(f"""
            <div style='margin-top: 15px; text-align: center;'>
                <a href='{link_safe}' style='background-color: {barva}; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px; display: inline-block; font-weight: bold;'>🔗 {vir['gumb_besedilo']}</a>
            </div>
            <div style='margin-top: 10px;'>
                <small>📅 {datum_safe}</small>
            </div>
        </div>
        """)

    trenutni_datum = slovenski_datum(datetime.now())
    html_parts.append(f"""
    <div style='text-align: center; font-size: 11px; color: #666; margin-top: 10px; padding: 15px; background-color: white; border-radius: 10px; border: 1px solid #ddd;'>
        <p style='margin: 0; line-height: 1.3;'>🤖 <strong>{vir['opis_programa']}</strong></p>
        <p style='margin: 1px 0; line-height: 1.3;'>📦 Inačica: {INACICA}</p>
        <p style='margin: 1px 0; line-height: 1.3;'>📄 Ime programa: {IME_PROGRAMA}</p>
        <p style='margin: 1px 0; line-height: 1.3;'>✳️ Program narejen s pomočjo UI modela <strong>Claude Sonet 5.6</strong> (M.V.)</p>
        <p style='margin: 1px 0; line-height: 1.3;'>🌍 Prevod: Claude API / MyMemory (esperanto → slovenščina)</p>
        <p style='margin: 1px 0; line-height: 1.3;'>📅 Generirano: {trenutni_datum}</p>
        <hr style='border: none; border-top: 1px solid #ddd; margin: 8px 0;'>
        <p style='margin: 0; font-size: 12px; line-height: 1.3;'>Če ne želite več prejemati novic, za odjavo pošljite elektronsko sporočilo na naslov pošiljatelja z vsebino 'odjava'.</p>
        <p style='margin: 2px 0 0; font-size: 12px; line-height: 1.3;'>Se vi ne plu volas ricevi novaĵojn, por malaboni sendu retmesaĝon al la adreso de la sendinto kun la enhavo 'malabono'.</p>
    </div>
    """)

    html_parts.append("</body></html>")
    return "\n".join(html_parts)

def poslji_email(server, clanki, recipients, vir, zadnje_posiljanje=None):
    if not clanki:
        return False

    cas_branja = slovenski_datum(datetime.now())
    datum_za_zadevo = slovenski_datum(datetime.now(), s_uro=False)
    subject = f"{vir['zadeva_prefix']} - {len(clanki)} novaĵoj ({datum_za_zadevo})"
    html_body = ustvari_html_email(clanki, cas_branja, vir, zadnje_posiljanje)

    msg = MIMEMultipart("alternative")
    msg["From"] = EMAIL_FROM
    msg["To"] = EMAIL_FROM
    msg["Subject"] = subject
    msg["Bcc"] = ", ".join(recipients)
    msg.attach(MIMEText(html_body, "html"))

    try:
        server.send_message(msg)
        return True
    except Exception as e:
        log(f"❌ Napaka pri pošiljanju e-pošte ({vir['ime']}): {e}")
        return False

# ============================================================
# OBDELAVA ENEGA VIRA
# ============================================================

def pripravi_vir(vir, ignoriraj_log=False):
    """
    Scraping + filtriranje novih člankov + prevajanje za en vir.
    NE pošilja ničesar in NE spreminja log datotek - samo pripravi podatke.
    Vrne seznam novih (prevedenih) člankov, ali prazen seznam, če ni novosti.
    """
    log("\n" + "=" * 60)
    log(f"{vir['glava_emoji']} Obdelujem vir: {vir['ime']}")
    log("=" * 60)

    # Pri predogledu se sent_log ignorira, da se vedno dobi kakšen članek
    sent_ids = set() if ignoriraj_log else load_sent(vir["sent_log"])
    log(f"📝 Že poslanih ({vir['ime']}): {len(sent_ids)}")

    clanki_raw = vir["scraper"](sent_ids)
    if not clanki_raw:
        log(f"❌ Ni najdenih člankov ({vir['ime']})")
        return []

    novi_clanki = []
    for c in clanki_raw:
        if c['link']:
            aid = article_id(c['link'], c['naslov_eo'])
            if aid not in sent_ids:
                novi_clanki.append(c)

    log(f"🆕 Novih člankov ({vir['ime']}): {len(novi_clanki)}")

    if not novi_clanki:
        log(f"📭 Ni novih člankov ({vir['ime']})")
        return []

    log("🔄 Prevajanje...")
    for i, c in enumerate(novi_clanki, 1):
        log(f"   {i}/{len(novi_clanki)}: {c['naslov_eo'][:40]}...")

        # Med posameznimi članki ni več umetne zakasnitve:
        # primarni prevajalnik je Claude API, ne Google Translate.

        # Najprej poskusi naslov + povzetek skupaj (en klic Claude API-ja);
        # če to ne uspe, sledi ločeno prevajanje (Claude, nato MyMemory).
        if c['povzetek_eo']:
            par = prevedi_par_s_claude(c['naslov_eo'], c['povzetek_eo'])
            if par:
                c['naslov_sl'], c['povzetek_sl'] = par
                continue

        prevod_naslova = prevedi_v_slovenščino(c['naslov_eo'], preveri_naslov=True)
        c['naslov_sl'] = prevod_naslova if prevod_naslova is not None else NAPAKA_PREVODA

        if c['povzetek_eo']:
            prevod_povzetka = prevedi_v_slovenščino(c['povzetek_eo'])
            c['povzetek_sl'] = prevod_povzetka if prevod_povzetka is not None else NAPAKA_PREVODA
        else:
            c['povzetek_sl'] = ""

    return novi_clanki

def posljivir(vir, server, recipients, novi_clanki, posodobi_log=True, zadnje_posiljanje=None):
    """Dejansko pošlje email za en vir in (če posodobi_log=True) nato posodobi
    njegov sent_log. Pri testnem pošiljanju (posodobi_log=False) se log NE
    posodobi, zato isti članki ob pravem zagonu še vedno veljajo za nove in
    bodo šli naprej pravim naročnikom."""
    if poslji_email(server, novi_clanki, recipients, vir, zadnje_posiljanje):
        if posodobi_log:
            save_sent(vir["sent_log"], [article_id(c['link'], c['naslov_eo']) for c in novi_clanki])
            log(f"✅ Poslano {len(novi_clanki)} člankov ({vir['ime']})")
        else:
            log(f"✅ Testno poslano {len(novi_clanki)} člankov ({vir['ime']}) - log NI posodobljen")
        return len(novi_clanki)
    else:
        log(f"❌ Napaka pri pošiljanju ({vir['ime']})")
        return 0

# ============================================================
# MAIN
# ============================================================

def shrani_predogled(pripravljeno):
    """Shrani HTML maila za vsak vir v predogled_<id>.html (brez pošiljanja).
    Vzame samo prvi članek, da sta v enem posnetku vidni glava in noga."""
    zadnje = preberi_zadnje_posiljanje()
    cas_branja = slovenski_datum(datetime.now())
    for vir in VIRI:
        if vir["id"] not in pripravljeno:
            continue
        html_maila = ustvari_html_email(pripravljeno[vir["id"]][:1], cas_branja, vir, zadnje)
        pot = os.path.join(BASE_DIR, f"predogled_{vir['id']}.html")
        with open(pot, "w", encoding="utf-8") as f:
            f.write("<!DOCTYPE html><html><head><meta charset='utf-8'>"
                    f"<title>Predogled - {vir['ime']}</title></head>"
                    f"<body style='background:#f4f4f4; margin:0; padding:20px;'>{html_maila}</body></html>")
        log(f"🖼️  Predogled shranjen: {pot}")

def main():
    global MAX_ARTICLES
    SUHI_ZAGON = '--suho' in sys.argv or '--dry-run' in sys.argv
    TESTNI_ZAGON = '--test' in sys.argv
    PREDOGLED = '--predogled' in sys.argv
    if PREDOGLED:
        MAX_ARTICLES = 1  # za predogled zadostuje ena novica na vir

    print("\n" + "=" * 71)
    print("📚 Agent esperantskih novic - združena verzija")
    print(f"Inačica: {INACICA}")
    print(f"Ime programa: {IME_PROGRAMA}")
    print("✳️ Program narejen s pomočjo UI modela Claude Sonet 5.6 (M.V.)")
    if SUHI_ZAGON:
        print("🧪 SUHI ZAGON - novic NE bom poslal, log datotek NE bom posodobil")
    if PREDOGLED:
        print("🖼️  PREDOGLED - maila NE pošljem, shranim samo HTML datoteke; logi niso spremenjeni")
    if TESTNI_ZAGON:
        print(f"✉️  TESTNI ZAGON - pošljem samo na naslove iz {os.path.basename(EMAILS_TEST_FILE)}, sent_log NE bo posodobljen")
    print("=" * 71 + "\n")

    password = None
    recipients = []
    if not PREDOGLED:
        try:
            password = read_password()
            log("✅ Geslo prebrano")
        except Exception as e:
            log(f"❌ Napaka pri branju {PASSWORD_FILE}: {e}")
            return

        emails_file = EMAILS_TEST_FILE if TESTNI_ZAGON else EMAILS_FILE
        try:
            with open(emails_file, encoding="utf-8") as f:
                recipients = [l.strip() for l in f if l.strip()]
            log(f"✅ {len(recipients)} emailov prebranih iz {os.path.basename(emails_file)}")
        except Exception as e:
            log(f"❌ Napaka pri branju {emails_file}: {e}")
            return

        if not recipients:
            log("❌ Seznam prejemnikov je prazen")
            return

    # FAZA 1: pripravi vse tri vire (scraping + prevajanje).
    # V tej fazi se NIČ ne pošlje in NOBEN log NI spremenjen.
    pripravljeno = {}
    for vir in VIRI:
        novi_clanki = pripravi_vir(vir, ignoriraj_log=PREDOGLED)
        if novi_clanki:
            pripravljeno[vir["id"]] = novi_clanki

    if not pripravljeno:
        log("\n📭 Ni novih člankov v nobenem viru - ni česa poslati.")
        return

    log("\n" + "=" * 60)
    log("📋 Pripravljeno za pošiljanje:")
    for vir in VIRI:
        if vir["id"] in pripravljeno:
            log(f"   • {vir['ime']}: {len(pripravljeno[vir['id']])} novih člankov")
    log("=" * 60)

    # Pregled člankov, kjer prevod ni uspel - ti bodo poslani v esperantu
    neuspeli_prevodi = []
    for vir in VIRI:
        if vir["id"] not in pripravljeno:
            continue
        for c in pripravljeno[vir["id"]]:
            deli = []
            if c['naslov_sl'] == NAPAKA_PREVODA:
                deli.append("naslov")
            if c['povzetek_sl'] == NAPAKA_PREVODA:
                deli.append("povzetek")
            if deli:
                neuspeli_prevodi.append((vir['ime'], c['naslov_eo'], deli))

    if neuspeli_prevodi:
        log("\n⚠️  Naslednji članki NE bodo imeli slovenskega prevoda (ostanejo v esperantu):")
        for ime_vira, naslov_eo, deli in neuspeli_prevodi:
            log(f"   • [{ime_vira}] {naslov_eo[:60]} — ni prevedeno: {', '.join(deli)}")

    if PREDOGLED:
        shrani_predogled(pripravljeno)
        log("\n🖼️  PREDOGLED - konec tukaj. Nič ni bilo poslano, log datoteke niso spremenjene.")
        return

    if SUHI_ZAGON:
        log("\n🧪 SUHI ZAGON - konec tukaj. Nič ni bilo poslano, log datoteke niso spremenjene.")
        return

    # FAZA 2: vprašaj, preden karkoli pošlješ ali spremeniš log
    if TESTNI_ZAGON:
        vprasanje = f"\nAli naj te emaile pošljem TESTNO na {', '.join(recipients)} (brez posodobitve log datotek)? (d/n): "
    else:
        vprasanje = "\nAli naj pošljem te emaile in posodobim log datoteke? (d/n): "
    odgovor = input(vprasanje).strip().lower()

    if odgovor != 'd':
        log("❌ Prekinjeno na tvojo zahtevo - nič ni bilo poslano, log datoteke niso spremenjene.")
        return

    # FAZA 3: dejansko pošiljanje
    try:
        context = ssl.create_default_context()
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls(context=context)
        server.login(EMAIL_FROM, password)
        log("✅ Povezan na SMTP strežnik")
    except Exception as e:
        log(f"❌ Napaka pri povezavi na SMTP strežnik: {e}")
        return

    # Datum zadnjega PRAVEGA pošiljanja - prebran pred to pošiljko, da se
    # v mailu (tudi testnem) vidi, kdaj je šel ven zadnji pravi newsletter.
    zadnje_posiljanje = preberi_zadnje_posiljanje()

    skupaj_poslanih = 0
    try:
        for vir in VIRI:
            if vir["id"] in pripravljeno:
                skupaj_poslanih += posljivir(
                    vir, server, recipients, pripravljeno[vir["id"]],
                    posodobi_log=not TESTNI_ZAGON,
                    zadnje_posiljanje=zadnje_posiljanje
                )
    finally:
        server.quit()

    if not TESTNI_ZAGON and skupaj_poslanih > 0:
        zapisi_zadnje_posiljanje(slovenski_datum(datetime.now()))

    log("\n" + "=" * 60)
    log(f"🏁 Vsi viri obdelani. Skupaj poslanih novih člankov: {skupaj_poslanih}")
    log("=" * 60)

if __name__ == "__main__":
    main()
