#!/usr/bin/env python3
"""
Lee el codigo de verificacion de 4 digitos que AliExpress envia al correo
con el que se esta registrando la cuenta.

Los mensajes llegan a una cuenta de Gmail (por alias base+etiqueta@gmail.com,
o porque el correo original reenvia alli). Este script entra por IMAP a esa
cuenta y busca el mensaje mas reciente dirigido al correo registrado.

Configuracion (elige una):
  1. En .env:
       GMAIL_CUENTA=cuenta@gmail.com
       GMAIL_APP_PASSWORD=claveDeAplicacionDe16Letras
  2. En gmail_cuentas.txt, una cuenta por linea:
       cuenta1@gmail.com:clave1
       cuenta2@gmail.com:clave2

La clave es una "contraseña de aplicacion" de Google (no la contraseña
normal): myaccount.google.com/apppasswords, requiere verificacion en 2 pasos.

Uso:
  python -I leer_codigo.py <correoRegistrado> [segundosDeEspera] [nuevos]

  nuevos : solo valen los correos que entren al buzon DESPUES de arrancar
           (lo usa auto_registro.py, que arranca este script en paralelo con
           el paso del correo para tener ya el codigo cuando ese paso termina)

Imprime "CODIGO:1234" cuando lo encuentra (facil de parsear por otro script).
"""
import datetime
import email
import imaplib
import os
import re
import sys
import time
from email.header import decode_header
from email.utils import parsedate_to_datetime
from html import unescape

for _flujo in (sys.stdout, sys.stderr):
    try:
        _flujo.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, ".env")
CUENTAS_FILE = os.path.join(BASE_DIR, "gmail_cuentas.txt")

IMAP_HOST = "imap.gmail.com"
PALABRAS = ("código", "codigo", "code", "verificación", "verificacion",
            "verify", "otp", "验证")
MESES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
         "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# ---------------------------------------------------------------- utilidades
def cargar_env():
    datos = {}
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE, encoding="utf-8") as fh:
            for linea in fh:
                linea = linea.strip()
                if linea and not linea.startswith("#") and "=" in linea:
                    clave, valor = linea.split("=", 1)
                    datos[clave.strip()] = valor.strip()
    return datos


def resolver_cuenta(dest):
    """Devuelve (cuentaGmail, claveDeAplicacion) donde llega el correo."""
    entradas = {}
    if os.path.exists(CUENTAS_FILE):
        with open(CUENTAS_FILE, encoding="utf-8") as fh:
            for num, linea in enumerate(fh, 1):
                linea = linea.strip()
                if not linea or linea.startswith("#") or ":" not in linea:
                    if linea and not linea.startswith("#"):
                        print(f"  [aviso] gmail_cuentas.txt linea {num} ignorada")
                    continue
                k, v = linea.split(":", 1)
                entradas[k.strip().lower()] = v.strip()

    if dest.lower() in entradas:
        return dest.lower(), entradas[dest.lower()]
    if len(entradas) == 1:
        k, v = next(iter(entradas.items()))
        return k, v

    env = cargar_env()
    if env.get("GMAIL_CUENTA") and env.get("GMAIL_APP_PASSWORD"):
        return env["GMAIL_CUENTA"].lower(), env["GMAIL_APP_PASSWORD"]

    if entradas:
        sys.exit(f"[X] Hay varias cuentas en gmail_cuentas.txt y ninguna "
                 f"coincide con {dest}: {', '.join(sorted(entradas))}")
    sys.exit("[X] Sin credenciales: pon GMAIL_CUENTA y GMAIL_APP_PASSWORD en "
             ".env, o crea gmail_cuentas.txt (correo:claveDeAplicacion)")


def fecha_imap(fecha):
    # IMAP exige meses en ingles: %b depende del locale de Windows.
    return f"{fecha.day:02d}-{MESES[fecha.month - 1]}-{fecha.year}"


def decodificar(valor):
    trozos = []
    for texto, charset in decode_header(valor or ""):
        if isinstance(texto, bytes):
            trozos.append(texto.decode(charset or "utf-8", errors="replace"))
        else:
            trozos.append(texto)
    return "".join(trozos)


