/**
 * PASO DEL CORREO.
 *
 * Abre el formulario de registro de AliExpress, escribe el correo de
 * correos.txt y pulsa "Continuar" hasta llegar al paso del codigo de 4
 * digitos.
 *
 * Todo el paso es UN SOLO BUCLE de rondas. Cada ronda hace siempre lo mismo,
 * mirando como esta la pagina AHORA (no como estaba hace un rato):
 *
 *   1. esperar a que no haya captcha        (lo resuelve una persona)
 *   2. si ya estamos en el paso del codigo  -> hecho
 *   3. asegurar el formulario con el campo Email (abrirlo si no esta)
 *   4. escribir el correo si no esta escrito
 *   5. esperar a que "Continuar" se habilite y darle UN click
 *   6. esperar el resultado (codigo, captcha o nada)
 *
 * Esto arregla el fallo de siempre: al resolver el captcha, AliExpress cierra
 * el modal; antes el script ya no sabia volver atras y moria con "no aparece
 * el boton Continuar" (y era cierto: no habia modal). Ahora la ronda siguiente
 * simplemente lo vuelve a abrir y reescribe el correo.
 *
 * Uso:  node escribir_correo.mjs <profileId> [numeroDeLinea]
 *       (el numero de linea empieza en 0; por defecto usa la primera)
 */
import fs from 'node:fs';
import path from 'node:path';
import * as c from './comun.mjs';

const CORREOS = path.join(c.DIR, 'correos.txt');
const TEXTOS_CONTINUAR = ['Continuar', 'Continue'];
const TEXTOS_REGISTRO = ['Registrarse', 'Register', 'Regístrate'];
const RONDAS = 4;
// Clicks por ronda: solo se repite el click si NO se registro (no envia codigo
// de mas); en cuanto la pagina reacciona se deja de clicar.
const CLICKS_POR_RONDA = 3;
const SEGUNDOS_CAPTCHA = 240;
// Tiempos del paso de "Continuar" (en milisegundos):
//   PAUSA_TRAS_CORREO  respiro entre teclear el correo y tocar el boton; la
//                      pagina valida el correo y habilita "Continuar" en ese
//                      rato, y clicar pegado al tecleo no entraba.
//   REACCION_CLICK     cuanto se mira si la pagina acuso el click antes de
//                      darlo por no registrado.
//   PAUSA_ENTRE_CLICKS respiro antes de repetir un click que no entro.
const PAUSA_TRAS_CORREO = 2500;
const REACCION_CLICK = 3000;
const PAUSA_ENTRE_CLICKS = 1500;

// --------------------------------------------------------------- busquedas
const BUSCA_EMAIL = (sel, fnVisible) => {
  const visible = eval(fnVisible);
  for (const parte of sel.split(', ')) {
    const el = [...document.querySelectorAll(parte)].find(visible);
    if (el) return el;
  }
  return null;
};

// Hay OTROS "Continuar" en la pagina (dialogos promocionales, cookies) que
// salen antes en el DOM y robaban el click: se prefiere el que cuelga del
// mismo contenedor que el campo Email.
const BUSCA_CONTINUAR = (textos, selEmail, fnVisible) => {
  const visible = eval(fnVisible);
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const quiere = textos.map(norm);
  const todos = [...document.querySelectorAll('span.cosmos-btn-inner-text, button, [role="button"]')]
    .filter((el) => quiere.includes(norm(el.textContent)) && visible(el));
  if (!todos.length) return null;
  const email = document.querySelector(selEmail);
  if (email) {
    for (let cont = email.parentElement; cont && cont !== document.body; cont = cont.parentElement) {
      const propio = todos.find((el) => cont.contains(el));
      if (propio) return propio;
    }
  }
  return todos[0];
};

/** El campo Email, en cualquier pestana y cualquier frame. */
async function localizarCampo(browser) {
  for (const page of await browser.pages()) {
    const hit = await c.seguro(
      () => c.buscarEnFrames(page, BUSCA_EMAIL, c.SEL_EMAIL, c.VISIBLE),
      null
    );
    if (hit) return { page, ...hit };
  }
  return null;
}

async function localizarContinuar(page) {
  return c.seguro(
    () => c.buscarEnFrames(page, BUSCA_CONTINUAR, TEXTOS_CONTINUAR, c.SEL_EMAIL, c.VISIBLE),
    null
  );
}

/** El boton esta gris (deshabilitado) hasta que la pagina valida el correo. */
async function estaHabilitado(el) {
  return c.seguro(
    () =>
      el.evaluate((e) => {
        const b = e.closest('button') || (e.tagName === 'BUTTON' ? e : null);
        if (!b) return true;
        return !b.disabled && b.getAttribute('aria-disabled') !== 'true';
      }),
    false
  );
}

