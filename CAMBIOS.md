# CAMBIOS — registro automático AliExpress

Historial de cambios de los scripts. (Desde hoy también hay git: `git log --oneline`
para ver la lista y `git diff` para ver qué cambió exactamente.)

---

## 25/11/2026 (noche, 7) — pagina de desbloqueo por SMS = SEMI, y la traza de puppeteer

### La pagina que pide telefono ya se reconoce
AliExpress manda algunas cuentas recien creadas a
`/p/account-center/new-account-punish-appeal2.html?identityScene=RELEASE_...` con el cartel
*"Utilice el codigo de verificacion de SMS para verificar"*. Es el mismo caso de SEMI-BLOQUEADA pero
con cartel propio, y antes el bot se quedaba dando rondas contra una pagina donde el formulario del
correo no iba a volver nunca.
- `enPaginaDesbloqueo()` nuevo en `comun.mjs`: la reconoce por la URL
  (`new-account-punish-appeal`, `punish-appeal`, `identityScene=RELEASE_`) o por el texto
  ("verificar y desbloquear su cuenta", "codigo de verificacion de SMS").
- En el paso del CODIGO es `SEMI` **directo**, sin los 12 s de confirmacion: aqui no hay duda.
- En el paso del CORREO corta la ronda al momento (`ESTADO:SEMI_DESBLOQUEO`, salida 8, captura en
  `out_semibloqueada.png`) y el orquestador lo apunta en `semibloqueados.txt` como cualquier otra
  semi-bloqueada: correo y proxy consumidos, navegador cerrado, sin reintentos.
- 5 casos de prueba, incluida la URL exacta de la captura; el paso del codigo y la home no la
  confunden.

### La traza de puppeteer que mataba el paso
En la consola salia de vez en cuando un volcado de `puppeteer-core/lib/puppeteer/util/decorators.js`
con `comun.mjs:226` y `escribir_correo.mjs:308`. La causa: **`frame.evaluate()` lanza de forma
SINCRONA** ("Attempted to use detached Frame") cuando el frame se desprende mientras la pagina
cambia, asi que el `.catch()` encadenado **no lo atrapa** — el error salta antes de que exista la
promesa. Con la pagina moviendose tanto (captchas, modales que se re-dibujan) pasaba a menudo.
Arreglado envolviendo la llamada, no la promesa, en `motivoCaptcha()`, `hayModalAuth()`,
`buscarCasilla()` y `buscarCamposPassword()`. Tambien se protege `page.frames()`, que lanza si la
pagina ya no esta.

---

## 25/11/2026 (noche, 6) — el comprobador entra de verdad en el Gmail

Antes `comprobar.py` solo miraba que `GMAIL_CUENTA` y `GMAIL_APP_PASSWORD` estuvieran rellenas. Con
una clave mal copiada no te enterabas hasta que el bot iba a leer el codigo, con un perfil y un
proxy ya gastados.

- Nueva seccion **[4] Gmail**: entra por IMAP a `imap.gmail.com`, hace login y abre INBOX. Prueba
  las mismas cuentas que usaria `leer_codigo.py` (las de `gmail_cuentas.txt`, o la del `.env`), y
  quita los espacios de la clave igual que el lector, que Google la enseña en grupos de cuatro.
- Si Google la rechaza, lo dice en cristiano: *"tiene que ser una clave de APLICACION
  (myaccount.google.com/apppasswords), no la del correo"*. Si entra pero no abre INBOX, avisa de que
  el IMAP puede estar desactivado en esa cuenta.
- Avisa tambien de la trampa de prioridad: **una sola linea en `gmail_cuentas.txt` manda sobre el
  `.env`**, asi que si no coinciden te dice cual se va a leer de verdad.
- `gmail_cuentas.txt` **al `.gitignore`**: no estaba, y lleva claves de aplicacion dentro.

Probado por los dos lados: contra el buzon configurado (entra) y con una cuenta inventada (sale el
mensaje de la clave de aplicacion).

---

## 25/11/2026 (noche, 5) — tiempos del paso "Continuar"

Los tres tiempos del paso quedan arriba del archivo, con nombre, para poder tocarlos sin bucear:

- **`PAUSA_TRAS_CORREO` = 2,5 s** — respiro entre teclear el correo y tocar "Continuar". La pagina
  valida el correo al perder el foco y tarda un poco en habilitar el boton; clicar pegado al tecleo
  era justo lo que hacia que el primer click no entrara.
