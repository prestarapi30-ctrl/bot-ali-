/**
 * Piezas COMUNES de todos los pasos del bot.
 *
 * Antes cada script (abrir_aliexpress, escribir_correo, escribir_codigo,
 * chequear_sesion) llevaba su propia copia de: leer .env, abrir el perfil de
 * Nstbrowser, detectar el captcha, cerrar popups, clicar con raton real...
 * Arreglar algo obligaba a tocarlo en 4 sitios (y la deteccion del captcha ya
 * se habia quedado desincronizada). Todo eso vive aqui una sola vez.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import puppeteer from 'puppeteer-core';

export const DIR = path.dirname(fileURLToPath(import.meta.url));
export const esperar = (ms) => new Promise((r) => setTimeout(r, ms));

// --------------------------------------------------------------- selectores
export const SEL_EMAIL =
  'input.cosmos-input[aria-label="Email"], input[autocomplete="username webauthn"]';
export const SEL_CUENTA =
  'div.my-account--menuItem--1GDZChA, [aria-label*="registrarte"], [aria-label*="register" i]';
export const SEL_CUENTA_ANY = 'div.my-account--menuItem--1GDZChA, [class*="my-account"]';

// Visibilidad fiable: offsetParent da null en elementos position:fixed,
// que es como AliExpress monta el modal de registro y el de cookies.
export const VISIBLE = `(el) => {
  if (!el.getClientRects().length) return false;
  const e = getComputedStyle(el);
  return e.visibility !== 'hidden' && e.display !== 'none' && e.opacity !== '0';
}`;

// La pagina navega al abrir modales y el contexto CDP puede morir a mitad de
// llamada: en ese caso se devuelve valorFallo en vez de abortar todo el run.
const ERRORES_CDP =
  /Target closed|Execution context|detached|Session closed|Cannot find context|Cannot find node|Protocol error/i;

export async function seguro(fn, valorFallo) {
  try {
    return await fn();
  } catch (err) {
    if (ERRORES_CDP.test(err.message)) return valorFallo;
    throw err;
  }
}

// ------------------------------------------------------------------ entorno
export function cargarEnv() {
  const env = {};
  for (const linea of fs.readFileSync(path.join(DIR, '.env'), 'utf8').split('\n')) {
    const limpia = linea.trim();
    if (!limpia || limpia.startsWith('#') || !limpia.includes('=')) continue;
    const i = limpia.indexOf('=');
    env[limpia.slice(0, i).trim()] = limpia.slice(i + 1).trim();
  }
  return env;
}

export async function api(env, metodo, ruta) {
  const resp = await fetch(env.NSTBROWSER_API_BASE.replace(/\/$/, '') + ruta, {
    method: metodo,
    headers: { 'x-api-key': env.NSTBROWSER_API_KEY },
  });
  const json = await resp.json();
  if (json.err) throw new Error(`${metodo} ${ruta} -> ${json.msg}`);
  return json.data;
}

export async function arrancarNavegador(env, profileId, intentos = 3) {
  try {
    const ya = await api(env, 'GET', `/browsers/${profileId}/debugger`);
    if (ya) return typeof ya === 'string' ? ya : ya.webSocketDebuggerUrl;
  } catch { /* no estaba abierto */ }

  for (let i = 1; i <= intentos; i++) {
    try {
      const data = await api(env, 'POST', `/browsers/${profileId}`);
      return data.webSocketDebuggerUrl;
    } catch (err) {
      console.log(`    (intento ${i} de abrir el perfil fallido: ${err.message})`);
      if (i === intentos) throw err;
      await esperar(5000);
    }
  }
}

/**
 * Conecta a un perfil que YA tiene que estar abierto, sin abrirlo. Devuelve
 * null si no lo esta: es la forma de notar que cerraron el navegador a mano a
 * mitad del flujo. Los pasos de en medio usan esta, no conectar(), para no
 * resucitar un navegador que la persona cerro a proposito.
 */
export async function conectarSiAbierto(profileId) {
  const env = cargarEnv();
  let ws = null;
  try {
    const ya = await api(env, 'GET', `/browsers/${profileId}/debugger`);
    ws = ya ? (typeof ya === 'string' ? ya : ya.webSocketDebuggerUrl) : null;
  } catch {
    ws = null;
  }
  if (!ws) return null;
  try {
    const browser = await puppeteer.connect({ browserWSEndpoint: ws, defaultViewport: null });
    const paginas = await browser.pages();
    const page = paginas.length ? paginas[0] : await browser.newPage();
    return { env, browser, page };
  } catch {
    return null;
  }
}

