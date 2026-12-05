# Registro automático de cuentas AliExpress

Crea cuentas de AliExpress de una en una: perfil nuevo en Nstbrowser (con proxy y
huella propios) → formulario de registro → código de 4 dígitos leído del Gmail →
cuenta creada. Si sale un captcha, **lo resuelve una persona** en la ventana del
navegador y el flujo sigue solo.

---

## Montarlo en un ordenador nuevo

Nada del proyecto depende de rutas de un equipo concreto: todos los scripts
resuelven sus archivos a partir de su propia carpeta. Lo único que cambia de una
máquina a otra es lo que instalas y tu `.env`.

### 1. Instala lo necesario

| Qué | Dónde | Nota |
|---|---|---|
| **Python 3.8+** | python.org | en Windows, marca *Add Python to PATH* |
| **Node.js 18+** | nodejs.org | |
| **Nstbrowser** | nstbrowser.io | la app de escritorio, con sesión iniciada |

### 2. Copia la carpeta y prepara la configuración

```
npm install
copy .env.ejemplo .env        (macOS/Linux:  cp .env.ejemplo .env)
```

Abre `.env` y rellena los cuatro valores:

- `NSTBROWSER_API_KEY` — en Nstbrowser: menú de tu cuenta → API.
- `NSTBROWSER_API_BASE` — normalmente `http://localhost:8848/api/v2`.
- `GMAIL_CUENTA` — el Gmail donde llegan los códigos de AliExpress.
- `GMAIL_APP_PASSWORD` — **clave de aplicación** de 16 letras
  (myaccount.google.com/apppasswords, necesita verificación en 2 pasos).
  No vale la contraseña normal de la cuenta.

### 3. Pon tus datos de trabajo

- `proxy.txt` — un proxy por línea: `host:puerto:usuario:clave`. **Cada cuenta
  creada consume uno** (se borra del archivo).
- `correos.txt` — un correo por línea. Cada uno vale una cuenta y también se
  borra al obtener veredicto.

### 4. Comprueba que está todo

```
python -I comprobar.py
```

Dice qué falta y cómo arreglarlo: programas, dependencias, `.env`, **login real
en el Gmail** (entra por IMAP y abre INBOX), si el agente de Nstbrowser responde
y acepta la API key, y si hay proxies y correos. Sale con código 0 cuando está
todo listo.

### Cambiar el buzón que lee los códigos

En el `.env`, `GMAIL_CUENTA` y `GMAIL_APP_PASSWORD`, y pasa `comprobar.py` para
confirmar que entra. Para varios buzones puedes crear `gmail_cuentas.txt`
(ignorado por git, lleva claves) con una línea por buzón:

```
cuenta1@gmail.com:claveDeAplicacion1
cuenta2@gmail.com:claveDeAplicacion2
```

`leer_codigo.py` elige así: si el correo que se está registrando aparece como
clave, usa ese buzón; si el archivo tiene **una sola línea**, esa manda **por
encima del `.env`**; si no, tira del `.env`.

### 5. Arranca

- **Windows**: doble clic en `registro.bat`. Él solo busca Python y Node, hace
  `npm install` la primera vez, crea el `.env` desde la plantilla si no existe,
  abre Nstbrowser si está cerrado, pasa la comprobación y pregunta cuántas
  cuentas quieres.
- **Cualquier sistema**: `python -I -u auto_registro.py 1`

---

## Cómo leer la consola

Una línea corta por hito; los errores salen enteros con `!!` y las líneas de
antes como contexto. El log completo y literal queda en `registro.log`.

```
=== Cuenta 1 | correo@ejemplo.com | intento 1 ===
[1/5] perfil nuevo para correo@ejemplo.com
      - proxy gate.ejemplo.com:10010
      - perfil NST_4594 | id 9f1e0f03-...
[3/5] registro: correo y Continuar
      - CAPTCHA a la vista: RESUELVELO A MANO en el navegador
      - captcha resuelto (41s)
      - click 1 en Continuar
      - paso del codigo alcanzado
[5/5] tecleando el codigo
      - la pagina valido sola: sin click
      - veredicto LOGIN
```

## Las piezas

| Archivo | Qué hace |
|---|---|
| `auto_registro.py` | orquestador: el bucle completo y el resumen de consola |
| `comun.mjs` | lo compartido por los pasos: perfil, captcha, popups, clicks |
| `crear_perfil.py` | perfil nuevo en Nstbrowser con proxy verificado |
| `abrir_aliexpress.mjs` | abre el perfil y carga AliExpress en español |
| `escribir_correo.mjs` | abre el registro, escribe el correo y pulsa Continuar |
| `leer_codigo.py` | saca el código de 4 dígitos del Gmail por IMAP |
| `escribir_codigo.mjs` | teclea el código y da el veredicto |
| `chequear_sesion.mjs` | mira si un perfil tiene sesión (no toca nada) |
| `comprobar.py` | comprobación del entorno |

## Resultados

- `cuentas_aliexpress.txt` — `correo:contraseña:NST_xxxx` de las cuentas creadas.
  AliExpress no pide contraseña en este flujo, por eso figura `SIN_PASSWORD`.
- `bloqueados.txt` — correos cuya cuenta salió bloqueada (*page under maintenance*).
- `semibloqueados.txt` — correos **semi-bloqueados**: tras validar el código la
  página vuelve al inicio sin sesión y sin *maintenance*. La cuenta existe pero
  nace capada y solo se desbloquea verificando un teléfono, así que ese correo
  queda gastado y el bot no lo reintenta.
- `out_*.png` — capturas del último paso de cada tipo, para ver qué pasó.

Al dar la cuenta por creada, **el navegador de ese perfil se cierra solo** y el
resumen del final lista las cuentas de la corrida. Si cierras tú un navegador a
media faena, el bot lo detecta y arranca otro perfil con **otro proxy**, sin
gastar ni el correo ni el proxy del intento perdido.

## Cuidado al compartir la carpeta

- `.env` está en `.gitignore` y **no debe salir de tu equipo**: lleva tu API key
  y la clave de aplicación del Gmail.
- `proxy.txt` **sí está versionado** y lleva usuario y contraseña de tus proxies.
  Si vas a subir esto a un repositorio compartido, sácalo antes
  (`git rm --cached proxy.txt` y añádelo a `.gitignore`).
- `cuentas_aliexpress.txt` y `bloqueados.txt` son tus datos: en otro equipo
  conviene empezar con ellos vacíos.