- **`REACCION_CLICK` = 3 s** (antes 8) — cuanto se mira si la pagina acuso el click (el boton se va o
  se pone gris) antes de darlo por no registrado. Como un click que no se registra no envia ningun
  codigo, no hay nada que perder por decidirlo antes.
- **`PAUSA_ENTRE_CLICKS` = 1,5 s** — respiro antes de repetir un click que no entro, para que al
  segundo intento el boton este listo.

Resultado: un click fallido se recupera en ~4,5 s en vez de ~8, y el primero tiene mas posibilidades
de entrar a la primera. Siguen siendo 3 clicks por ronda como maximo, y solo se repite cuando hay
constancia de que el anterior no se registro.

---

## 25/11/2026 (noche, 4) — tercer resultado: cuentas SEMI-BLOQUEADAS

Faltaba un desenlace. Tras teclear el codigo y validarlo, a veces la pagina **vuelve al inicio sin
sesion y sin el aviso de "page under maintenance"**. No es cuenta creada ni cuenta bloqueada: la
cuenta existe pero nace capada, y solo se desbloquea verificando un telefono. Antes eso caia en
`SIN_SESION`, o sea "fallo transitorio", y el bucle reintentaba sin limite gastando proxies con un
correo que ya no servia.

- **`RESULT:SEMI`** nuevo en `escribir_codigo.mjs`: no hay sesion, no hay maintenance, **no queda
  modal** (ni campo Email ni casillas del codigo) y el header vuelve a decir "Identificate /
  Registrate". Para no confundirlo con la pagina recargandose justo mientras inicia la sesion, el
  estado **se confirma 12 s despues**; si en ese rato aparece la sesion, es `LOGIN` de toda la vida.
- **`semibloqueados.txt`** (nuevo): ahi va el correo. Se consumen correo y proxy, se cierra el
  navegador y **no se reintenta**: `siguiente_correo()` tambien salta los correos de ese archivo.
- El resumen del final los separa:
  `Resumen: 2 creadas | 1 bloqueadas | 1 semi-bloqueadas`, con una linea por correo
  (`SEMI  correo@icloud.com  -> pide verificacion por telefono`).

Probado en seco junto con los otros recorridos: el correo acaba en `semibloqueados.txt`, se gasta el
proxy, se cierra el navegador y **no** se apunta como cuenta buena.

---

## 25/11/2026 (noche, 3) — captchas pequenos, fallos que no eran fallos, navegador cerrado

### El captcha pequeno no se veia
El detector pedia 200x200 px minimo. Pero el desafio de AliExpress muchas veces es un recuadro
**pequeno** que se monta al terminar de cargar la pagina, o **justo encima del modal del correo**
despues de pulsar "Registrarse". No se detectaba: el bot tecleaba y clicaba debajo del desafio y la
ronda acababa en un "error" que no lo era.
- El minimo baja a **60 px**; lo que descarta los widgets de fondo ya no es el tamano, sino la
  comprobacion de visibilidad real (dentro de pantalla, sin padres ocultos y encima segun
  `elementFromPoint`).
- reCAPTCHA se sigue pidiendo grande (150 px) para no confundirlo con su chapa de "protegido por
  reCAPTCHA" (256x60), que esta siempre y no es ningun reto.
- Se detecta tambien el deslizador **sin iframe** (los divs `baxia` / `nocaptcha` / `punish`).
- Por texto, frases completas ("desliza para verificar", "manten pulsado"...), que un "Desliza" suelto
  lo dice cualquier carrusel de ofertas.
- 18 casos de prueba en seco, incluidos los dos que fallaban: captcha de 80x80 al cargar y captcha
  montado encima del modal.

### Las demoras del captcha ya no cuentan como errores
- Tras pulsar "Registrarse" se espera al captcha ANTES de buscar el campo.
- Mientras se espera a que aparezca el formulario, si sale un captcha **el plazo se reinicia**: lo que
  tarde una persona en resolverlo no puede comerse el tiempo de espera.
- No se teclea el correo con el desafio encima (el campo esta tapado y lo escrito se pierde).
- El paso del correo se reintenta **hasta dos veces en el MISMO navegador** antes de darlo por
  perdido: un captcha lento, un modal que se re-dibuja o un click que no entra ya no cuestan el
  perfil ni el proxy.

