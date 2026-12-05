/**
 * Comprueba si el navegador de un perfil tiene la sesion iniciada
 * (el header de cuenta muestra "Hola, <usuario>").
 *
 * Uso:  node chequear_sesion.mjs <profileId>
 * Imprime RESULT:LOGIN si hay sesion (sale en cuanto la ve) o RESULT:NO
 * tras esperarla hasta 60 s. No clica ni teclea nada: solo observa.
 */
import * as c from './comun.mjs';

const profileId = process.argv[2];
if (!profileId) {
  console.error('Uso: node chequear_sesion.mjs <profileId>');
  process.exit(1);
}

console.log(`[1] Observando el navegador del perfil ${profileId} (hasta 60 s)...`);
const sesion = await c.conectarSiAbierto(profileId);
if (!sesion) c.salirNavegadorCerrado('lo cerraron a mano o se cayo el perfil');
const { browser, page } = sesion;
// Si lo cierran a MITAD del paso, puppeteer lanza "Target closed" y seguro()
// lo tragaba: quedaba un fallo raro. Con esta marca el paso lo dice claro.
let navegadorCerrado = false;
browser.on('disconnected', () => { navegadorCerrado = true; });

const plazo = Date.now() + 60000;
while (Date.now() < plazo) {
  if (navegadorCerrado) c.salirNavegadorCerrado('se cerro mientras se observaba');
  if (await c.haySesion(page, 3)) {
    console.log('    sesion iniciada (el header saluda al usuario)');
    console.log('RESULT:LOGIN');
    browser.disconnect();
    process.exit(0);
  }
  await c.esperar(3000);
}
console.log('RESULT:NO');
browser.disconnect();
process.exit(1);