def texto_mensaje(msg):
    trozos = []
    for parte in msg.walk():
        tipo = parte.get_content_type()
        if tipo not in ("text/plain", "text/html"):
            continue
        carga = parte.get_payload(decode=True)
        if carga is None:
            continue
        texto = carga.decode(parte.get_content_charset() or "utf-8",
                             errors="replace")
        if tipo == "text/html":
            texto = unescape(re.sub(r"<[^>]+>", " ", texto))
        trozos.append(texto)
    return "\n".join(trozos)


def extraer_codigo(texto):
    """Prioriza los 4 digitos que aparecen cerca de la palabra 'codigo'."""
    candidatos = []
    for m in re.finditer(r"(?<!\d)(\d{4})(?!\d)", texto):
        contexto = texto[max(0, m.start() - 40):m.end() + 40].lower()
        peso = 1 if any(p in contexto for p in PALABRAS) else 0
        candidatos.append((peso, m.start(), m.group(1)))
    if not candidatos:
        return None
    candidatos.sort(key=lambda t: (-t[0], t[1]))
    return candidatos[0][2]


# ------------------------------------------------------------------- busqueda
# El codigo va en el asunto ("1234 Tu codigo de verificacion de AliExpress"):
# se leen SOLO las cabeceras, que pesan bytes; el cuerpo se descarga unicamente
# si el asunto no trae el codigo.
CABECERAS = "(BODY.PEEK[HEADER.FIELDS (SUBJECT DATE FROM)])"
MAX_CANDIDATOS = 25


def uids_candidatos(conexion, dest, desde):
    """UIDs (texto) de los mensajes de las ultimas horas para dest."""
    for consulta in (f'(SINCE {desde} TO "{dest}")',
                     f'(SINCE {desde} FROM "aliexpress")'):
        tipo, datos = conexion.uid("search", None, consulta)
        if tipo == "OK" and datos and datos[0]:
            return [u.decode() for u in datos[0].split()]
    return []


def leer_mensaje(conexion, uid):
    """Devuelve (fecha, codigo, detalle) de un mensaje, o None si no se lee."""
    tipo, datos = conexion.uid("fetch", uid, CABECERAS)
    if tipo != "OK" or not datos or not isinstance(datos[0], tuple):
        return None
    cab = email.message_from_bytes(datos[0][1])
    try:
        fecha = parsedate_to_datetime(cab.get("Date")).timestamp()
    except Exception:
        fecha = 0
    asunto = decodificar(cab.get("Subject"))
    codigo = extraer_codigo(asunto)
    if not codigo:
        # el asunto no trae el codigo: descargar el mensaje entero
        tipo, datos = conexion.uid("fetch", uid, "(BODY.PEEK[])")
        if tipo == "OK" and datos and isinstance(datos[0], tuple):
            codigo = extraer_codigo(texto_mensaje(email.message_from_bytes(datos[0][1])))
    detalle = (f"de {(cab.get('From') or '?').strip()} | asunto: {asunto[:60]} | "
               f"{datetime.datetime.fromtimestamp(fecha).strftime('%H:%M:%S')}")
    return fecha, codigo, detalle


def buscar_en_carpetas(conexion, carpetas, dest, desde, minimo_ts, excluidos=None):
    """Recorre las carpetas y devuelve el mensaje valido mas reciente.

    Resultado: (hallado, detalle) donde hallado es un dict con carpeta, uid,
    fecha, codigo y detalle; o (None, motivo) si no hay ninguno que valga.
    excluidos: conjunto de (carpeta, uid) de mensajes que ya estaban al arrancar.
    """
    mejor = None
    total = 0
    for carpeta in carpetas:
        tipo, _ = conexion.select(f'"{carpeta}"')
        if tipo != "OK":
            continue
        uids = uids_candidatos(conexion, dest, desde)
        if excluidos is not None:
            uids = [u for u in uids if (carpeta, u) not in excluidos]
        total += len(uids)
        # del mas nuevo al mas viejo: bastan los ultimos
        for uid in reversed(uids[-MAX_CANDIDATOS:]):
            leido = leer_mensaje(conexion, uid)
            if not leido:
                continue
            fecha, codigo, detalle = leido
            if fecha < minimo_ts:
                continue
            if mejor is None or fecha > mejor["fecha"]:
                mejor = {"carpeta": carpeta, "uid": uid, "fecha": fecha,
                         "codigo": codigo, "detalle": detalle}
    if mejor is None:
        return None, (f"{total} mensaje(s) para {dest} pero ninguno nuevo"
                      if total else "sin mensajes nuevos")
    return mejor, None