### Navegador cerrado a la fuerza
- Los pasos de en medio ya no reabren el perfil por su cuenta: si el navegador no esta, lo dicen con
  `ESTADO:NAVEGADOR_CERRADO` (salida 7). Si lo cierras a MITAD de un paso, tambien se nota
  (`browser.on('disconnected')`) en vez de salir como un fallo raro de puppeteer.
- El orquestador lo trata como lo que es: arranca **otro perfil con otro proxy** y **no consume** ni
  el correo ni el proxy del intento perdido.

### Al crear la cuenta se cierra el navegador
- Antes quedaba abierto y se iban acumulando ventanas. Ahora, al dar el alta por buena, se apunta la
  cuenta, se consumen correo y proxy, y se cierra ese navegador.
- El resumen del final lista las cuentas de la corrida:
  `CREADA  correo@icloud.com  (NST_4594)  -> navegador cerrado`.

Probado en seco: los 18 casos del detector y tres recorridos del orquestador (navegador cerrado y
luego alta, fallo transitorio que no gasta proxy, y el resumen final).

---

## 25/11/2026 (noche, 2) — que funcione en cualquier ordenador

Los `.py` y `.mjs` ya resolvian sus archivos desde su propia carpeta, asi que lo que ataba el bot a
este equipo era el lanzador y lo que no viaja con el proyecto:

- **`registro.bat` portable**: busca Python (`py -3`, y si no `python`) y Node en el PATH en vez de
  darlos por hecho; usa `%SystemRoot%\System32` en lugar de `C:\Windows\System32`; busca Nstbrowser
  en las cinco rutas habituales (Program Files, Program Files (x86), ProgramW6432, LOCALAPPDATA) en
  vez de la ruta fija de este PC; hace `npm install` solo la primera vez; crea el `.env` desde la
  plantilla si no existe; y pasa la comprobacion del entorno antes de gastar un proxy.
- **`.env.ejemplo`** (nuevo, versionado): plantilla con las cuatro claves y de donde sacar cada una.
  El `.env` de verdad sigue fuera de git, uno por equipo.
- **`comprobar.py`** (nuevo): dice de una pasada que hay y que falta — Python, Node, puppeteer-core,
  las cuatro claves del `.env`, si el agente de Nstbrowser responde y acepta la key, y si hay proxies
  y correos. Con cada fallo, como arreglarlo. Sale 0 si esta todo listo.
- **`README.md`** (nuevo): montaje en una maquina nueva paso a paso, como leer la consola, que hace
  cada archivo y que NO conviene compartir (`.env`, y `proxy.txt`, que lleva usuario y clave).
- **`_buzon.py`**: abria `.env` desde el directorio actual (solo funcionaba lanzandolo desde su
  carpeta) y buscaba correos desde una fecha clavada a mano, con lo que dejaba de servir al dia
  siguiente. Ahora el `.env` va junto al script y la fecha es relativa (ultimos 2 dias).

Probado simulando una maquina recien montada (sin `node_modules`, con el `.env` sin rellenar): el
comprobador saca los 7 puntos pendientes con su arreglo y sale con codigo 1; en este equipo, ya
configurado, sale "Todo listo" con codigo 0. La deteccion del `.bat` tambien probada: aqui no existe
el lanzador `py`, y cayo a `python` como estaba previsto.

---

## 25/11/2026 (noche) — consola resumida, errores al detalle (`auto_registro.py`)

La consola echaba TODA la salida de cada paso (`| linea`), con banners, títulos de AliExpress y
volcados de texto promocional. Ahora el orquestador filtra línea a línea:

- **Lo normal → una línea corta por hito**: `- proxy x`, `- perfil NST_4594 | id ...`,
  `- ronda 1/4`, `- click 1 en Continuar`, `- codigo 9649`, `- la pagina valido sola: sin click`.
- **Los errores → enteros y literales**, con prefijo `!!` y las **3 líneas calladas de antes** como
  contexto (`(antes) ...`), para saber qué estaba haciendo cuando petó. Si el paso termina con código
  distinto de 0, se vuelcan sus **últimas 15 líneas** tal cual.
- **Lo que suena a fallo pero no lo es** no se marca como error: `Ctrl+V fallo` (cae al tecleado),
  `0 fallidos`, `el click no entro: se repite`, `el modal se cerro`. Y ojo con la palabra "error":
  hay correos como `bromeo.error_4a@icloud.com`, por eso los patrones usan límites de palabra.
- **Nada se pierde**: la salida completa y literal de todos los pasos va a **`registro.log`** con
  hora, incluida la lectura del Gmail en paralelo (que antes no se guardaba en ningún sitio).
