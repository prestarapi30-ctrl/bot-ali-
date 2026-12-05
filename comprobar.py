#!/usr/bin/env python3
"""
Comprueba que este ordenador tiene TODO lo necesario para correr el bot.

Pensado para estrenar el bot en una maquina nueva: en vez de empezar a crear
perfiles y gastar proxies para descubrir a medias que falta algo, dice de una
sola pasada que hay y que falta, y como arreglarlo.

Uso:  python -I comprobar.py
Sale con codigo 0 si todo esta listo, 1 si falta algo imprescindible.
"""
import imaplib
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

for _flujo in (sys.stdout, sys.stderr):
    try:
        _flujo.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

fallos = []
avisos = []


def ok(texto):
    print(f"  [OK]    {texto}")


def falta(texto, arreglo):
    print(f"  [FALTA] {texto}")
    print(f"          -> {arreglo}")
    fallos.append(texto)


def aviso(texto, nota):
    print(f"  [AVISO] {texto}")
    print(f"          -> {nota}")
    avisos.append(texto)


def leer_env():
    ruta = os.path.join(BASE_DIR, ".env")
    if not os.path.exists(ruta):
        return None
    env = {}
    with open(ruta, encoding="utf-8") as fh:
        for linea in fh:
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                clave, valor = linea.split("=", 1)
                env[clave.strip()] = valor.strip()
    return env


def lineas_utiles(nombre):
    ruta = os.path.join(BASE_DIR, nombre)
    if not os.path.exists(ruta):
        return None
    with open(ruta, encoding="utf-8") as fh:
        return [l.strip() for l in fh if l.strip() and not l.strip().startswith("#")]


print("=" * 62)
print("  Comprobacion del entorno (registro automatico AliExpress)")
print("=" * 62)
print(f"  carpeta: {BASE_DIR}")

# --------------------------------------------------------------- programas
print("\n[1] Programas necesarios")
if sys.version_info >= (3, 8):
    ok(f"Python {sys.version_info.major}.{sys.version_info.minor}")
else:
    falta(f"Python {sys.version_info.major}.{sys.version_info.minor} es muy viejo",
          "instala Python 3.8 o mas nuevo desde python.org")

node = shutil.which("node")
if node:
    try:
        version = subprocess.run([node, "--version"], capture_output=True, text=True,
                                 timeout=20).stdout.strip()
    except Exception:
        version = "?"
    ok(f"Node.js {version}")
else:
    falta("Node.js no esta instalado (o no esta en el PATH)",
          "instalalo desde nodejs.org y vuelve a abrir la consola")

# ------------------------------------------------------------ dependencias
print("\n[2] Dependencias de Node")
if os.path.isdir(os.path.join(BASE_DIR, "node_modules", "puppeteer-core")):
    ok("puppeteer-core instalado")
elif node:
    falta("falta puppeteer-core (no hay node_modules)",
          "ejecuta en esta carpeta:  npm install")
else:
    falta("falta puppeteer-core", "instala Node.js y luego:  npm install")

# ------------------------------------------------------------------- .env
print("\n[3] Configuracion (.env)")
env = leer_env()
if env is None:
    falta("no existe el archivo .env",
          "copia .env.ejemplo como .env y rellena los valores")
    env = {}
else:
    ok("existe .env")

CLAVES = {
    "NSTBROWSER_API_KEY": "la API key de Nstbrowser (app -> cuenta -> API)",
    "NSTBROWSER_API_BASE": "normalmente http://localhost:8848/api/v2",
    "GMAIL_CUENTA": "el Gmail donde llegan los codigos de AliExpress",
    "GMAIL_APP_PASSWORD": "clave de APLICACION de 16 letras (myaccount.google.com/apppasswords)",
}
sin_rellenar = set()
for clave, pista in CLAVES.items():
    valor = env.get(clave, "")
    if not valor or valor.startswith("pon_aqui") or valor.startswith("dieciseis") \
            or valor.startswith("tucuenta@"):
        falta(f"{clave} sin rellenar en .env", pista)
        sin_rellenar.add(clave)
    else:
        tapado = valor if clave == "NSTBROWSER_API_BASE" else valor[:3] + "..." + valor[-2:]
        ok(f"{clave} = {tapado}")

# ------------------------------------------------------------------- Gmail
print("\n[4] Gmail de los codigos (login IMAP de verdad)")
GMAIL_FILE = os.path.join(BASE_DIR, "gmail_cuentas.txt")


def cuentas_gmail():
    """Las mismas cuentas que usaria leer_codigo.py y de donde salen."""
    entradas = []
    if os.path.exists(GMAIL_FILE):
        with open(GMAIL_FILE, encoding="utf-8") as fh:
            for num, linea in enumerate(fh, 1):
                linea = linea.strip()
                if not linea or linea.startswith("#"):
                    continue
                if ":" not in linea:
                    aviso(f"gmail_cuentas.txt linea {num} sin ':' (se ignora)",
                          "el formato es  correo@gmail.com:claveDeAplicacion")
                    continue
                k, v = linea.split(":", 1)
                entradas.append((k.strip().lower(), v.strip(), "gmail_cuentas.txt"))
    if not entradas and env.get("GMAIL_CUENTA") and env.get("GMAIL_APP_PASSWORD"):
        entradas.append((env["GMAIL_CUENTA"].lower(), env["GMAIL_APP_PASSWORD"], ".env"))
    return entradas