# ---------------------------------------------------------------------- main
def main():
    if len(sys.argv) < 2:
        sys.exit("Uso: python -I leer_codigo.py <correoRegistrado> "
                 "[segundosDeEspera] [nuevos]")
    dest = sys.argv[1].strip()
    espera = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 0
    # "nuevos": solo valen los correos que entren al buzon DESPUES de arrancar.
    solo_nuevos = len(sys.argv) > 3 and sys.argv[3].lower() == "nuevos"

    cuenta, clave = resolver_cuenta(dest)
    clave = clave.replace(" ", "")
    print(f"[1] Entrando por IMAP a {cuenta} (buscando correo para {dest})...")

    try:
        conexion = imaplib.IMAP4_SSL(IMAP_HOST)
    except Exception as exc:
        sys.exit(f"[X] No se pudo conectar a {IMAP_HOST}: {exc}")
    try:
        conexion.login(cuenta, clave)
    except imaplib.IMAP4.error as exc:
        sys.exit(f"[X] Login IMAP fallido para {cuenta}: {exc}\n"
                 "    Revisa la contraseña de aplicacion (16 letras, sin "
                 "espacios). Es distinta de la contraseña normal.")

    tipo, _ = conexion.select("INBOX")
    if tipo != "OK":
        sys.exit("[X] No se pudo abrir INBOX")

    # Los codigos de cuentas nuevas suelen caer en SPAM: localizar la carpeta
    # (Gmail la nombra "[Google Mail]/Spam" o "[Gmail]/Spam") y buscar en ambas.
    carpetas = ["INBOX"]
    tipo, lista = conexion.list()
    if tipo == "OK" and lista:
        for entrada in lista:
            nombre = entrada.decode(errors="replace")
            if re.search(r'Spam|Junk|no deseado', nombre, re.IGNORECASE):
                # extraer el nombre citado al final: (\\"[^"]+\\")
                m = re.search(r'"((?:[^"\\\\]|\\\\.)*)"\s*$', nombre)
                if m:
                    carpetas.append(m.group(1))
    carpetas = list(dict.fromkeys(carpetas))
    print(f"    carpetas escaneadas: {carpetas}")

    desde = fecha_imap(datetime.date.today() - datetime.timedelta(days=1))
    excluidos = None
    if solo_nuevos:
        # Lo que evita confundir con codigos de intentos anteriores es el
        # conjunto de mensajes que YA estaban al arrancar; la fecha puede ser
        # laxa para tolerar relojes y retrasos de entrega.
        minimo_ts = time.time() - 600
        excluidos = set()
        for carpeta in carpetas:
            if conexion.select(f'"{carpeta}"')[0] == "OK":
                excluidos.update((carpeta, u) for u in uids_candidatos(conexion, dest, desde))
        print(f"    mensajes ya en el buzon al arrancar (se ignoran): {len(excluidos)}")
    else:
        # Solo valen mensajes llegados ya iniciada esta ejecucion (menos margen),
        # para no reutilizar un codigo de un registro anterior.
        minimo_ts = time.time() - 120
    plazo = time.time() + espera

    def buscar():
        try:
            return buscar_en_carpetas(conexion, carpetas, dest, desde, minimo_ts, excluidos)
        except (imaplib.IMAP4.error, OSError) as exc:
            return None, f"error de buzon: {exc}"

    try:
        while True:
            hallado, detalle = buscar()
            if hallado and hallado["codigo"]:
                if solo_nuevos:
                    # Por si Continuar se pulso dos veces y entra un 2o codigo:
                    # quedarse con el mas reciente.
                    time.sleep(2)
                    otro, _ = buscar()
                    if otro and otro["codigo"] and otro["fecha"] > hallado["fecha"]:
                        hallado = otro
                print(f"[2] Encontrado en '{hallado['carpeta']}' -> {hallado['detalle']}")
                print(f"CODIGO:{hallado['codigo']}")
                return 0
            if time.time() >= plazo:
                sys.exit(f"[X] Sin codigo para {dest} tras {espera or 0}s "
                         f"({detalle}). Si acaba de pulsarse Continuar, "
                         "espera unos segundos y reintenta con mas espera.")
            if not solo_nuevos:
                print(f"    ...esperando ({detalle})")
            time.sleep(1)
    finally:
        try:
            conexion.logout()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
