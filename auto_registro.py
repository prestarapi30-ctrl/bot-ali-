#!/usr/bin/env python3
"""
Orquestador del registro automatico de cuentas AliExpress.

Por cada cuenta intenta el flujo completo, SIN LIMITE de reintentos, hasta
obtener un veredicto DEFINITIVO:
  - CUENTA BLOQUEADA (RESULT:MAINTAIN) -> correo a bloqueados.txt,
    navegador cerrado y el PROXY USADO se borra de proxy.txt
  - CUENTA CREADA (RESULT:LOGIN) -> correo:contrasena:NST_xxxx en
    cuentas_aliexpress.txt, el navegador queda ABIERTO/logueado y el
    PROXY USADO tambien se borra de proxy.txt (queda consumido)

Los fallos transitorios (captcha sin resolver, codigo expirado, script
caido...) NO cuentan: se cierra el navegador y se reintenta con otro
perfil hasta tener bloqueada o creada.

Uso:
  python -I -u auto_registro.py [cuantasCuentas]   (por defecto 1)
"""
import os
import re
import subprocess
import sys
import time

for _flujo in (sys.stdout, sys.stderr):
    try:
        _flujo.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CORREOS_FILE = os.path.join(BASE_DIR, "correos.txt")
CUENTAS_FILE = os.path.join(BASE_DIR, "cuentas_aliexpress.txt")
BLOQUEADOS_FILE = os.path.join(BASE_DIR, "bloqueados.txt")
# Semi-bloqueadas: tras validar el codigo la pagina vuelve al inicio sin
# sesion y sin "maintenance". La cuenta existe pero pide verificacion por
# telefono, asi que el correo queda gastado: ni se reintenta ni sirve.
SEMIBLOQUEADOS_FILE = os.path.join(BASE_DIR, "semibloqueados.txt")
PROXY_FILE = os.path.join(BASE_DIR, "proxy.txt")


# ---------------------------------------------------------------- utilidades
def leer_lineas(ruta):
    if not os.path.exists(ruta):
        return []
    with open(ruta, encoding="utf-8") as fh:
        return [l.strip() for l in fh if l.strip() and not l.strip().startswith("#")]


def anadir_linea(ruta, linea):
    with open(ruta, "a", encoding="utf-8") as fh:
        fh.write(linea + "\n")


def borrar_linea(ruta, linea):
    """Elimina una linea exacta del archivo (p.ej. el proxy consumido)."""
    if not linea:
        return
    lineas = []
    with open(ruta, encoding="utf-8") as fh:
        lineas = [l.rstrip("\n") for l in fh]
    restantes = [l for l in lineas if l.strip() != linea.strip()]
    if len(restantes) != len(lineas):
        with open(ruta, "w", encoding="utf-8") as fh:
            fh.write("\n".join(restantes) + ("\n" if restantes else ""))
        print(f"    linea borrada de {os.path.basename(ruta)} ({len(restantes)} restantes)")


# --------------------------------------------------------- consola resumida
# La consola se llenaba con TODA la salida de cada paso. Ahora:
#   - lo normal     -> una linea corta por hito ("- proxy x", "- codigo 9649")
#   - los errores   -> enteros, literales, con las lineas de antes por contexto
#   - todo lo demas -> solo al archivo registro.log (no se pierde nada)
LOG_FILE = os.path.join(BASE_DIR, "registro.log")

# Un error se enseña SIEMPRE y SIN RECORTAR. Ojo con "error" suelto: hay
# correos como bromeo.error_4a@icloud.com que no son ningun fallo (de ahi los
# limites de palabra).
ERROR = re.compile(
    r"\[X\]|\[!\]|\bTraceback\b|^\s*at\s+\S+\s*\(|\bError:|\bERROR\b|\bexcepti"
    r"|\bno se pudo\b|\bno aparec|\bno encontr|\bno llego\b|\bfall[oó]\b|\bfallid"
    r"|\btimeout\b|\brechaz|\binv[aá]lid|\bexpirad|\bcaducad|\bdenied\b|\brefus"
    r"|ECONN|ETIMEDOUT|WinError",
    re.IGNORECASE,
)