/** Estamos ya en el paso del codigo de 4 digitos? */
async function enPasoCodigo(page) {
  const texto = await c.seguro(() => c.textoDeTodo(page), '');
  return /c[oó]digo de 4 d[ií]gitos|4-digit code/i.test(texto);
}

// ------------------------------------------------------------------ pasos
/** Un intento de abrir el modal de registro: menu de cuenta -> "Registrarse". */
async function abrirFormulario(page) {
  await page
    .waitForSelector(c.SEL_CUENTA_ANY, { timeout: 15000 })
    .catch(() => console.log('    (aviso: el widget de cuenta no aparecio)'));
  await c.seguro(() => c.cerrarPopups(page), null);
  await c.seguro(() => c.cerrarCookies(page), null);

  // Si el modal ya esta puesto (o cargando), NO volver a pulsar nada: su X
  // coincide con los selectores de cierre y se cerraria el que ya hay.
  if (await c.hayModalAuth(page)) {
    console.log('    el modal ya esta en la pagina: esperando a que cargue...');
    return;
  }

  const abierto = await c.seguro(() => c.abrirMenuCuenta(page), false);
  const boton = await c.seguro(() => c.buscarPorTexto(page, TEXTOS_REGISTRO), null);
  if (!boton) {
    console.log(`    menu de cuenta ${abierto ? 'abierto' : 'sin abrir'}; "Registrarse" no esta a la vista`);
    return;
  }
  console.log('    pulsando "Registrarse"...');
  await c.seguro(() => c.clickRatonReal(page, boton.el), null);

  // El captcha sale MUY a menudo justo aqui, montado encima del modal que
  // acaba de abrirse. Si se ignora, el bot teclea y clica debajo del desafio
  // y la ronda termina en un "error" que no lo es. Se espera antes de seguir.
  await c.esperar(1200);
  if (await c.motivoCaptcha(page)) await c.esperarCaptcha(page, SEGUNDOS_CAPTCHA);
}

/** Escribe el correo: Ctrl+V de verdad y, si falla, tecleado. */
async function escribirCorreo(page, el, correo) {
  try {
    await page.browserContext().overridePermissions(page.url(), ['clipboard-read', 'clipboard-write']);
    await page.evaluate((t) => navigator.clipboard.writeText(t), correo);
    await el.evaluate((e) => { e.focus(); e.select?.(); });
    await page.keyboard.down('Control');
    await page.keyboard.press('KeyV');
    await page.keyboard.up('Control');
    await c.esperar(600);
    if ((await el.evaluate((e) => e.value)) === correo) return 'pegado con Ctrl+V';
  } catch (err) {
    console.log(`    (Ctrl+V fallo: ${err.message.split('\n')[0]}; tecleando...)`);
  }
  await el.evaluate((e) => { e.focus(); e.select?.(); });
  await el.type(correo, { delay: 25 + Math.floor(Math.random() * 20) });
  if ((await el.evaluate((e) => e.value)) !== correo) {
    throw new Error(`el campo quedo con "${await el.evaluate((e) => e.value)}"`);
  }
  return 'tecleado';
}

/**
 * Hay señal de que el click SI entro? (el boton se va o se pone gris mientras
 * la pagina envia). Sirve para no esperar un minuto a un click que no llego a
 * registrarse: si el boton sigue ahi y clicable, no paso nada y se reintenta.
 */
async function senalDeEnvio(page) {
  const hit = await localizarContinuar(page);
  if (!hit) return true;                      // el boton ya no esta
  return !(await estaHabilitado(hit.el));     // gris = enviando
}

/** Espera a que "Continuar" se pueda clicar. Devuelve el boton, 'codigo' o null. */
async function esperarContinuarClicable(page, ms) {
  let plazo = Date.now() + ms;
  while (Date.now() < plazo) {
    if (await enPasoCodigo(page)) return 'codigo';
    if (await c.motivoCaptcha(page)) {
      // El tiempo del captcha no cuenta: tras resolverlo se dan ms limpios.
      await c.esperarCaptcha(page, SEGUNDOS_CAPTCHA);
      plazo = Date.now() + ms;
      continue;
    }
    const hit = await localizarContinuar(page);
    if (hit && (await estaHabilitado(hit.el))) return hit;
    await c.esperar(400);
  }
  return null;
}

/**
 * Tras el click: esperar al paso del codigo. Si sale el captcha se espera a
 * que lo resuelvan y se sigue esperando; si el modal desaparece, se corta
 * para que la ronda siguiente lo reabra.
 */
