const preferencia = 'mapa-smn-notificaciones';
const historial = 'mapa-smn-notificaciones-enviadas';
const claveOpciones = 'mapa-smn-tipos-de-notificacion';
export const compatible = 'Notification' in window && 'serviceWorker' in navigator;
let registro;
const enCurso = new Set();
const enviadas = new Map();

function leer(clave) {
  try { return localStorage.getItem(clave); } catch { return null; }
}
function guardar(clave, valor) {
  try { localStorage.setItem(clave, valor); } catch { /* La preferencia dura esta visita. */ }
}
let preferida = leer(preferencia) === 'si';
const opciones = {granizo: true, tormentas: true, inicio: true, fin: false};
try {
  const guardadas = JSON.parse(leer(claveOpciones) || '{}');
  for (const nombre of Object.keys(opciones)) {
    if (typeof guardadas?.[nombre] === 'boolean') opciones[nombre] = guardadas[nombre];
  }
} catch { /* Se conservan los valores iniciales. */ }

export function seleccionada(nombre) {
  return opciones[nombre] === true;
}

export function configurar(nombre, valor) {
  if (!Object.hasOwn(opciones, nombre)) return;
  opciones[nombre] = valor;
  guardar(claveOpciones, JSON.stringify(opciones));
}
export function activa() {
  return compatible && preferida && Notification.permission === 'granted';
}

export async function alternar() {
  if (activa()) {
    preferida = false;
    guardar(preferencia, 'no');
    return 'Notificaciones desactivadas.';
  }
  const permiso = Notification.permission === 'default'
    ? await Notification.requestPermission() : Notification.permission;
  if (permiso !== 'granted') return 'Chrome requiere permiso para mostrar notificaciones.';
  await worker();
  preferida = true;
  guardar(preferencia, 'si');
  return 'Notificaciones activadas mientras el mapa esté abierto.';
}

function worker() {
  if (!registro) {
    registro = navigator.serviceWorker.register('./avisos-sw.js')
      .then(() => navigator.serviceWorker.ready)
      .catch(error => { registro = null; throw error; });
  }
  return registro;
}

function recuperar() {
  try {
    const lista = JSON.parse(leer(historial) || '[]');
    for (const [id, caduca] of lista) if (caduca > Date.now()) enviadas.set(id, caduca);
  } catch { /* Una preferencia dañada no bloquea nuevos avisos. */ }
}

export async function avisar({id, caduca, titulo, zonas, mensaje}) {
  if (!activa() || enCurso.has(id)) return;
  enCurso.add(id);
  try {
    const enviar = async () => {
      recuperar();
      if (enviadas.has(id) || !activa() || caduca <= Date.now()) return;
      const canal = await worker();
      if (!activa() || caduca <= Date.now()) return;
      await canal.showNotification(titulo, {body: `${mensaje}${zonas}.`, tag: id});
      enviadas.set(id, caduca);
      guardar(historial, JSON.stringify([...enviadas].filter(([, fin]) => fin > Date.now())));
    };
    if (navigator.locks) await navigator.locks.request('mapa-smn-notificar', enviar);
    else await enviar();
  } finally {
    enCurso.delete(id);
  }
}