# Lineas que SUENAN a fallo pero no lo son: se miran ANTES que ERROR. El valor
# es el texto corto que se enseña, o None para callarlas del todo. Se comparan
# como texto suelto (en minusculas), sin patrones.
BENIGNO = [
    ("ctrl+v fallo", None),            # cae al tecleado y sale igual de bien
    ("(aviso", None),
    ("el click no llego a registrarse", "el click no entro: se repite"),
    ("el modal se cerro solo", "el modal se cerro: se reabre en la ronda siguiente"),
    ("la pagina no llego al paso del codigo", "sin paso del codigo: otra ronda"),
    ("no llego a estar clicable", "Continuar no se llego a habilitar"),
    ("el campo email no aparecio", "sin campo Email en esta ronda"),
    ("ya no esta abierto", "el navegador se cerro: perfil y proxy nuevos"),
    ("estado:navegador_cerrado", None),
]

# Hitos: (patron, texto corto que se enseña). El primero que casa manda.
HITOS = [
    (r"^\[1\] Proxy elegido al azar\s*:\s*(\S+)", "proxy {0}"),
    (r"^OK -> IP (\S+) \| [^,]*,[^,]*,\s*([^|]+?)\s*\|", "salida {0} ({1})"),
    (r"^cargado:\s*\S+", "aliexpress cargado"),
    (r"^Listo: AliExpress abierto y sin sesion", "sin sesion previa"),
    (r"^ESTADO:YA_LOGUEADO", "el navegador YA estaba logueado"),
    (r"^\[1\] Correo elegido \([^)]*\):\s*(\S+)", "correo {0}"),
    (r"^\[3\] Ronda (\d+) de (\d+)", "ronda {0}/{1}"),
    (r"el modal ya esta(?:ba)? en la pagina", "el modal ya estaba abierto"),
    (r'pulsando "Registrarse"', "click en Registrarse"),
    (r"^campo encontrado", "formulario del correo abierto"),
    (r"^(?:tecleado|pegado con Ctrl\+V):", "correo escrito"),
    (r"el correo ya estaba escrito", "correo ya escrito"),
    (r'^click (\d+) con raton real en "Continuar"', "click {0} en Continuar"),
    (r'^click con raton real en "Continuar"', "click en Continuar"),
    (r"verificacion anti-bot", "CAPTCHA a la vista: RESUELVELO A MANO en el navegador"),
    (r"^captcha resuelto en (\d+)s", "captcha resuelto ({0}s)"),
    (r"sigo esperando el captcha \((\d+)s\)", "...captcha sin resolver ({0}s)"),
    (r"^ESTADO:CORREO_OK", "paso del codigo alcanzado"),
    (r"^\[2\] Encontrado en '([^']+)'", "codigo recibido en {0}"),
    (r"^CODIGO:(\d{4})", "codigo {0}"),
    (r"^\[4\] Tecleando el codigo", "codigo tecleado"),
    (r"la pagina (?:valido el codigo|envio) sola", "la pagina valido sola: sin click"),
    (r"hace falta el click", "hace falta pulsar el boton"),
    (r"^click con raton real", "click en el boton final"),
    (r"sin sesion y sin modal: confirmando", "sin sesion ni modal: confirmando..."),
    (r"cuenta SEMI-BLOQUEADA", "cuenta SEMI-BLOQUEADA: pide verificacion por telefono"),
    (r"pide un telefono para desbloquear", "la pagina pide telefono: cuenta SEMI-BLOQUEADA"),
    (r"^captura:\s*(\S+)", "captura {0}"),
]
HITOS = [(re.compile(pat, re.IGNORECASE), txt) for pat, txt in HITOS]


def registrar(texto):
    """Todo, literal, al archivo: la consola resume, el archivo no."""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%H:%M:%S')} {texto}\n")
    except Exception:
        pass


def resumir(linea, estado):
    """Enseña la linea resumida, entera (si es un error) o nada."""
    limpia = linea.strip()
    if not limpia:
        return
    # Los volcados de "mensajes visibles" son texto de promociones: fuera.
    if "mensajes visibles" in limpia.lower():
        estado["volcado"] = True
        return
    if estado.get("volcado"):
        if limpia.startswith("-"):
            return
        estado["volcado"] = False

    bajo = limpia.lower()
    # "1 creados, 0 fallidos" no es un fallo; con 1 o mas si lo es.
    if "creados," in bajo and "0 fallidos" in bajo:
        return
    for trozo, texto in BENIGNO:
        if trozo in bajo:
            if texto:
                print(f"      - {texto}")
                estado["recientes"] = []
            return

    if ERROR.search(limpia):
        # Contexto: las ultimas lineas calladas justo antes del error.
        for previa in estado.get("recientes", []):
            print(f"         (antes) {previa}")
        estado["recientes"] = []
        print(f"      !! {limpia}")
        return

    for patron, texto in HITOS:
        m = patron.search(limpia)
        if m:
            print(f"      - {texto.format(*m.groups())}")
            estado["recientes"] = []
            return

    # Callada: solo al archivo, pero guardada por si detras viene un error.
    recientes = estado.setdefault("recientes", [])
    recientes.append(limpia)
    del recientes[:-3]