- Cabeceras más cortas: `=== Cuenta 1 | correo | intento 1 ===` en vez de tres líneas de `=`, y pasos
  `[1/5] perfil nuevo` ... `[5/5] tecleando el codigo`.

Probado pasando por el filtro la salida real de la corrida que creó `unero_torre.94@icloud.com`:
36 líneas de consola donde antes había ~90, con el captcha y los dos clicks de Continuar visibles.

---

## 25/11/2026 (tarde) — arreglado el click de "Continuar" tras el captcha + pasos unificados (`comun.mjs`)

### El bug: el captcha resuelto seguía contando como captcha
- La detección daba por "hay captcha" **cualquier** iframe `punish`/`recaptcha` de ≥200×200 px que
  estuviera en el DOM. Al resolver el desafío, AliExpress **no borra ese iframe**: lo deja oculto
  (`opacity:0` / `visibility:hidden` / fuera de pantalla), y eso **conserva su tamaño**.
- Resultado: resolvías el captcha y el bot seguía esperando los 240 s enteros. Para cuando salía de
  la espera, el modal ya se había cerrado solo → `[X] No apareció el botón Continuar` (cierto: ya no
  había modal) → el orquestador cerraba el navegador. De ahí la sensación de "lo cierra a propósito".
- **Ahora** un iframe solo cuenta como captcha si está visible de verdad: tamaño real, dentro de la
  pantalla, ningún padre con `display:none`/`visibility:hidden`/`opacity:0`, y además `elementFromPoint`
  confirma que está encima. Se busca en **todos los frames** y se dice **por qué** se cree que hay
  captcha; mientras se espera avisa cada 30 s y al resolverse dice en cuántos segundos fue.
- Probado en seco con 10 DOM simulados (captcha real, resuelto-pero-oculto, widget de fondo, fuera de
  pantalla, tapado, texto anti-bot en ES y EN, página normal): los 10 correctos.

### El paso del correo, reescrito como un bucle de rondas
`escribir_correo.mjs` pasa de un guion largo con casos especiales a **4 rondas iguales**, cada una
mirando cómo está la página AHORA: captcha → ¿ya está el paso del código? → asegurar el formulario →
escribir el correo si falta → esperar a que "Continuar" se habilite y darle **un** click → esperar el
resultado. Si el captcha cierra el modal, la ronda siguiente **lo vuelve a abrir y reescribe el correo**
en vez de morir.
- "Continuar" se busca en **todos los frames** y acepta `Continuar` y `Continue` (antes solo el `span`
  exacto en español: con proxy en inglés no lo encontraba nunca).
- "¿Llegó al paso del código?" también mira todos los frames (antes solo el principal; si el modal iba
  en iframe daba por fallido un click que había funcionado).
- Cada fallo guarda **su propia captura**: `out_sin_formulario.png` / `out_sin_continuar.png`
  (antes los tres fallos pisaban el mismo `out_continuar.png` y no se sabía cuál había sido).

### El click de "Continuar" ya no cuesta un minuto cuando falla
En la primera prueba real la ronda 1 clicó y la página no avanzó; la ronda 2 lo rescató, pero entre
medias se perdieron 60 s esperando. Ahora la espera es **por reacción, no por plazo**:
- Tras el click se mira durante **8 s** si la página se da por enterada: el botón desaparece, se pone
  gris (enviando) o sale el captcha. **Si nada de eso pasa, el click no se registró** — y un click que
  no se registra no manda ningún código — así que se repite al momento, hasta 3 veces por ronda, en vez
  de esperar un minuto a algo que no va a pasar. En cuanto la página reacciona se deja de clicar.
- **Click verificado**: el modal se re-renderiza solo (React) y entre localizar el botón y mover el
  ratón puede haberse movido, con lo que el click caía en el fondo. Antes de pulsar se comprueba con
  `elementFromPoint` que el punto siga encima del botón y, si no, se recalcula.
- Sondeos más cortos: el campo Email se busca cada 1,2 s (antes 2,5 s) y "Continuar" cada 0,4 s
  (antes 0,7 s).

### Pasos unificados: nuevo `comun.mjs`
- Leer `.env`, abrir el perfil, detectar captcha, detectar sesión, cerrar popups/cookies/avisos, clicar
  con ratón real, buscar por texto en todos los frames y guardar capturas estaban **copiados en 4
  scripts**: arreglar algo había que hacerlo 4 veces (y la detección del captcha ya se había
  desincronizado entre ellos). Ahora viven una sola vez en `comun.mjs`.
