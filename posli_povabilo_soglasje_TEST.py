# posli_povabilo_soglasje.py
# Pošlje povabilo kandidatom, naj s klikom (mailto) potrdijo soglasje
# za prejemanje esperantskih novic (Libera Folio, Sezonoj.ru, UEA Facila).

import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import os
import html
from urllib.parse import quote
from datetime import datetime

# ============================================================
# NASTAVITVE
# ============================================================

EMAIL_FROM = "mario.ve3h@gmail.com"
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PASSWORD_FILE = os.path.join(BASE_DIR, "PASSWORD.txt")

# Ločena datoteka od emails.txt! Sem spadajo kandidati, ki jih šele
# vabiš k soglasju - emails.txt naj ostane rezerviran za potrjene
# prejemnike, ki jih bere agent_esperantske_novice.py.
KANDIDATI_FILE = os.path.join(BASE_DIR, "emails_t.txt")

BARVA_GLAVE = "#1a5276"

# ============================================================
# POMOŽNE FUNKCIJE
# ============================================================

def read_password():
    with open(PASSWORD_FILE, encoding="utf-8") as f:
        return f.read().strip()

def read_kandidati():
    with open(KANDIDATI_FILE, encoding="utf-8") as f:
        return [l.strip() for l in f if l.strip()]

def ustvari_mailto(prejemnik_email):
    """Sestavi mailto povezavo z vnaprej izpolnjenim sporočilom soglasja."""
    subject = "Potrjujem soglasje za prejemanje esperantskih novic"
    body = (
        "Potrjujem, da želim prejemati esperantske novice po elektronski pošti\n"
        "(Libera Folio, Sezonoj.ru, UEA Facila).\n"
        "\n"
        "Ime in priimek: \n"
        f"Elektronski naslov: {prejemnik_email}\n"
    )
    return f"mailto:{EMAIL_FROM}?subject={quote(subject)}&body={quote(body)}"