async function esperarAvance(page, segundos) {
  const plazo = Date.now() + segundos * 1000;
  let sinModal = 0;
  while (Date.now() < plazo) {
    if (await enPasoCodigo(page)) return true;
    if (await c.motivoCaptcha(page)) {
      await c.esperarCaptcha(page, SEGUNDOS_CAPTCHA);
      if (await enPasoCodigo(page)) return true;
      return false; // tras el captcha el modal suele reiniciarse: ronda nueva
    }
    // Al cambiar de paso el modal se re-renderiza y por un instante no esta:
    // solo se da por cerrado si falta tres comprobaciones seguidas.
    sinModal = (await c.hayModalAuth(page)) ? 0 : sinModal + 1;
    if (sinModal >= 3) {
      console.log('    el modal se cerro solo');
      return false;
    }
    await c.esperar(2000);
  }
  return false;
}

// --------------------------------------------------------------------- main
const profileId = process.argv[2];
if (!profileId) {
  console.error('Uso: node escribir_correo.mjs <profileId> [numeroDeLinea]');
  process.exit(1);
}
const lineaPedida = Number(process.argv[3] || 0);

const lineas = fs.readFileSync(CORREOS, 'utf8').split('\n').map((l) => l.trim()).filter(Boolean);
if (!lineas.length) throw new Error(`${CORREOS} no tiene ningun correo`);
if (lineaPedida >= lineas.length) {
  throw new Error(`pides la linea ${lineaPedida + 1} pero solo hay ${lineas.length}`);
}
const correo = lineas[lineaPedida];
console.log(`[1] Correo elegido (${lineaPedida + 1} de ${lineas.length}): ${correo}`);

console.log(`[2] Conectando al navegador del perfil ${profileId}...`);
const sesion = await c.conectarSiAbierto(profileId);
if (!sesion) c.salirNavegadorCerrado('lo cerraron a mano o se cayo el perfil');
const { browser, page } = sesion;
// Si lo cierran a MITAD del paso, puppeteer lanza "Target closed" y seguro()
// lo tragaba: quedaba un fallo raro. Con esta marca el paso lo dice claro.
let navegadorCerrado = false;
browser.on('disconnected', () => { navegadorCerrado = true; });

// Si ya hay sesion iniciada, no reintentar el registro sobre una cuenta viva.
if (await c.haySesion(page)) {
  console.log('    ya hay sesion iniciada en este navegador: no se registra nada');
  console.log('ESTADO:YA_LOGUEADO');
  browser.disconnect();
  process.exit(0);
}

let listo = false;
let huboFormulario = false;