- `abrir_aliexpress.mjs` **ya no pulsa "Registrarse"**: solo abre el perfil, fija el idioma y navega.
  De abrir el formulario se encarga el paso del correo, que sabe reabrirlo. Antes lo hacían los dos y
  el modal abierto en el paso 2 llegaba muerto al paso 3. Su captura es `out_abierto.png`.
- Borrado código muerto: `generarContrasena()` nunca se llamaba (AliExpress ya no pide contraseña en
  este flujo, por eso las cuentas se apuntan como `SIN_PASSWORD`), y `buscarBotonTexto()` sobraba.
- Total: los 4 scripts pasan de **1.563 a 1.112 líneas** contando `comun.mjs` (−450), y lo que
  queda en cada uno es solo su paso.

---

## 25/11/2026 — que no reabra el modal tras crear la cuenta (`auto_registro.py`, nuevo `chequear_sesion.mjs`)

- El modal que se abría "otra vez" era el **reintento**: si el paso del código no terminaba en
  "creada", el bucle creaba otro perfil y volvía a abrir el modal de registro. Pasaba aunque la
  cuenta ya se hubiera creado, porque ese paso se mataba a los 300 s (con un captcha a mano sus
  esperas suman más) o porque el "Hola" del header tardaba en salir.
- **Antes de reintentar se comprueba la sesión del navegador del intento** (`chequear_sesion.mjs`,
  solo observa hasta 60 s, no clica nada): si hay sesión → se apunta la cuenta como creada y no se
  abre nada. Verificado contra el perfil logueado real (RESULT:LOGIN).
- El plazo del paso del código sube de 300 s a 700 s para que no lo maten a mitad de un captcha.

---

## 24/11/2026 — lectura del código de Gmail más rápida (`leer_codigo.py`, `auto_registro.py`)

- **La lectura arranca en paralelo con el paso del correo.** Antes el bucle no lanzaba el lector hasta
  que terminaba ese paso, aunque el código ya llevara segundos en el buzón (por ejemplo mientras se
  resuelve un captcha). Ahora se lanza al empezar, aceptando solo correos que entren al buzón a partir
  de ese momento, así que no confunde con códigos de intentos anteriores.
- **El lector solo lee el asunto** (ahí va el código) en vez de descargar hasta 20 correos completos
  en cada vuelta, y sondea cada ~2 s en vez de 3 s.
- Si "Continuar" se pulsa dos veces y entran dos códigos, se queda con el más reciente (espera 2 s).
- El uso a mano no cambia: `python -I leer_codigo.py <correo> 90`.

---

## 24/11/2026 — fuera el doble "Registrarse" (solo `escribir_correo.mjs`)

- `abrir_aliexpress.mjs` ya abría el modal, pero `escribir_correo.mjs` lo cerraba en su paso `[3]`:
  el selector de `cerrarPopups` coincide con la X del propio modal de inicio de sesión. Al no ver el
  campo, entraba en "ronda 1" y volvía a abrir el menú y pulsar "Registrarse".
- Ahora `cerrarPopups` no cierra nada si el modal de inicio de sesión ya está en la página, y si el
  modal está abierto o cargando se espera a que el campo aparezca (hasta 20 s) en vez de reabrirlo.
  En el log se ve: `el modal ya estaba abierto: no se vuelve a pulsar "Registrarse"`.

---

## 24/11/2026 — correcciones pedidas (solo `escribir_codigo.mjs`)

- **El script del código ya no cierra nada.** Eliminados `cerrarPopups`, `cerrarAvisos` y la
  comprobación de "click tapado" que los invocaba: eran lo que intentaba cerrar el modal del código.
- **Tras enviar el código, el bot no hace nada más en la página.** Quitados el respaldo de Enter, el
  manejador del modal promocional "A un paso del ahorro" (estaba duplicado) y el bloque que tecleaba
  contraseña y pulsaba botones. Ahora solo espera (hasta 60 s) a que el header muestre la sesión o la
  página de mantenimiento.
- Si la página envía sola mientras el bot esperaba el botón, ya no hay error ni reintento (antes daba
  "botón desapareció" y volvía a abrir el modal de registro).