/**
 * Salida unica para "el navegador ya no esta". El orquestador la reconoce por
 * ESTADO:NAVEGADOR_CERRADO y arranca un perfil NUEVO con OTRO proxy, en vez de
 * dar vueltas contra un navegador que ya no existe.
 */
export function salirNavegadorCerrado(motivo) {
  console.log(`[X] el navegador del perfil ya no esta abierto (${motivo})`);
  console.log('ESTADO:NAVEGADOR_CERRADO');
  process.exit(7);
}

/** Conecta al perfil y devuelve { env, browser, page } (pestana activa). */
export async function conectar(profileId) {
  const env = cargarEnv();
  const wsUrl = await arrancarNavegador(env, profileId);
  const browser = await puppeteer.connect({ browserWSEndpoint: wsUrl, defaultViewport: null });
  const paginas = await browser.pages();
  const page = paginas.length ? paginas[0] : await browser.newPage();
  return { env, browser, page };
}

// -------------------------------------------------------------------- texto
/** innerText de TODOS los frames (el modal de AliExpress a veces va en iframe). */
export async function textoDeTodo(page) {
  const partes = [];
  for (const frame of page.frames()) {
    try {
      partes.push(await frame.evaluate(() => document.body?.innerText || ''));
    } catch { /* frame navegando */ }
  }
  return partes.join('\n');
}

// ------------------------------------------------------------------ captcha
// El servidor mete una verificacion anti-bot (iframe "punish" con reCAPTCHA o
// el deslizador de AliExpress): esa la resuelve una PERSONA en la ventana.
//
// OJO, esto era EL BUG: la version vieja daba por "hay captcha" cualquier
// iframe punish/recaptcha de >=200x200 que estuviera en el DOM. Tras resolver
// el desafio, AliExpress NO borra ese iframe: lo deja oculto (opacity:0 /
// visibility:hidden / fuera de pantalla), que conserva su tamano. Resultado:
// el bot se quedaba esperando los 240 s completos con el captcha ya resuelto,
// al cabo de los cuales el modal ya se habia cerrado solo -> "no aparece el
// boton Continuar" (y era verdad: ya no habia modal) y el orquestador cerraba
// el navegador. Ahora se exige que este visible DE VERDAD y encima de todo.
// El desafio de AliExpress NO siempre es grande: muchas veces es un recuadro
// PEQUENO que se monta al terminar de cargar la pagina, o justo encima del
// modal del correo despues de pulsar "Registrarse". Con el minimo de 200px no
// se veia, el bot seguia clicando debajo y el paso acababa en un "error" que
// no era tal. Ahora el minimo baja a 60px y lo que descarta los widgets de
// fondo es la comprobacion de visibilidad real, no el tamano.
const DETECTOR_CAPTCHA = () => {
  const dentroDeVista = (r) =>
    r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth;

  const estiloVisible = (el) => {
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const s = getComputedStyle(n);
      if (s.display === 'none' || s.visibility === 'hidden') return false;
      if (Number(s.opacity) === 0) return false;
    }
    return true;
  };

  // Visible DE VERDAD: con tamano, dentro de la pantalla, sin padres ocultos
  // y encima de todo (si algo lo tapa, no es un desafio para el humano).
  const visibleDeVerdad = (el, minimo) => {
    const r = el.getBoundingClientRect();
    if (r.width < minimo || r.height < minimo) return false;
    if (!dentroDeVista(r)) return false;
    if (!estiloVisible(el)) return false;
    const x = Math.min(Math.max(r.x + r.width / 2, 1), innerWidth - 1);
    const y = Math.min(Math.max(r.y + r.height / 2, 1), innerHeight - 1);
    const encima = document.elementFromPoint(x, y);
    return !!encima && (encima === el || el.contains(encima) || encima.contains(el));
  };

  // 1) El desafio en un iframe.
  for (const f of document.querySelectorAll('iframe')) {
    const src = f.src || '';
    if (/recaptcha/i.test(src)) {
      // reCAPTCHA: se pide grande para no confundirlo con su chapa de
      // "protegido por reCAPTCHA" (256x60), que esta siempre y no es un reto.
      if (visibleDeVerdad(f, 150)) return `recaptcha ${src.slice(0, 60)}`;
    } else if (/punish|baxia|nocaptcha|_nc_|captcha|slide/i.test(src)) {
      if (visibleDeVerdad(f, 60)) return `iframe ${src.slice(0, 60)}`;
    }
  }

  // 2) El desafio SIN iframe: el deslizador va en divs propios de AliExpress.
  const CAJAS = '.baxia-dialog, .baxia-punish, #baxia-dialog, .nc-container,'
    + ' .nc_wrapper, [class*="nocaptcha" i], [id*="nocaptcha" i],'
    + ' [class*="punish" i], [id*="punish" i], [class*="captcha" i]';
  for (const el of document.querySelectorAll(CAJAS)) {
    if (visibleDeVerdad(el, 60)) {
      return `caja ${(el.id || el.className || el.tagName).toString().slice(0, 50)}`;
    }
  }

  // 3) Por texto. innerText solo trae lo RENDERIZADO, asi que ya filtra lo
  //    oculto; las frases son completas para no saltar con un carrusel.
  const t = document.body?.innerText || '';
  const m = t.match(
    /check if you are a robot|not a robot|verificaci[oó]n de seguridad|security check/i
  ) || t.match(
    /desliza para verificar|desliza el control|arrastra el control|slide (?:right )?to verify|mant[eé]n pulsado|press and hold/i
  );
  return m ? `texto "${m[0]}"` : null;
};

