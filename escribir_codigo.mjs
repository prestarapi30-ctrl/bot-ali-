/**
 * PASO DEL CODIGO: teclea el codigo de 4 digitos del correo y, si hace falta,
 * pulsa "Regístrate". El codigo lo saca antes leer_codigo.py.
 *
 * AliExpress NO pide contraseña en este flujo (la cuenta queda ligada al
 * correo), asi que cuentas_aliexpress.txt apunta SIN_PASSWORD.
 *
 * Uso:  node escribir_codigo.mjs <profileId> <codigo>
 */
import * as c from './comun.mjs';

const CAPTURA = 'out_codigo.png';
// Textos del boton final; el idioma depende del pais del proxy (ES y EN).
const LABELS = ['Regístrate', 'Register', 'Inicia sesión', 'Sign in'];

// ------------------------------------------------------------------- pasos
// Este script NO cierra nada: ni popups ni avisos ni el modal del codigo.

// Esta el modal en el paso del codigo de 4 digitos?
async function enPasoCodigo(page) {
  return /c[oó]digo de 4 d[ií]gitos|4-digit code/i.test(await c.textoDeTodo(page));
}

async function esperarPasoCodigo(page, segundos) {
  for (let t = 0; t < segundos; t++) {
    if (navegadorCerrado) c.salirNavegadorCerrado('se cerro durante el paso del codigo');
    if (await enPasoCodigo(page)) return true;
    await new Promise((r) => setTimeout(r, 1000));
  }
  return false;
}

// Primera casilla del codigo (o el input unico). Centro en coordenadas de
// viewport para click de raton real.
async function buscarCasilla(page) {
  for (const frame of page.frames()) {
    // evaluate() lanza sincronamente si el frame se desprende: va en try.
    let caja = null;
    try {
      caja = await frame.evaluate((fnVisible) => {
      const visible = eval(fnVisible);
      // ID REAL: <div class="_1Ww8k"><input type="text" class="z6zSC"
      //   autocomplete="one-time-code" pattern="[0-9]*" inputmode="numeric"> x4
      const sel = 'div._1Ww8k input.z6zSC, input[autocomplete="one-time-code"]';
      const els = [...document.querySelectorAll(sel)].filter(visible);
      if (!els.length) return null;
      const r = els[0].getBoundingClientRect();
      return { x: r.x + r.width / 2, y: r.y + r.height / 2, n: els.length };
      }, c.VISIBLE);
    } catch { /* frame desprendido o navegando */ }
    if (caja) return caja;
  }
  return null;
}

async function buscarCamposPassword(page) {
  for (const frame of page.frames()) {
    let cajas = [];
    try {
      cajas = await frame.evaluate((fnVisible) => {
      const visible = eval(fnVisible);
      return [...document.querySelectorAll('input[type="password"]')]
        .filter(visible)
        .map((el) => {
          const r = el.getBoundingClientRect();
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
        });
      }, c.VISIBLE);
    } catch { /* frame desprendido o navegando */ }
    if (cajas.length) return cajas;
  }
  return [];
}

// --------------------------------------------------------------------- main
const profileId = process.argv[2];
const codigo = process.argv[3];
if (!profileId || !codigo || !/^\d{4}$/.test(codigo)) {
  console.error('Uso: node escribir_codigo.mjs <profileId> <codigo4digitos>');
  process.exit(1);
}

console.log(`[1] Conectando al navegador del perfil ${profileId} (codigo ${codigo})...`);
const sesion = await c.conectarSiAbierto(profileId);
if (!sesion) c.salirNavegadorCerrado('lo cerraron a mano o se cayo el perfil');
const { browser, page } = sesion;
// Si lo cierran a MITAD del paso, puppeteer lanza "Target closed" y seguro()
// lo tragaba: quedaba un fallo raro. Con esta marca el paso lo dice claro.
let navegadorCerrado = false;
browser.on('disconnected', () => { navegadorCerrado = true; });