- **El click en "Regístrate" ya no depende de un tiempo fijo.** Antes esperaba 12 s a que la página
  enviara sola y, si el paso del código seguía en pantalla, pulsaba; y en cuanto veía el botón
  habilitado una vez, hacía el click 2 s después. Si la página estaba validando despacio, el click
  caía en balde. Ahora decide por lo que hace la página: si avanzó (sesión, mantenimiento o ya no
  está el paso del código) no pulsa; si el botón sigue deshabilitado, espera (la página sigue
  verificando); y solo pulsa si el botón lleva 5 s habilitado y la página no avanza, re-comprobando
  durante 2 s antes del click.
- **Tras pulsar "Regístrate", la espera ya no se corta a los 15 s.** Si el modal seguía mostrando el
  paso del código mientras el inicio de sesión cargaba, el script daba el registro por fallido y el
  bucle reintentaba en otro perfil (volvía a abrir el modal de registro con la cuenta ya creada). Ahora
  espera hasta 90 s hasta que el header saluda al usuario o sale la página de mantenimiento.
- Veredicto: `LOGIN` solo si el header saluda al usuario ("Hola, …"). Sin evidencia de sesión no se
  da la cuenta por creada.
- Nota: al quitar el bloque de contraseña, las cuentas quedan como `SIN_PASSWORD` (así venían siendo
  en la práctica, porque AliExpress no llegó a pedirla).

---

## 24/11/2026 — sesión completa (en orden)

### Nuevos archivos creados
- **escribir_correo.mjs** — pega el correo de `correos.txt` en el modal y pulsa Continuar (reintentos anti-bot)
- **leer_codigo.py** — lee el código de 4 dígitos del Gmail por IMAP (INBOX **y Spam**), sondeo cada 3s
- **escribir_codigo.mjs** — teclea el código y, solo si la página no envía sola, pulsa el botón de
  confirmación; después no hace nada más: espera el resultado y emite veredicto `RESULT:LOGIN|MAINTAIN|...`
- **auto_registro.py** — orquestador: bucle perfil→correo→código→veredicto, sin límite de reintentos, consume proxy al obtener veredicto, logs en vivo y errores detallados
- **registro.bat** — lanzador de doble-click (abre Nstbrowser si falta)

### Corregidos (bugs duros)
- `abrir_aliexpress.mjs` — widget de cuenta del header puede tardar en renderizar (espera 20s); click de "Registrarse" nunca crashea (el veredicto lo da la página); fallo de navegación por proxy muerto → `ESTADO:NAV_FALLO` limpio
- **Detección YA_LOGUEADO** — antes daba falsos positivos con página a medias; ahora es DIRECTA: el elemento de cuenta del header debe decir "Hola, \<usuario\>" / "Mi Cuenta"
- **Botón tras el código llega `disabled`** — se espera a que LA PÁGINA lo habilite (45s, sondeo con búsqueda fresca), luego 2s y click con handle fresco
- **Captcha falso eliminado** — solo cuenta si el iframe punish/recaptcha es visible de verdad (≥200×200 px); los widgets ocultos de fondo ya no disparan el mensaje "resuélvela A MANO"
- `escribir_correo` — cada ronda comprueba PRIMERO si el campo Email ya está visible (no busca "Registrarse" cuando el modal ya está en Continuar); handles obsoletos tras captcha se re-localizan
- Crash `JSHandle is disposed` y `Cannot find context` → reconocidos y tolerados
- Aviso de notificaciones ("Permitir/No permitir") → se cierra solo ("No permitir") en `abrir_aliexpress.mjs` y `escribir_correo.mjs`

### Aceleración (quité esperas mudas)
- Espera tras cargar página: 5s→2s · menú: 2.5s→1.5s (8 pasos de ratón)
- Tecleo del correo: ~3s→~1s · del código: 120→70ms/dígito
- Casilla: 500→200ms · post-código: 1s→0.5s · asentamiento: 800→300ms
- Logs en vivo: cada línea del paso se imprime al momento (prefijo `|`); fallos muestran sus últimas 10 líneas con prefijo `!`

### Reglas fijas actuales
- Solo 2 veredictos: **creada** o **bloqueada**; todo lo demás reintenta sin límite
- Cuenta creada → `correo:contraseña:NST_xxxx` en cuentas_aliexpress.txt, navegador queda ABIERTO
- Bloqueada (maintenance) → correo a bloqueados.txt, navegador cerrado, proxy borrado
- Con captcha puesto NO se cliquea nada: espera resolución humana (240s)
- Tras enviar el código el bot no toca nada más: solo espera si la cuenta se creó o no
- Cualquier país de proxy vale; idioma forzado a español con cookie