/**
 * Motivo del captcha visible, o null si no hay ninguno.
 *
 * OJO con el try/catch: frame.evaluate() de puppeteer lanza DE FORMA SINCRONA
 * ("Attempted to use detached Frame") cuando el frame se desprende mientras la
 * pagina cambia. Un .catch() encadenado NO lo atrapa, porque el error salta
 * antes de que exista la promesa: eso reventaba el paso entero con una traza
 * de puppeteer. Hay que envolver la llamada, no la promesa.
 */
export async function motivoCaptcha(page) {
  let frames = [];
  try {
    frames = page.frames();
  } catch {
    return null; // la pagina ya no esta
  }
  for (const frame of frames) {
    try {
      const motivo = await frame.evaluate(DETECTOR_CAPTCHA);
      if (motivo) return motivo;
    } catch { /* frame desprendido o navegando: se prueba el siguiente */ }
  }
  return null;
}

// Pagina de desbloqueo por SMS: AliExpress manda aqui a las cuentas que nacen
// capadas ("Utilice el codigo de verificacion de SMS para verificar... para
// verificar y desbloquear su cuenta"). Hace falta un telefono, asi que la
// cuenta es SEMI-BLOQUEADA y no hay nada mas que intentar con ese correo.
const URL_DESBLOQUEO = /new-account-punish-appeal|punish-appeal|identityScene=RELEASE_/i;
const TEXTO_DESBLOQUEO =
  /c[oó]digo de verificaci[oó]n de SMS|verificar y desbloquear su cuenta|desbloquear su cuenta|unlock your account|SMS verification code to verify/i;

/** Estamos en la pagina que pide un telefono para desbloquear la cuenta? */
export async function enPaginaDesbloqueo(page) {
  try {
    if (URL_DESBLOQUEO.test(page.url())) return true;
  } catch {
    return false;
  }
  return TEXTO_DESBLOQUEO.test(await textoDeTodo(page));
}

/**
 * Espera a que una persona resuelva el captcha. Devuelve true si no hay (o
 * dejo de haber) y false si sigue ahi al agotarse el plazo.
 */
export async function esperarCaptcha(page, segundosMax = 240) {
  let avisado = false;
  const inicio = Date.now();
  let ultimoAviso = 0;
  while (Date.now() - inicio < segundosMax * 1000) {
    const motivo = await motivoCaptcha(page);
    if (!motivo) {
      if (avisado) {
        console.log(`    captcha resuelto en ${Math.round((Date.now() - inicio) / 1000)}s; continuando...`);
      }
      return true;
    }
    if (!avisado) {
      console.log(`    !! verificacion anti-bot a la vista (${motivo})`);
      console.log(`       RESUELVELA A MANO en la ventana del navegador (espero hasta ${segundosMax}s)`);
      avisado = true;
      ultimoAviso = Date.now();
    } else if (Date.now() - ultimoAviso > 30000) {
      console.log(`       ...sigo esperando el captcha (${Math.round((Date.now() - inicio) / 1000)}s)`);
      ultimoAviso = Date.now();
    }
    await esperar(2000);
  }
  console.log(`    [!] el captcha seguia visible tras ${segundosMax}s`);
  return false;
}