// Si ya hay sesion iniciada, no reintentar el registro sobre una cuenta viva.
const yaLogueado = await c.haySesion(page);
if (yaLogueado) {
  console.log('    ya hay sesion iniciada: no hay que teclear ningun codigo');
  console.log('RESULT:LOGIN');
  console.log('ESTADO:YA_LOGUEADO');
  browser.disconnect();
  process.exit(0);
}

console.log('[2] Esperando el paso del codigo de 4 digitos...');
// Este script NUNCA cierra popups: el modal del codigo no se toca.
if (!(await esperarPasoCodigo(page, 30))) {
  console.log('[X] El modal no esta en el paso del codigo. Captura del estado:');
  await c.captura(page, CAPTURA);
  console.log('    captura: out_codigo.png');
  console.log('    (si el modal se cerro, relanza escribir_correo.mjs primero)');
  browser.disconnect();
  process.exit(2);
}

// el correo registrado sale en el propio texto del paso ("enviado a ...")
const correoRegistro = (await c.textoDeTodo(page)).match(/[\w.+-]+@[\w.-]+\.\w+/)?.[0] ?? null;
console.log(`    correo registrado: ${correoRegistro ?? '(no aparece en la pagina)'}`);

console.log('[3] Buscando la primera casilla del codigo...');
await c.esperarCaptcha(page, 240);
const casilla = await buscarCasilla(page);
if (!casilla) {
  console.log('[X] No encontre la casilla. Captura guardada:');
  await c.captura(page, CAPTURA);
  browser.disconnect();
  process.exit(3);
}

await page.mouse.click(casilla.x, casilla.y);
await new Promise((r) => setTimeout(r, 200));
console.log(`[4] Tecleando el codigo (${casilla.n} casilla(s) detectadas)...`);
await page.keyboard.type(codigo, { delay: 70 });
await new Promise((r) => setTimeout(r, 500));

const valores = await page.evaluate(() =>
  [...document.querySelectorAll('input')]
    .filter((el) => el.getClientRects().length && el.value)
    .map((el) => el.value)
    .join('')
);
console.log(`    casillas: "${valores}" (esperado "${codigo}")`);
if (!valores.includes(codigo)) {
  console.log('[X] El codigo no quedo escrito. Captura guardada:');
  await c.captura(page, CAPTURA);
  browser.disconnect();
  process.exit(4);
}
console.log('ESTADO:PASO_CODIGO_OK');

// ------------------------------------------------------ validar o pulsar
// Tras teclear un codigo valido la pagina hace una de dos cosas:
//   a) lo valida y envia sola        -> no hay que pulsar nada
//   b) habilita el boton y espera el click
// Se decide por lo que hace la pagina, no por un tiempo fijo:
//   - la pagina avanzo (sesion, maintenance o ya no esta el paso del codigo) -> envio sola
//   - boton deshabilitado -> la pagina sigue verificando el codigo: esperar, no pulsar
//   - boton habilitado 5s seguidos y la pagina no avanza -> hace falta el click
const estadoCodigo = () =>
  page.evaluate((labels) => {
    const t = document.body?.innerText || '';
    const cuenta = document.querySelector('div.my-account--menuItem--1GDZChA, [class*="my-account"]');
    const vis = (el) => el.getClientRects().length && getComputedStyle(el).display !== 'none';
    const b = [...document.querySelectorAll('button')]
      .find((x) => vis(x) && labels.some((l) => (x.getAttribute('aria-label') || '').trim() === l));
    return {
      avanzo: /maintain/i.test(location.href)
        || /page under maintenance/i.test(t)
        || (!!cuenta && /Hola,\s*\S/i.test(cuenta.textContent || ''))
        || !/c[oó]digo de 4 d[ií]gitos|4-digit code/i.test(t)
        || [...document.querySelectorAll('input[type="password"]')].some((el) => el.getClientRects().length),
      habilitado: !!b && !b.disabled && b.getAttribute('aria-disabled') !== 'true',
    };
  }, LABELS).catch(() => null);

