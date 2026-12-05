/**
 * PASO 1: abrir el perfil de Nstbrowser y dejar AliExpress cargado en espanol.
 *
 * Ya NO pulsa "Registrarse": de abrir el formulario se encarga el paso del
 * correo (escribir_correo.mjs), que sabe reabrirlo si el captcha lo cierra.
 * Antes lo hacian los dos y el modal abierto aqui llegaba muerto al paso
 * siguiente.
 *
 * Uso:  node abrir_aliexpress.mjs <profileId>
 *
 * Imprime ESTADO:YA_LOGUEADO si el navegador ya tenia sesion y
 * ESTADO:NAV_FALLO (salida 2) si el proxy no deja navegar.
 */
import * as c from './comun.mjs';

const URL_DESTINO = 'https://es.aliexpress.com/';

const profileId = process.argv[2];
if (!profileId) {
  console.error('Uso: node abrir_aliexpress.mjs <profileId>');
  process.exit(1);
}

console.log(`[1] Abriendo el perfil ${profileId}...`);
const { browser, page } = await c.conectar(profileId);

console.log(`[2] Navegando a ${URL_DESTINO} ...`);
// El pais del proxy decide el idioma del site: fijar la cookie de locale para
// que SIEMPRE venga en espanol (si no, los textos de los botones no cuadran).
try {
  await page.setCookie({
    name: 'aep_usuc_f',
    value: 'site=glo&c_tp=EUR&region=ES&b_locale=es_ES',
    domain: '.aliexpress.com',
    path: '/',
  });
} catch (err) {
  console.log(`    (aviso: no se pudo fijar la cookie de idioma: ${err.message})`);
}

try {
  await page.goto(URL_DESTINO, { waitUntil: 'domcontentloaded', timeout: 90000 });
} catch (err) {
  // Proxy muerto/saturado (tunnel, timeout...): fallo limpio y reintentable.
  console.log(`    [X] la navegacion fallo: ${err.message.split('\n')[0]}`);
  console.log('ESTADO:NAV_FALLO');
  browser.disconnect();
  process.exit(2);
}
await c.esperar(2000);
console.log(`    cargado: ${page.url()}`);
console.log(`    titulo : ${await page.title()}`);

// El captcha puede salir nada mas entrar: lo resuelve una persona.
await c.esperarCaptcha(page);

// El widget de cuenta del header tarda en renderizar con proxies lentos.
await page
  .waitForSelector(c.SEL_CUENTA_ANY, { timeout: 20000 })
  .then(() => console.log('    widget de cuenta del header presente'))
  .catch(() => console.log('    (aviso: el widget de cuenta no aparecio en 20s)'));

// Si el navegador ya tiene sesion (cuenta creada antes), no tocar nada.
if (await c.haySesion(page)) {
  console.log('    el navegador ya tiene sesion iniciada: NO se registra nada');
  console.log('ESTADO:YA_LOGUEADO');
  await c.captura(page, 'out_ya_logueado.png');
  browser.disconnect();
  process.exit(0);
}

console.log('[3] Cerrando modales promocionales y aviso de cookies...');
console.log(`    popups cerrados: ${await c.cerrarPopups(page)}`);
await c.cerrarCookies(page);

await c.captura(page, 'out_abierto.png');
browser.disconnect();
console.log('\nListo: AliExpress abierto y sin sesion. El navegador sigue abierto.');