def correr(cmd, timeout):
    """Ejecuta un paso resumiendo su salida en consola (los errores enteros) y
    devolviendo (codigo, salidaCompleta) para su analisis."""
    registrar(f"$ {' '.join(cmd)}")
    proc = subprocess.Popen(
        cmd, cwd=BASE_DIR,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )
    salida = []
    inicio = time.time()
    estado = {}

    import threading
    def _leer():
        for linea in proc.stdout:
            salida.append(linea)
            registrar(linea.rstrip())
            resumir(linea, estado)
    hilo = threading.Thread(target=_leer, daemon=True)
    hilo.start()

    restante = max(10, timeout - (time.time() - inicio))
    try:
        codigo = proc.wait(timeout=restante)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        codigo = proc.returncode if proc.returncode is not None else -9
        salida.append("[TIMEOUT del paso]\n")
        print(f"      !! [TIMEOUT: el paso paso de {timeout}s y se mato]")
        registrar("[TIMEOUT del paso]")
    hilo.join(timeout=5)

    # Si el paso fallo, el detalle COMPLETO de sus ultimas lineas.
    if codigo != 0:
        lineas = [l for l in "".join(salida).splitlines() if l.strip()]
        print(f"      !! FALLO del paso (codigo {codigo}). Ultimas {min(15, len(lineas))} lineas:")
        for l in lineas[-15:]:
            print(f"      !! {l}")
        print(f"         (log completo: {os.path.basename(LOG_FILE)})")
    return codigo, "".join(salida)


def cerrar_perfil(env, profile_id):
    import json
    import urllib.request
    url = env["NSTBROWSER_API_BASE"].rstrip("/") + f"/browsers/{profile_id}"
    req = urllib.request.Request(url, method="DELETE")
    req.add_header("x-api-key", env["NSTBROWSER_API_KEY"])
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            datos = json.loads(resp.read().decode())
            return not datos.get("err")
    except Exception as exc:
        print(f"    [aviso] no se pudo cerrar el perfil: {exc}")
        return False


def crear_perfil_nuevo():
    """Devuelve (profileId, nombreNST, proxyLinea) o (None, None, None)."""
    codigo, salida = correr(
        [sys.executable, "-I", os.path.join(BASE_DIR, "crear_perfil.py"), "1"],
        timeout=180,
    )
    m_id = re.search(r"profileId\s*:\s*([0-9a-f-]{36})", salida)
    m_nom = re.search(r"nombre\s*:\s*(NST_\d+)", salida)
    m_prx = re.search(r"PROXY_USADO:(.+)", salida)
    if codigo != 0 or not m_id:
        print(salida[-800:])
        return None, None, None
    nst = m_nom.group(1) if m_nom else None
    proxy_linea = m_prx.group(1).strip() if m_prx else None
    return m_id.group(1), nst, proxy_linea


def siguiente_correo():
    """Devuelve (indice, correo) del primer correo ni usado ni bloqueado."""
    usados = {l.split(":")[0].strip().lower() for l in leer_lineas(CUENTAS_FILE)}
    bloqueados = {l.split(":")[0].strip().lower() for l in leer_lineas(BLOQUEADOS_FILE)}
    bloqueados |= {l.split(":")[0].strip().lower() for l in leer_lineas(SEMIBLOQUEADOS_FILE)}
    correos = leer_lineas(CORREOS_FILE)
    for idx, correo in enumerate(correos):
        if correo.lower() in usados or correo.lower() in bloqueados:
            continue
        return idx, correo
    return None, None


def guardar_cuenta(correo, nst, salida_codigo):
    """Escribe correo:contrasena:NST en cuentas_aliexpress.txt."""
    m = re.search(r"CONTRASENA:(\S+)", salida_codigo)
    contrasena = m.group(1) if m else "SIN_PASSWORD"
    ident = nst or "NST_?"
    anadir_linea(CUENTAS_FILE, f"{correo}:{contrasena}:{ident}")
    print(f"    apuntada: {correo}:{contrasena}:{ident}")