console.log('    comprobando si la pagina valida el codigo sola (no se pulsa nada)...');
let decision = null; // 'envio sola' | 'falta click'
let habilitadoDesde = 0;
const inicioValidar = Date.now();
while (Date.now() - inicioValidar < 45000 && !decision) {
  const st = await estadoCodigo();
  if (st) {
    if (st.avanzo) {
      decision = 'envio sola';
      break;
    }
    if (st.habilitado) {
      if (!habilitadoDesde) habilitadoDesde = Date.now();
      if (Date.now() - habilitadoDesde >= 5000) decision = 'falta click';
    } else {
      habilitadoDesde = 0; // deshabilitado o sin boton: la pagina sigue verificando
    }
  }
  if (!decision) await new Promise((r) => setTimeout(r, 1000));
}

if (decision === 'envio sola') {
  console.log('    la pagina envio sola: no se pulsa nada');
} else if (decision === 'falta click') {
  console.log('    el boton lleva 5s habilitado y la pagina no envia sola: hace falta el click');
  console.log('    esperando 2s antes del click...');
  // Margen re-comprobando: si la pagina envia sola mientras tanto, no pulsar.
  let envioSola = false;
  const hasta = Date.now() + 2000;
  while (Date.now() < hasta && !envioSola) {
    await new Promise((r) => setTimeout(r, 500));
    const st = await estadoCodigo();
    envioSola = !st || st.avanzo;
  }
  if (envioSola) {
    console.log('    la pagina envio sola mientras tanto: no se pulsa nada');
  } else {
    const botonFresco = await page.evaluateHandle((labels) => {
      const vis = (el) => el.getClientRects().length && getComputedStyle(el).display !== 'none';
      return [...document.querySelectorAll('button')]
        .find((x) => vis(x) && labels.some((l) => (x.getAttribute('aria-label') || '').trim() === l))
        || null;
    }, LABELS);
    const elFresco = botonFresco.asElement();
    if (!elFresco) {
      await botonFresco.dispose();
      console.log('    el boton desaparecio antes del click (la pagina avanzo sola): no se pulsa nada');
    } else {
      console.log('    click con raton real...');
      await c.clickRatonReal(page, elFresco);
    }
  }
} else {
  console.log('[X] Tras 45s la pagina no envio sola y el boton no se habilito (codigo rechazado/caducado). Captura:');
  await c.captura(page, CAPTURA);
  browser.disconnect();
  process.exit(5);
}

// Puede aparecer el robot-check (reCAPTCHA): lo resuelve una persona en la
// ventana visible; el script espera y sigue solo cuando desaparece.
await c.esperarCaptcha(page, 240);

// A partir de aqui el bot NO hace nada mas en la pagina: solo espera a ver
// si la cuenta se creo (sesion iniciada en el header) o no (maintenance).
console.log('    esperando a ver si la cuenta se creo (el bot no toca nada mas)...');
const estadoCuenta = () =>
  page.evaluate(() => {
    const t = document.body?.innerText || '';
    const cuenta = document.querySelector('div.my-account--menuItem--1GDZChA, [class*="my-account"]');
    return {
      maintain: /maintain/i.test(location.href) || /page under maintenance/i.test(t),
      sesion: !!cuenta && /Hola,\s*\S/i.test(cuenta.textContent || ''),
      pasoCodigo: /c[oó]digo de 4 d[ií]gitos|4-digit code/i.test(t),
    };
  }).catch(() => null);

// Se espera hasta 90s: mientras el inicio de sesion carga, el modal puede
// seguir mostrando el paso del codigo y el header tarda en saludar. No se
// corta antes por eso (daba por fallido un registro que si se habia creado
// y el bucle volvía a abrir el modal de registro).
const inicioEspera = Date.now();
while (Date.now() - inicioEspera < 90000) {
  if (navegadorCerrado) c.salirNavegadorCerrado('se cerro mientras se esperaba el alta');
  await new Promise((r) => setTimeout(r, 2000));
  await c.esperarCaptcha(page, 240);
  if (await c.enPaginaDesbloqueo(page)) break;  // pide telefono: SEMI
  const st = await estadoCuenta();
  if (!st) continue;
  // Solo termina con un resultado claro: sesion iniciada o maintenance.
  if (st.maintain || st.sesion) break;
}