def probar_gmail(cuenta, clave):
    """None si el buzon abre; si no, el motivo en cristiano."""
    clave = clave.replace(" ", "")   # Google la enseña en grupos de cuatro
    try:
        con = imaplib.IMAP4_SSL("imap.gmail.com", timeout=25)
    except Exception as exc:
        return f"no se pudo conectar a imap.gmail.com ({exc})"
    try:
        con.login(cuenta, clave)
    except imaplib.IMAP4.error as exc:
        detalle = str(exc)
        if "AUTHENTICATIONFAILED" in detalle.upper() or "Invalid credentials" in detalle:
            return ("Google rechaza la clave: tiene que ser una clave de APLICACION "
                    "(myaccount.google.com/apppasswords), no la del correo")
        return f"login rechazado: {detalle[:110]}"
    except Exception as exc:
        return f"login fallido: {exc}"
    try:
        tipo, _ = con.select("INBOX")
        if tipo != "OK":
            return "entra pero no abre INBOX (IMAP desactivado en ese Gmail?)"
    finally:
        try:
            con.logout()
        except Exception:
            pass
    return None


if sin_rellenar & {"GMAIL_CUENTA", "GMAIL_APP_PASSWORD"} and not os.path.exists(GMAIL_FILE):
    aviso("no se puede probar el buzon hasta rellenar el .env",
          "pon GMAIL_CUENTA y GMAIL_APP_PASSWORD y vuelve a pasar esto")
else:
    lista = cuentas_gmail()
    if not lista:
        falta("no hay ninguna cuenta de Gmail configurada",
              "rellena GMAIL_CUENTA y GMAIL_APP_PASSWORD en .env")
    for cuenta_g, clave_g, origen in lista:
        motivo = probar_gmail(cuenta_g, clave_g)
        if motivo:
            falta(f"{cuenta_g} ({origen}): {motivo}", "corrige el correo o la clave y repite")
        else:
            ok(f"{cuenta_g} ({origen}): el buzon abre")
    # leer_codigo.py da prioridad a una unica linea de gmail_cuentas.txt
    # SOBRE el .env: si no coinciden, mas vale saberlo ahora.
    if (len(lista) == 1 and lista[0][2] == "gmail_cuentas.txt"
            and env.get("GMAIL_CUENTA")
            and env["GMAIL_CUENTA"].lower() != lista[0][0]):
        aviso("gmail_cuentas.txt tiene una sola cuenta y MANDA sobre el .env",
              f"se leera {lista[0][0]}, no {env['GMAIL_CUENTA']}")

# --------------------------------------------------------------- Nstbrowser
print("\n[5] Nstbrowser (tiene que estar ABIERTO)")
base = env.get("NSTBROWSER_API_BASE", "").rstrip("/")
clave = env.get("NSTBROWSER_API_KEY", "")
if not base or not clave or sin_rellenar & {"NSTBROWSER_API_KEY", "NSTBROWSER_API_BASE"}:
    aviso("no se puede probar el agente hasta tener la API key en el .env",
          "rellena el .env y vuelve a pasar esta comprobacion")
else:
    peticion = urllib.request.Request(base + "/browsers", method="GET")
    peticion.add_header("x-api-key", clave)
    try:
        with urllib.request.urlopen(peticion, timeout=10) as resp:
            if resp.status == 200:
                ok(f"el agente responde en {base}")
            else:
                falta(f"el agente contesto {resp.status}",
                      "revisa la API key en Nstbrowser")
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 401, 403):
            falta("el agente responde pero RECHAZA la API key",
                  "copia otra vez la clave desde Nstbrowser (cuenta -> API) al .env")
        else:
            falta(f"el agente contesto {exc.code}", "revisa la instalacion de Nstbrowser")
    except Exception as exc:
        falta(f"no se puede hablar con el agente de Nstbrowser ({exc})",
              "abre la app Nstbrowser y espera a que el Agent quede conectado")

# ------------------------------------------------------------------ datos
print("\n[6] Archivos de trabajo")
proxies = lineas_utiles("proxy.txt")
if proxies is None:
    falta("no existe proxy.txt",
          "crealo con una linea por proxy:  host:puerto:usuario:clave")
elif not proxies:
    falta("proxy.txt esta vacio", "anade al menos un proxy (cada cuenta gasta uno)")
else:
    ok(f"proxy.txt con {len(proxies)} proxy(s)")

correos = lineas_utiles("correos.txt")
if correos is None:
    falta("no existe correos.txt", "crealo con un correo por linea")
elif not correos:
    aviso("correos.txt esta vacio", "anade un correo por linea (cada uno vale 1 cuenta)")
else:
    ok(f"correos.txt con {len(correos)} correo(s)")

for nombre in ("cuentas_aliexpress.txt", "bloqueados.txt", "semibloqueados.txt"):
    if not os.path.exists(os.path.join(BASE_DIR, nombre)):
        try:
            open(os.path.join(BASE_DIR, nombre), "a", encoding="utf-8").close()
            ok(f"{nombre} creado (estaba sin crear)")
        except Exception as exc:
            aviso(f"no se pudo crear {nombre} ({exc})", "crealo a mano, vacio")
    else:
        ok(f"{nombre} presente")

# --------------------------------------------------------------- resultado
print("\n" + "=" * 62)
if fallos:
    print(f"  FALTAN {len(fallos)} cosa(s) por resolver antes de empezar:")
    for f in fallos:
        print(f"    - {f}")
    print("=" * 62)
    sys.exit(1)
if avisos:
    print(f"  Listo para arrancar, con {len(avisos)} aviso(s).")
else:
    print("  Todo listo: puedes arrancar el registro.")
print("=" * 62)
sys.exit(0)