// ------------------------------------------------------------------- sesion
/** Hay sesion iniciada? (el header saluda: "Hola, <usuario>" / "Mi Cuenta") */
export async function haySesion(page, segundos = 15) {
  const listo = await page
    .waitForSelector(SEL_CUENTA_ANY, { timeout: segundos * 1000 })
    .then(() => true)
    .catch(() => false);
  if (!listo) return false; // widget ausente (pagina a medias) = NO logueado
  return seguro(
    () =>
      page.evaluate((sel) => {
        const c = document.querySelector(sel);
        if (!c) return false;
        return /Hola,\s*\S|Mi Cuenta|Cerrar sesi[oó]n/i.test((c.textContent || '').trim());
      }, SEL_CUENTA_ANY),
    false
  );
}

// ------------------------------------------------------- popups y avisos
/** Esta el modal de registro/inicio de sesion en la pagina (abierto o cargando)? */
export async function hayModalAuth(page) {
  let frames = [];
  try {
    frames = page.frames();
  } catch {
    return false;
  }
  for (const frame of frames) {
    // Igual que en motivoCaptcha: evaluate() puede lanzar sincronamente si el
    // frame se desprende, asi que la llamada va dentro del try.
    try {
      const hay = await frame.evaluate((sel) => {
        const vis = (el) => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
        if ([...document.querySelectorAll(sel)].some(vis)) return true;
        const t = document.body?.innerText || '';
        return /^Reg[ií]strate\s*\/\s*Inicia sesi[oó]n/m.test(t)
          || /^Reg[ií]strate\s*$/m.test(t)
          || /^Inicia sesi[oó]n\s*$/m.test(t);
      }, SEL_EMAIL);
      if (hay) return true;
    } catch { /* frame desprendido o navegando */ }
  }
  return false;
}

/** Cierra modales promocionales (fm-dialog): roban los clicks. */
export async function cerrarPopups(page) {
  if (await motivoCaptcha(page)) return 0;   // con captcha encima NO se clica
  if (await hayModalAuth(page)) return 0;    // su X coincide con el selector
  let cerrados = 0;
  for (let ronda = 0; ronda < 4; ronda++) {
    const boton = await seguro(
      () => page.$('.fm-dialog [class*="close" i], .nfm-dialog-container [class*="close" i]'),
      null
    );
    if (!boton) break;
    const caja = await boton.boundingBox().catch(() => null);
    if (!caja) break;
    await page.mouse.click(caja.x + caja.width / 2, caja.y + caja.height / 2);
    cerrados++;
    await esperar(1200);
  }
  return cerrados;
}

/** Quita el aviso de cookies, que tapa media pantalla. */
export async function cerrarCookies(page) {
  if (await motivoCaptcha(page)) return null;
  for (const texto of ['Más tarde', 'Later', 'Rechazar cookies', 'Reject cookies',
    'Aceptar cookies', 'Accept cookies']) {
    const el = await buscarPorTextoEnPagina(page, [texto]);
    if (!el) continue;
    const caja = await el.el.boundingBox().catch(() => null);
    if (!caja) continue;
    await page.mouse.click(caja.x + caja.width / 2, caja.y + caja.height / 2);
    console.log(`    aviso de cookies cerrado con "${texto}"`);
    await esperar(1200);
    return texto;
  }
  return null;
}

/** Cierra el aviso de notificaciones ("No permitir") y los promocionales. */
export async function cerrarAvisos(page) {
  if (await motivoCaptcha(page)) return;
  const el = await seguro(
    () =>
      page.evaluateHandle((fnVisible) => {
        const visible = eval(fnVisible);
        return [...document.querySelectorAll('button, [role="button"], a, div, span')]
          .filter(visible)
          .find((x) => /^(no permitir|ahora no|not now|later)$/i.test(x.textContent.trim())) || null;
      }, VISIBLE),
    null
  );
  const handle = el?.asElement();
  if (handle) {
    const caja = await handle.boundingBox().catch(() => null);
    if (caja) {
      await page.mouse.click(caja.x + caja.width / 2, caja.y + caja.height / 2);
      console.log('    aviso de notificaciones cerrado ("No permitir")');
      await esperar(800);
    }
  }
  if (el) await el.dispose().catch(() => {});
  await cerrarPopups(page);
}

