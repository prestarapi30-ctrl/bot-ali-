#!/usr/bin/env python3
"""
Crea perfiles en Nstbrowser con:
  1. un proxy aleatorio tomado de proxy.txt (modo custom)
  2. verificacion previa del proxy (salida real a internet)
  3. fingerprint nuevo y aleatorio

Uso:  python crear_perfil.py [cantidad]
"""
import json
import os
import random
import re
import sys
import urllib.error
import urllib.request

for _flujo in (sys.stdout, sys.stderr):
    try:
        _flujo.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROXY_FILE = os.path.join(BASE_DIR, "proxy.txt")
ENV_FILE = os.path.join(BASE_DIR, ".env")

PLATFORM = "Windows"
KERNEL_MILESTONE_FALLBACK = "156"
GROUP_NAME = "Default"
CHECK_URL = "http://ip-api.com/json/"
CHECK_TIMEOUT = 25
MAX_INTENTOS = 8


# ---------------------------------------------------------------- utilidades
def cargar_env():
    datos = {}
    with open(ENV_FILE, encoding="utf-8") as fh:
        for linea in fh:
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                clave, valor = linea.split("=", 1)
                datos[clave.strip()] = valor.strip()
    faltan = [k for k in ("NSTBROWSER_API_KEY", "NSTBROWSER_API_BASE") if k not in datos]
    if faltan:
        sys.exit(f"Falta en .env: {', '.join(faltan)}")
    return datos


def cargar_proxies():
    """Lee proxy.txt en formato host:puerto:usuario:password (1 por linea)."""
    if not os.path.exists(PROXY_FILE):
        sys.exit(f"No encuentro {PROXY_FILE}")

    proxies = []
    with open(PROXY_FILE, encoding="utf-8") as fh:
        for num, linea in enumerate(fh, 1):
            linea = linea.strip()
            if not linea or linea.startswith("#"):
                continue
            partes = linea.split(":", 3)
            if len(partes) != 4:
                print(f"  [aviso] linea {num} ignorada, formato invalido")
                continue
            host, puerto, usuario, password = partes
            if not puerto.isdigit():
                print(f"  [aviso] linea {num} ignorada, puerto no numerico")
                continue
            proxies.append({
                "host": host,
                "port": int(puerto),
                "username": usuario,
                "password": password,
                "url": f"http://{usuario}:{password}@{host}:{puerto}",
                "etiqueta": f"{host}:{puerto}",
                "linea": linea,
            })

    if not proxies:
        sys.exit("proxy.txt no tiene ningun proxy valido")
    return proxies


def api(env, metodo, ruta, cuerpo=None):
    url = env["NSTBROWSER_API_BASE"].rstrip("/") + ruta
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(url, data=datos, method=metodo)
    req.add_header("x-api-key", env["NSTBROWSER_API_KEY"])
    if datos:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        detalle = exc.read().decode(errors="replace")[:300]
        raise RuntimeError(f"HTTP {exc.code} en {metodo} {ruta}: {detalle}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"No se pudo contactar con el agente de Nstbrowser ({exc.reason}). "
            "Comprueba que la app este abierta y el Agent conectado."
        ) from None


# ------------------------------------------------------------------- pasos
def verificar_proxy(proxy):
    """Sale a internet por el proxy y devuelve su geolocalizacion real."""
    handler = urllib.request.ProxyHandler({"http": proxy["url"], "https": proxy["url"]})
    opener = urllib.request.build_opener(handler)
    try:
        with opener.open(CHECK_URL, timeout=CHECK_TIMEOUT) as resp:
            info = json.loads(resp.read().decode())
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"

    if info.get("status") != "success":
        return None, info.get("message", "respuesta inesperada del verificador")

    return {
        "ip": info.get("query"),
        "pais": info.get("country"),
        "codigo": info.get("countryCode"),
        "ciudad": info.get("city"),
        "region": info.get("regionName"),
        "timezone": info.get("timezone"),
        "isp": info.get("isp"),
    }, None