def cargar_env():
    env = {}
    with open(os.path.join(BASE_DIR, ".env"), encoding="utf-8") as fh:
        for linea in fh:
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                k, v = linea.split("=", 1)
                env[k.strip()] = v.strip()
    return env


# ------------------------------------------------------------ flujo individual
def intentar_cuenta(env, idx, correo):
    """Un intento completo para un correo. Devuelve (veredicto, datos)."""
    print(f"\n[1/5] perfil nuevo para {correo}")
    profile_id, nst, proxy_linea = crear_perfil_nuevo()
    if not profile_id:
        return "FALLO_PERFIL", {"proxy": proxy_linea}
    print(f"      - perfil {nst or '?'} | id {profile_id}")

    print("[2/5] abriendo AliExpress")
    codigo, salida = correr(["node", "abrir_aliexpress.mjs", profile_id], timeout=300)
    if codigo == 0 and "ESTADO:YA_LOGUEADO" in salida:
        print("      - el navegador ya estaba logueado: nada que registrar")
        return "YA_LOGUEADO", {"profile_id": profile_id, "nst": nst, "proxy": proxy_linea}
    if codigo != 0:
        print("      abrir_aliexpress fallo")
        return "FALLO_ABRIR", {"profile_id": profile_id, "proxy": proxy_linea}

    # El codigo suele llegar al Gmail en segundos, mientras el paso del correo
    # sigue (a veces retenido por un captcha): leer el buzon EN PARALELO desde
    # ya, aceptando solo correos nuevos, para tenerlo listo al terminar.
    lector = lanzar_lectura(correo, 420)

    print("[3/5] registro: correo y Continuar  (el Gmail se lee en paralelo)")
    # Hasta DOS pasadas EN EL MISMO NAVEGADOR. Un captcha que tarda, un modal
    # que se re-dibuja o un click que no entra no son motivo para tirar el
    # perfil y el proxy: se vuelve a intentar sobre el navegador que ya esta
    # abierto, y solo si eso tampoco sale se da el intento por perdido.
    for pasada in (1, 2):
        codigo, salida = correr(
            ["node", "escribir_correo.mjs", profile_id, str(idx)], timeout=420)
        if "ESTADO:NAVEGADOR_CERRADO" in salida:
            parar_lectura(lector)
            print("      - el navegador se cerro: se arranca otro perfil con otro proxy")
            return "NAVEGADOR_CERRADO", {"proxy": proxy_linea}
        if "ESTADO:SEMI_DESBLOQUEO" in salida:
            # AliExpress mando el navegador a la pagina que pide un telefono:
            # la cuenta nace capada y el correo ya no sirve.
            parar_lectura(lector)
            print("      - la pagina pide telefono para desbloquear: SEMI-BLOQUEADA")
            return "SEMI", {"profile_id": profile_id, "nst": nst, "proxy": proxy_linea}
        if codigo == 0 and "ESTADO:YA_LOGUEADO" in salida:
            parar_lectura(lector)
            print("      - el navegador ya estaba logueado: nada que registrar")
            return "YA_LOGUEADO", {"profile_id": profile_id, "nst": nst, "proxy": proxy_linea}
        if codigo == 0:
            break
        if pasada == 1:
            print("      - el paso del correo no llego al final: segunda pasada "
                  "en el MISMO navegador (no se cierra nada)")
    if codigo != 0:
        parar_lectura(lector)
        print(f"      - el paso del correo fallo dos veces (codigo {codigo})")
        return "FALLO_CORREO", {"profile_id": profile_id, "proxy": proxy_linea}

    print("[4/5] codigo del Gmail")
    codigo_ver, salida_lec = resultado_lectura(lector, timeout=100)
    if not codigo_ver and "[TIMEOUT del paso]" not in salida_lec:
        # La lectura en paralelo se agoto antes de que acabara el paso del
        # correo (p.e. captcha muy largo): leer el buzon ahora, como siempre.
        print("      - la lectura en paralelo se agoto: leyendo el buzon ahora")
        codigo_ver = leer_codigo(correo)
    if not codigo_ver:
        return "FALLO_CODIGO", {"profile_id": profile_id, "proxy": proxy_linea}
    for linea in salida_lec.splitlines():
        if linea.startswith("[2] Encontrado"):
            resumir(linea, {})
    print(f"      - codigo {codigo_ver}")

    print("[5/5] tecleando el codigo")
    # Plazo amplio: con un captcha resuelto a mano (hasta 240 s) mas la
    # decision (45 s) y la espera del resultado (90 s), 300 s se quedaban
    # cortos y el paso se mataba con la cuenta ya creada.
    codigo, salida = correr(["node", "escribir_codigo.mjs", profile_id, codigo_ver], timeout=700)
    if "ESTADO:NAVEGADOR_CERRADO" in salida:
        print("      - el navegador se cerro: se arranca otro perfil con otro proxy")
        return "NAVEGADOR_CERRADO", {"proxy": proxy_linea}
    m = re.search(r"RESULT:(MAINTAIN|LOGIN|SEMI|CODE_ERR|SIN_SESION)", salida)
    veredicto = m.group(1) if m else "FALLO_SCRIPT"
    print(f"      - veredicto {veredicto}")
    return veredicto, {
        "profile_id": profile_id, "nst": nst,
        "proxy": proxy_linea, "salida": salida,
        # llego al paso del codigo: aunque sea transitorio, NO cerrar el
        # navegador (el usuario quiere ver como queda cargando)
        "no_cerrar": "ESTADO:PASO_CODIGO_OK" in salida,
    }