// ------------------------------------------------------------------ clicks
export async function clickRatonReal(page, el) {
  const caja = await el.boundingBox().catch(() => null);
  if (!caja) {
    try {
      await el.click({ timeout: 5000 });
    } catch (err) {
      console.log(`    (click de respaldo fallo: ${err.message.split('\n')[0]})`);
    }
    return;
  }
  let cx = Math.round(caja.x + caja.width / 2);
  let cy = Math.round(caja.y + caja.height / 2);
  // Comprobar que el punto del click no este tapado por un aviso.
  for (let i = 0; i < 3; i++) {
    const tapa = await seguro(
      () =>
        page.evaluate(([x, y]) => {
          const e = document.elementFromPoint(x, y);
          return e ? (e.textContent || '').trim().slice(0, 50) : null;
        }, [cx, cy]),
      null
    );
    if (!tapa || !/notificaciones|permitir|cookie|feedback|suscribete/i.test(tapa)) break;
    console.log(`    click tapado por "${tapa.slice(0, 40)}"; cerrando avisos...`);
    await cerrarAvisos(page);
    await esperar(800);
  }
  // El modal se re-renderiza solo (React): entre localizar el boton y clicar,
  // puede haberse movido y el click caeria en el fondo. Se comprueba que el
  // punto siga encima del elemento y, si no, se recalcula una vez.
  for (let i = 0; i < 2; i++) {
    const acierta = await seguro(
      () =>
        el.evaluate((e, x, y) => {
          const o = e.ownerDocument.elementFromPoint(x, y);
          return !!o && (o === e || e.contains(o) || o.contains(e));
        }, cx, cy),
      true
    );
    if (acierta || i === 1) break;
    const nueva = await el.boundingBox().catch(() => null);
    if (!nueva) break;
    cx = Math.round(nueva.x + nueva.width / 2);
    cy = Math.round(nueva.y + nueva.height / 2);
    console.log('    (el boton se habia movido: punto de click recalculado)');
  }
  await page.mouse.move(cx, cy, { steps: 7 });
  await esperar(180);
  await page.mouse.down();
  await esperar(60);
  await page.mouse.up();
}

// --------------------------------------------------------------- busquedas
/** Busca en un frame concreto; devuelve el ElementHandle o null. */
async function buscarEnFrame(frame, fn, ...args) {
  let handle = null;
  try {
    handle = await frame.evaluateHandle(fn, ...args);
  } catch (err) {
    if (ERRORES_CDP.test(err.message)) return null;
    throw err;
  }
  const el = handle.asElement();
  if (el) return el;
  await handle.dispose().catch(() => {});
  return null;
}

/** Recorre TODOS los frames de la pagina; devuelve { frame, el } o null. */
export async function buscarEnFrames(page, fn, ...args) {
  for (const frame of page.frames()) {
    const el = await buscarEnFrame(frame, fn, ...args);
    if (el) return { frame, el };
  }
  return null;
}

const BUSCA_TEXTO = (textos, fnVisible) => {
  const visible = eval(fnVisible);
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const quiere = textos.map(norm);
  const candidatos = [
    ...document.querySelectorAll('span.cosmos-btn-inner-text, p[role="button"], [role="button"], button, a'),
  ];
  return candidatos.find((el) => quiere.includes(norm(el.textContent)) && visible(el)) || null;
};

/** Primer elemento tipo boton con alguno de esos textos (solo esta pagina). */
async function buscarPorTextoEnPagina(page, textos) {
  const el = await buscarEnFrame(page.mainFrame(), BUSCA_TEXTO, textos, VISIBLE);
  return el ? { frame: page.mainFrame(), el } : null;
}

/** Igual, pero mirando en todos los frames. */
export async function buscarPorTexto(page, textos) {
  return buscarEnFrames(page, BUSCA_TEXTO, textos, VISIBLE);
}

/** Abre el desplegable de cuenta del header (solo responde a eventos sinteticos). */
export async function abrirMenuCuenta(page) {
  const disparador = await seguro(() => page.$(SEL_CUENTA), null);
  if (!disparador) return false;
  const caja = await disparador.boundingBox().catch(() => null);
  if (caja) {
    await page.mouse.move(caja.x + caja.width / 2, caja.y + caja.height / 2, { steps: 8 });
  }
  await seguro(
    () =>
      disparador.evaluate((el) => {
        for (const tipo of ['pointerover', 'mouseover', 'pointerenter', 'mouseenter', 'mousemove']) {
          el.dispatchEvent(new MouseEvent(tipo, { bubbles: true, cancelable: true, view: window }));
        }
      }),
    null
  );
  await esperar(1500);
  return (await seguro(() => disparador.evaluate((el) => el.getAttribute('aria-expanded')), null)) === 'true';
}

// ---------------------------------------------------------------- capturas
/** Guarda una captura con nombre propio del fallo (antes se pisaban entre si). */
export async function captura(page, nombre) {
  const ruta = path.join(DIR, nombre);
  await page.screenshot({ path: ruta }).catch((err) => {
    console.log(`    (no se pudo guardar la captura: ${err.message.split('\n')[0]})`);
  });
  console.log(`    captura: ${nombre}`);
  return ruta;
}