def datos_cuenta(env):
    """Devuelve (siguiente nombre NST_####, kernelMilestone en uso).

    El numero NO sale del total de perfiles: si alguno se borra o falla al
    crearse queda un hueco y el total vuelve a dar un nombre ya usado. Se toma
    el mayor NST_#### entre los perfiles mas recientes, que es donde pueden
    darse las colisiones. La API no admite filtrar por nombre, asi que esta es
    la comprobacion mas barata posible (una sola peticion).
    """
    nombre = f"NST_{random.randint(100000, 999999)}"
    kernel = KERNEL_MILESTONE_FALLBACK
    try:
        resp = api(env, "GET", "/profiles?page=1&pageSize=100")
        data = resp.get("data") or {}
        docs = data.get("docs") or []

        usados = set()
        for doc in docs:
            match = re.fullmatch(r"NST_(\d+)", str(doc.get("name") or ""))
            if match:
                usados.add(int(match.group(1)))

        if usados:
            siguiente = max(usados) + 1
        else:
            total = data.get("totalDocs")
            siguiente = total + 1 if isinstance(total, int) else None

        if siguiente is not None:
            while siguiente in usados:
                siguiente += 1
            nombre = f"NST_{siguiente}"

        if docs and docs[0].get("kernelMilestone"):
            kernel = str(docs[0]["kernelMilestone"])
    except Exception:
        pass
    return nombre, kernel


def crear_perfil(env, nombre, kernel, proxy):
    """POST /profiles sin campo 'fingerprint' => Nstbrowser genera uno aleatorio."""
    cuerpo = {
        "name": nombre,
        "platform": PLATFORM,
        "kernelMilestone": kernel,
        "groupName": GROUP_NAME,
        "proxy": proxy["url"],
    }
    resp = api(env, "POST", "/profiles", cuerpo)
    if resp.get("err"):
        raise RuntimeError(resp.get("msg") or "la API devolvio error")
    return resp.get("data") or {}


# -------------------------------------------------------------------- main
def procesar_uno(env, proxies, indice, total):
    print(f"\n--- Perfil {indice}/{total} " + "-" * 44)

    disponibles = proxies[:]
    random.shuffle(disponibles)

    geo = None
    proxy = None
    # Cualquier pais vale: solo se exige que el proxy tenga salida real a
    # internet (la geo queda registrada en el log).
    for intento in range(1, MAX_INTENTOS + 1):
        candidato = disponibles[(intento - 1) % len(disponibles)]
        print(f"[1] Proxy elegido al azar : {candidato['etiqueta']}  (intento {intento})")
        print("[2] Verificando salida a internet por el proxy...")
        geo, error = verificar_proxy(candidato)
        if not geo:
            print(f"    FALLO: {error}")
            print("    Probando con otro proxy...")
            continue

        print(f"    OK -> IP {geo['ip']} | {geo['ciudad']}, {geo['region']}, {geo['pais']}"
              f" | {geo['timezone']}")
        print(f"       ISP: {geo['isp']}")

        proxy = candidato
        break

    if not geo:
        print(f"[X] Ningun proxy respondio tras {MAX_INTENTOS} intentos. Perfil NO creado.")
        return False

    nombre, kernel = datos_cuenta(env)
    print(f"[3] Creando perfil '{nombre}' (kernel {kernel}) con fingerprint nuevo y aleatorio...")

    try:
        data = crear_perfil(env, nombre, kernel, proxy)
    except RuntimeError as exc:
        print(f"[X] No se pudo crear: {exc}")
        return False

    print("[4] CREADO")
    print(f"       nombre        : {data.get('name', nombre)}")
    print(f"       profileId     : {data.get('profileId')}")
    print(f"       fingerprintId : {data.get('fingerprintId')}")
    print(f"       proxy         : {proxy['etiqueta']}  (custom)")
    # linea completa del proxy para que el orquestador pueda consumirla
    # (borrarla de proxy.txt) cuando la cuenta se cree o se bloquee.
    print(f"PROXY_USADO:{proxy['linea']}")
    return True


def main():
    cantidad = 1
    if len(sys.argv) > 1:
        if not sys.argv[1].isdigit() or int(sys.argv[1]) < 1:
            sys.exit("La cantidad debe ser un numero entero positivo")
        cantidad = int(sys.argv[1])

    env = cargar_env()
    proxies = cargar_proxies()
    print(f"Proxies cargados desde proxy.txt : {len(proxies)}")
    print(f"Perfiles a crear                 : {cantidad}")

    creados = sum(procesar_uno(env, proxies, i, cantidad) for i in range(1, cantidad + 1))

    print("\n" + "=" * 56)
    print(f"Resultado: {creados} creados, {cantidad - creados} fallidos")
    return 0 if creados == cantidad else 1


if __name__ == "__main__":
    sys.exit(main())