for (let ronda = 1; ronda <= RONDAS && !listo; ronda++) {
  if (navegadorCerrado) c.salirNavegadorCerrado('se cerro durante el paso del correo');
  // Si AliExpress ya mando el navegador a la pagina de desbloqueo por SMS, el
  // formulario del correo no va a volver: insistir es gastar rondas.
  if (await c.enPaginaDesbloqueo(page)) {
    console.log('[X] la pagina pide un telefono para desbloquear la cuenta');
    console.log('ESTADO:SEMI_DESBLOQUEO');
    await c.captura(page, 'out_semibloqueada.png');
    browser.disconnect();
    process.exit(8);
  }
  console.log(`\n[3] Ronda ${ronda} de ${RONDAS}`);

  // 1. captcha primero: con el desafio puesto no se toca nada.
  await c.esperarCaptcha(page, SEGUNDOS_CAPTCHA);

  // 2. puede que la pagina ya haya avanzado sola.
  if (await enPasoCodigo(page)) {
    console.log('    la pagina ya esta en el paso del codigo');
    listo = true;
    break;
  }

  // 3. formulario con el campo Email.
  let sitio = await localizarCampo(browser);
  if (!sitio) {
    console.log('    sin campo Email a la vista: abriendo el formulario...');
    await abrirFormulario(page);
    // Sondeo corto: en cuanto el modal hidrata, el campo aparece. Si sale un
    // captcha, el plazo se REINICIA: lo que tarde una persona en resolverlo no
    // puede comerse el tiempo de espera del formulario (eso daba "errores"
    // que no lo eran).
    let intentos = 0;
    while (intentos < 20 && !sitio) {
      if (await c.motivoCaptcha(page)) {
        await c.esperarCaptcha(page, SEGUNDOS_CAPTCHA);
        intentos = 0;
        continue;
      }
      await c.esperar(1200);
      sitio = await localizarCampo(browser);
      intentos++;
    }
  }
  if (!sitio) {
    console.log('    el campo Email no aparecio en esta ronda');
    continue;
  }
  huboFormulario = true;
  const pag = sitio.page;
  console.log(`    campo encontrado (frame: ${sitio.frame.url().slice(0, 60) || 'principal'})`);

  // 4. correo escrito. Con el desafio encima no se teclea: el campo esta
  //    tapado y lo que se escriba se pierde.
  if (await c.motivoCaptcha(pag)) await c.esperarCaptcha(pag, SEGUNDOS_CAPTCHA);
  const actual = await c.seguro(() => sitio.el.evaluate((e) => e.value), null);
  if (actual === correo) {
    console.log('    el correo ya estaba escrito');
  } else {
    try {
      const como = await escribirCorreo(pag, sitio.el, correo);
      console.log(`    ${como}: "${correo}"`);
      // Respiro antes de tocar "Continuar": la pagina valida el correo al
      // perder el foco y tarda un poco en habilitar el boton. Clicar pegado
      // al tecleo es lo que hacia que el primer click no entrara.
      console.log(`    esperando ${PAUSA_TRAS_CORREO / 1000}s a que la pagina valide el correo...`);
      await c.esperar(PAUSA_TRAS_CORREO);
    } catch (err) {
      console.log(`    no se pudo escribir el correo: ${err.message.split('\n')[0]}`);
      continue;
    }
  }

  // 5 y 6. "Continuar" llega gris hasta que la pagina valida el correo: se
  //    espera a que lo habilite, se clica y se mira EN SEGUNDOS si el click
  //    entro (el boton se va o se pone gris). Un click que no se registro no
  //    envio ningun codigo, asi que se repite al momento en vez de perder la
  //    ronda esperando un minuto a que pase algo que no va a pasar.
  for (let clic = 1; clic <= CLICKS_POR_RONDA && !listo; clic++) {
    console.log(`    esperando a que la pagina habilite "Continuar"...`);
    const boton = await esperarContinuarClicable(pag, 25000);
    if (boton === 'codigo') { listo = true; break; }
    if (!boton) {
      console.log('    "Continuar" no llego a estar clicable');
      break;
    }

    console.log(`    click ${clic} con raton real en "Continuar"...`);
    await c.seguro(() => c.clickRatonReal(pag, boton.el), null);

    // Reaccion: unos pocos segundos para ver si la pagina se da por enterada
    // (el boton se va o se pone gris). Si no reacciona, el click no entro.
    let entro = false;
    const rapido = Date.now() + REACCION_CLICK;
    while (Date.now() < rapido) {
      if (await enPasoCodigo(pag)) { listo = true; break; }
      if (await c.motivoCaptcha(pag)) { entro = true; break; }
      if (await senalDeEnvio(pag)) { entro = true; break; }
      await c.esperar(300);
    }
    if (listo) break;

    if (!entro) {
      // Un click que no se registro no envio ningun codigo: se repite ya, solo
      // con un respiro corto para dar tiempo a que el boton quede listo.
      console.log('    el click no llego a registrarse (el boton sigue igual): repitiendo');
      await c.esperar(PAUSA_ENTRE_CLICKS);
      continue;
    }
    // El click entro: ahora si toca esperar al codigo (o al captcha).
    listo = await esperarAvance(pag, 45);
    if (!listo) break; // modal reiniciado: lo recoge la ronda siguiente
  }
  if (!listo) console.log('    la pagina no llego al paso del codigo; reintentando');
}

if (!listo) {
  if (navegadorCerrado) c.salirNavegadorCerrado('se cerro antes de terminar');
  if (!huboFormulario) {
    console.log('\n[X] No se pudo abrir el formulario de registro.');
    await c.captura(page, 'out_sin_formulario.png');
    browser.disconnect();
    process.exit(2);
  }
  console.log('\n[X] Tras varias rondas la pagina no llego al paso del codigo.');
  await c.captura(page, 'out_sin_continuar.png');
  browser.disconnect();
  process.exit(3);
}

console.log('\n[4] Paso del codigo alcanzado.');
console.log(`    url: ${page.url()}`);
console.log('ESTADO:CORREO_OK');

const mensajes = await c.seguro(
  () =>
    page.evaluate(() =>
      [...new Set(
        [...document.querySelectorAll('p, span, div')]
          .map((el) => el.textContent.trim())
          .filter((t) => t && t.length < 120
            && /error|inv[áa]lido|verificaci[oó]n|c[oó]digo|enviamos|enviado|ya est[áa]/i.test(t))
      )].slice(0, 8)
    ),
  []
);
if (mensajes.length) {
  console.log('    mensajes visibles en el modal:');
  mensajes.forEach((t) => console.log(`      - ${t}`));
}

await c.captura(page, 'out_continuar.png');
browser.disconnect();
console.log('\nListo. El navegador sigue abierto.');