def ustvari_html_email(prejemnik_email):
    mailto_link = ustvari_mailto(prejemnik_email)
    prejemnik_safe = html.escape(prejemnik_email)
    datum = datetime.now().strftime("%d. %m. %Y")

    return f"""<!DOCTYPE html>
<html>
<head><meta charset='UTF-8'></head>
<body style='font-family: Arial, sans-serif; max-width: 600px; margin: auto; padding: 20px; background-color: #f5f5f5;'>

    <div style='background-color: {BARVA_GLAVE}; color: white; padding: 25px; border-radius: 10px; text-align: center;'>
        <h1 style='margin: 0; font-size: 24px;'>📚 Esperantske novice</h1>
        <p style='margin: 10px 0 0; font-size: 14px;'>Povabilo k prejemanju elektronskih novic</p>
        <p style='margin: 10px 0 0; font-size: 12px;'>{datum}</p>
    </div>

    <div style='background-color: white; padding: 20px; border-radius: 10px; margin-top: 20px; border: 1px solid #ddd;'>
        <p>Pozdravljeni,</p>
        <p>
            naredil sem program, ki bere esperantske novice iz treh spletnih virov:
        </p>
        <ul>
            <li>📰 <strong>Libera Folio</strong> (https://www.liberafolio.org/)</li>
            <li>🌾 <strong>Sezonoj.ru – La Ondo de Esperanto</strong> (https://sezonoj.ru/)</li>
            <li>📚 <strong>UEA Facila</strong> (https://uea.facila.org/)</li>
        </ul>
        
        <div style='background-color: #f0f7ff; border-left: 4px solid {BARVA_GLAVE}; padding: 15px; margin: 15px 0; border-radius: 5px;'>
            <h3 style='margin-top: 0; color: {BARVA_GLAVE};'>ℹ️ Kako deluje program?</h3>
            <p style='margin-bottom: 10px; font-size: 14px; line-height: 1.6;'>
                <strong>Program je namenjen samodejnemu preverjanju novic.</strong><br>Občasno preveri vse tri spletne strani 
                in poišče nove objave.
            </p>
            <p style='margin-bottom: 10px; font-size: 14px; line-height: 1.6;'>
                <strong>📬 Kaj to pomeni za vas?</strong><br>Ni vam treba vsak dan ročno preverjati, ali je kaj novega. 
                Program to stori namesto vas. Ko najde nove novice, vam jih samodejno pošlje na vaš elektronski naslov.
            </p>
            <p style='margin-bottom: 0; font-size: 14px; line-height: 1.6;'>
                <strong>🧠 Pametno beleženje:</strong><br>Program si zapomni, katere članke vam je že poslal, 
                zato boste obveščeni <strong>samo o novih objavah</strong> – brez podvajanja!
            </p>
        </div>

        <p>
            Program je prestal preizkusno obdobje, zato vas vabim, da s soglasjem potrdite
            prijavo na prejemanje obvestil o novostih na vseh treh navedenih spletnih straneh.
            Obvestila boste po elektronski pošti prejemali ločeno za vsak vir. Brez vaše
            privolitve vam takšne pošte praviloma ne smem pošiljati.
        </p>
        <p>
            Kliknite spodnji gumb. Odprlo se bo okno vaše elektronske pošte s pripravljenim
            sporočilom; dopišite svoje ime in ga preprosto pošljite.
        </p>

        <div style='text-align: center; margin: 25px 0;'>
            <a href='{mailto_link}' style='background-color: {BARVA_GLAVE}; color: white; padding: 12px 24px; text-decoration: none; border-radius: 5px; display: inline-block; font-weight: bold; font-size: 16px;'>
                ✅ Potrjujem, da želim prejemati novice
            </a>
        </div>

        <div style='background-color: #fff3cd; border: 1px solid #ffc107; padding: 15px; margin: 15px 0; border-radius: 5px;'>
            <p style='margin: 0; font-size: 13px;'>
                <strong>📧 Alternativni način potrditve:</strong> Če gumb ne deluje, 
                preprosto <strong>odgovorite na to elektronsko sporočilo</strong> z besedilom 
                <strong>"Potrjujem"</strong> in navedbo imena in priimka.
            </p>
        </div>

        <hr style='border: none; border-top: 1px solid #ddd; margin: 20px 0;'>

        <p style='font-size: 15px; color: #666;'>
            <strong>📌 Pomembno:</strong> Če ne kliknete ali ne pošljete potrditve, vas ne bom uvrstil na seznam
            prejemnikov. Vaš elektronski naslov bom uporabljal izključno za pošiljanje teh
            novic in ga ne bom delil s tretjimi osebami.
        </p>

        <p style='font-size: 15px; color: #666;'>
            <strong>❌ Odjava:</strong> V primeru naknadne želje po preklicu prijave preprosto odgovorite na
            katero koli prejeto elektronsko sporočilo z besedo "Preklic".
        </p>
    </div>

    <div style='text-align: center; font-size: 11px; color: #999; margin-top: 20px;'>
        <p>Poslano na: {prejemnik_safe}</p>
        <p style='margin-top: 5px;'>🤖 Program narejen s pomočjo UI modela Claude Sonnet 5 (M.V.)</p>
    </div>

</body>
</html>"""

# ============================================================
# POŠILJANJE
# ============================================================

def poslji_povabila(kandidati, password):
    context = ssl.create_default_context()
    poslanih = 0

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls(context=context)
        server.login(EMAIL_FROM, password)

        for prejemnik in kandidati:
            try:
                msg = MIMEMultipart("alternative")
                msg["From"] = EMAIL_FROM
                msg["To"] = prejemnik
                msg["Subject"] = "📚 Povabilo: soglasje za prejemanje esperantskih novic"
                
                html_body = ustvari_html_email(prejemnik)
                msg.attach(MIMEText(html_body, "html"))
                
                server.send_message(msg)
                print(f"✅ Poslano: {prejemnik}")
                poslanih += 1
            except Exception as e:
                print(f"❌ Napaka pri pošiljanju na {prejemnik}: {e}")

    return poslanih

# ============================================================
# MAIN
# ============================================================

def main():
    print("\n" + "=" * 60)
    print("📚 Povabilo k soglasju za esperantske novice")
    print("=" * 60 + "\n")

    try:
        password = read_password()
        print("✅ Geslo prebrano")
    except Exception as e:
        print(f"❌ Napaka pri branju {PASSWORD_FILE}: {e}")
        return

    try:
        kandidati = read_kandidati()
        print(f"✅ {len(kandidati)} kandidatov prebranih iz {KANDIDATI_FILE}")
    except Exception as e:
        print(f"❌ Napaka pri branju {KANDIDATI_FILE}: {e}")
        return

    if not kandidati:
        print("❌ Seznam kandidatov je prazen")
        return

    print("\n📧 Pošiljam povabila...")
    poslanih = poslji_povabila(kandidati, password)
    print(f"\n🏁 Končano – poslanih {poslanih}/{len(kandidati)} povabil")

if __name__ == "__main__":
    main()