def leer_codigo(correo):
    """Lectura clasica (cuando ya se pulso Continuar): correos de hace <2 min."""
    codigo, salida = correr(
        [sys.executable, "-I", os.path.join(BASE_DIR, "leer_codigo.py"), correo, "90"],
        timeout=150,
    )
    m = re.search(r"CODIGO:(\d{4})", salida)
    return m.group(1) if m else None


def lanzar_lectura(correo, espera):
    """Arranca leer_codigo.py EN PARALELO, aceptando solo correos que entren
    al buzon a partir de ahora (no confunde con codigos de intentos
    anteriores). Devuelve el proceso sin esperar; su salida se recoge con
    resultado_lectura()."""
    cmd = [sys.executable, "-I", os.path.join(BASE_DIR, "leer_codigo.py"),
           correo, str(espera), "nuevos"]
    return subprocess.Popen(
        cmd, cwd=BASE_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )


def parar_lectura(lector):
    """Detiene la lectura en paralelo si sigue viva (paso del correo fallido)."""
    try:
        lector.kill()
    except Exception:
        pass


def resultado_lectura(lector, timeout):
    """Espera al lector lanzado en paralelo y devuelve (codigo, salida)."""
    try:
        salida, _ = lector.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        parar_lectura(lector)
        try:
            salida, _ = lector.communicate(timeout=10)
        except Exception:
            salida = ""
        salida = (salida or "") + "[TIMEOUT del paso]\n"
    registrar("--- lectura del Gmail en paralelo ---")
    for linea in (salida or "").splitlines():
        registrar(linea)
    m = re.search(r"CODIGO:(\d{4})", salida or "")
    return (m.group(1) if m else None), (salida or "")


CREADAS = []   # para el resumen del final: [(correo, NST), ...]
SEMIS = []     # correos que salieron semi-bloqueados


def cuenta_creada(env, correo, datos, profile_id, proxy_linea):
    """Cuenta dada de alta: apuntarla, consumir correo y proxy y CERRAR el
    navegador (ya no hace falta para nada y dejarlo abierto llenaba la
    pantalla de ventanas)."""
    nst = datos.get("nst")
    print(f"[OK] Cuenta creada y LOGUEADA: {correo}")
    guardar_cuenta(correo, nst, datos.get("salida", ""))
    borrar_linea(CORREOS_FILE, correo)
    if proxy_linea:
        borrar_linea(PROXY_FILE, proxy_linea)
    if profile_id:
        if cerrar_perfil(env, profile_id):
            print("     navegador cerrado")
        else:
            print("     (el navegador no se pudo cerrar: cierralo a mano)")
    CREADAS.append((correo, nst or "NST_?"))
    return "creada"