console.log(`    url: ${page.url()}`);

// Veredicto final para el orquestador:
//   RESULT:MAINTAIN -> "Page under maintenance": cuenta BLOQUEADA
//   RESULT:LOGIN    -> la sesion quedo abierta (el header saluda al usuario)
//   RESULT:SEMI     -> tras validar el codigo la pagina vuelve al inicio SIN
//                      sesion y SIN maintenance: cuenta SEMI-BLOQUEADA (solo
//                      se desbloquea con un codigo de telefono), asi que el
//                      correo queda gastado y no tiene sentido reintentarlo
//   RESULT:CODE_ERR -> error visible con el codigo (expirado/incorrecto)
//   RESULT:SIN_SESION -> aun sin evidencia clara: se reintenta
const mirarVeredicto = () =>
  page.evaluate(() => {
    const url = location.href;
    const texto = document.body?.innerText || '';
    const cuenta = document.querySelector('div.my-account--menuItem--1GDZChA, [class*="my-account"]');
    const sesion = !!cuenta && /Hola,\s*\S/i.test(cuenta.textContent || '');
    const vis = (el) => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
    const modal = [...document.querySelectorAll(
      'input.cosmos-input[aria-label="Email"], input[autocomplete="username webauthn"],'
      + ' div._1Ww8k input.z6zSC, input[autocomplete="one-time-code"]'
    )].some(vis);
    return {
      maintain: /maintain/i.test(url) || /page under maintenance/i.test(texto),
      sesion,
      modal,
      codigoMal: /incorrecto|inv[áa]lido|expirad|caducad/i.test(texto),
      enInicio: /Identif[íi]cate\s*\/\s*Reg[íi]strate/.test(texto),
    };
  }).catch(() => null);

let veredicto = 'SIN_SESION';
let st = await mirarVeredicto();
// La pagina de desbloqueo por SMS no deja lugar a dudas: la cuenta nacio
// capada y pide un telefono. SEMI directo, sin los 12 s de confirmacion.
if (await c.enPaginaDesbloqueo(page)) {
  veredicto = 'SEMI';
  st = null;
}
if (st) {
  if (st.maintain) veredicto = 'MAINTAIN';
  else if (st.sesion) veredicto = 'LOGIN';
  else if (st.codigoMal && st.modal) veredicto = 'CODE_ERR';
  else if (st.enInicio && !st.modal) {
    // Candidata a SEMI: el modal desaparecio y quedo la home sin sesion. Se
    // confirma a los 12 s para no confundirlo con la pagina recargandose
    // justo mientras inicia la sesion.
    console.log('    sin sesion y sin modal: confirmando en 12s...');
    await c.esperar(12000);
    st = await mirarVeredicto();
    if (st && st.sesion) veredicto = 'LOGIN';
    else if (st && st.maintain) veredicto = 'MAINTAIN';
    else if (st && st.enInicio && !st.modal) veredicto = 'SEMI';
  }
}
console.log(`RESULT:${veredicto}`);
if (veredicto === 'SEMI') {
  console.log('    cuenta SEMI-BLOQUEADA (pide verificacion por telefono)');
}

const mensajes = await page.evaluate(() => {
  const textos = [...document.querySelectorAll('p, span, div')]
    .map((el) => el.textContent.trim())
    .filter((t) => t && t.length < 120 && /c[oó]digo|incorrecto|inv[áa]lido|expirad|caducad|error|verific|contrase|cuenta|bienvenid|inicia/i.test(t));
  return [...new Set(textos)].slice(0, 8);
});
if (mensajes.length) {
  console.log('    mensajes visibles:');
  mensajes.forEach((t) => console.log(`      - ${t}`));
}

await c.captura(page, CAPTURA);
console.log('[8] Captura guardada: out_codigo.png');

browser.disconnect();
console.log('\nListo. El navegador sigue abierto.');
