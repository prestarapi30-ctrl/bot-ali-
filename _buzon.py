import datetime, email, imaplib, os, re, sys
from email.header import decode_header
from email.utils import parsedate_to_datetime

def decodificar(valor):
    trozos = []
    for texto, charset in decode_header(valor or ""):
        if isinstance(texto, bytes):
            trozos.append(texto.decode(charset or "utf-8", errors="replace"))
        else:
            trozos.append(texto)
    return "".join(trozos)

# El .env se busca JUNTO A ESTE ARCHIVO, no en el directorio desde el que
# lo lances: asi funciona lo llames desde donde lo llames.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

env = {}
for linea in open(os.path.join(BASE_DIR, ".env"), encoding="utf-8"):
    linea = linea.strip()
    if linea and not linea.startswith("#") and "=" in linea:
        k, v = linea.split("=", 1)
        env[k.strip()] = v.strip()

c = imaplib.IMAP4_SSL("imap.gmail.com")
c.login(env["GMAIL_CUENTA"], env["GMAIL_APP_PASSWORD"].replace(" ", ""))
c.select("INBOX")
# Fecha relativa: antes estaba clavada a un dia concreto y el script
# dejaba de servir al dia siguiente. IMAP exige el mes en ingles.
MESES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
         "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_d = datetime.date.today() - datetime.timedelta(days=2)
desde = f"{_d.day:02d}-{MESES[_d.month - 1]}-{_d.year}"
tipo, datos = c.uid("search", None, f'(SINCE {desde})')
for uid in reversed(datos[0].split()[-15:]):
    tipo, d = c.uid("fetch", uid.decode(), "(RFC822)")
    if tipo != "OK" or not isinstance(d[0], tuple):
        continue
    msg = email.message_from_bytes(d[0][1])
    try:
        fecha = parsedate_to_datetime(msg.get("Date")).strftime("%d-%b %H:%M:%S")
    except Exception:
        fecha = "?"
    para = (msg.get("To") or "")[:50]
    print(f"{fecha} | para: {para} | de: {msg.get('From','?')[:50]} | asunto: {decodificar(msg.get('Subject'))[:70]}")
c.logout()