def procesar(env, idx, correo, objetivo):
    """Reintenta SIN LIMITE hasta MAINTAIN (bloqueada) o LOGIN (creada)."""
    intento = 0
    while True:
        intento += 1
        print()
        print(f"=== Cuenta {objetivo} | {correo} | intento {intento} ===")

        veredicto, datos = intentar_cuenta(env, idx, correo)
        proxy_linea = datos.get("proxy")
        profile_id = datos.get("profile_id")

        if veredicto == "SEMI":
            # La cuenta se creo pero nace capada: AliExpress la deja fuera
            # hasta verificar un telefono. El correo NO vale para reintentar.
            print(f"[~] Cuenta SEMI-BLOQUEADA (pide telefono): {correo}")
            anadir_linea(SEMIBLOQUEADOS_FILE, correo)
            borrar_linea(CORREOS_FILE, correo)
            if profile_id:
                cerrar_perfil(env, profile_id)
                print("     navegador cerrado")
            if proxy_linea:
                borrar_linea(PROXY_FILE, proxy_linea)
            SEMIS.append(correo)
            return "semibloqueado"

        if veredicto == "MAINTAIN":
            print("[X] Page under maintenance -> cuenta BLOQUEADA")
            anadir_linea(BLOQUEADOS_FILE, correo)
            borrar_linea(CORREOS_FILE, correo)
            if profile_id:
                print(f"    cerrando navegador {profile_id}...")
                cerrar_perfil(env, profile_id)
            if proxy_linea:
                borrar_linea(PROXY_FILE, proxy_linea)
            return "bloqueado"

        if veredicto in ("LOGIN", "YA_LOGUEADO"):
            return cuenta_creada(env, correo, datos, profile_id, proxy_linea)

        if veredicto == "NAVEGADOR_CERRADO":
            # Lo cerraron a mano (o se cayo el perfil). No es un fallo del
            # registro: no se consume ni el correo ni el proxy, y el intento
            # siguiente arranca un perfil NUEVO con OTRO proxy.
            print("[i] El navegador se cerro: arrancando otro perfil con otro proxy...")
            time.sleep(3)
            continue

        # fallo transitorio: NO consume el correo ni el proxy; reintentar
        print(f"[!] Intento sin veredicto definitivo ({veredicto})")
        if profile_id and datos.get("no_cerrar"):
            # El paso pudo agotarse o quedarse corto con la cuenta ya creada:
            # comprobar la sesion en el navegador ANTES de reintentar, para no
            # volver a abrir el modal de registro sobre una cuenta existente.
            print("    comprobando si la cuenta se creo de todos modos...")
            cod, sal = correr(["node", "chequear_sesion.mjs", profile_id], timeout=120)
            if cod == 0 and "RESULT:LOGIN" in sal:
                return cuenta_creada(env, correo, datos, profile_id, proxy_linea)
        print("    reintentando...")
        if profile_id and not datos.get("no_cerrar"):
            cerrar_perfil(env, profile_id)
        elif profile_id:
            print(f"    (el navegador {profile_id} queda ABIERTO: llego al paso del codigo)")
        time.sleep(5)


# ---------------------------------------------------------------------- main
def main():
    objetivo_n = 1
    if len(sys.argv) > 1 and sys.argv[1].isdigit() and int(sys.argv[1]) >= 1:
        objetivo_n = int(sys.argv[1])

    env = cargar_env()
    print(f"Cuentas a crear : {objetivo_n}")

    resumen = {"creada": 0, "bloqueado": 0, "semibloqueado": 0}
    creadas = 0
    while creadas < objetivo_n:
        idx, correo = siguiente_correo()
        if idx is None:
            print("\n[X] No quedan correos sin usar en correos.txt "
                  "(anade mas lineas para seguir)")
            break

        resultado = procesar(env, idx, correo, creadas + 1)
        resumen[resultado] += 1
        if resultado == "creada":
            creadas += 1
        time.sleep(3)

    print("\n" + "=" * 60)
    print(f"Resumen: {resumen['creada']} creadas | {resumen['bloqueado']} bloqueadas"
          f" | {resumen['semibloqueado']} semi-bloqueadas")
    for correo_ok, nst_ok in CREADAS:
        print(f"  CREADA  {correo_ok}  ({nst_ok})  -> navegador cerrado")
    if CREADAS:
        print(f"  apuntadas en {os.path.basename(CUENTAS_FILE)}")
    for correo_semi in SEMIS:
        print(f"  SEMI    {correo_semi}  -> pide verificacion por telefono")
    if SEMIS:
        print(f"  apuntadas en {os.path.basename(SEMIBLOQUEADOS_FILE)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
