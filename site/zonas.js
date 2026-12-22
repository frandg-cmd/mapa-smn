function cruzaLatitud(lat, y1, y2) {
  return (y1 > lat) !== (y2 > lat);
}

function cruce(lat, x1, y1, x2, y2) {
  return x1 + (lat - y1) * (x2 - x1) / (y2 - y1);
}

export function contiene(poligono, {lat, lng}) {
  let dentro = false;
  for (let i = 1; i < poligono.length; i++) {
    const [x1, y1] = poligono[i - 1], [x2, y2] = poligono[i];
    const producto = (lng - x1) * (y2 - y1) - (lat - y1) * (x2 - x1);
    if (Math.abs(producto) < 1e-10 &&
        lng >= Math.min(x1, x2) && lng <= Math.max(x1, x2) &&
        lat >= Math.min(y1, y2) && lat <= Math.max(y1, y2)) return true;
    if (cruzaLatitud(lat, y1, y2) && lng < cruce(lat, x1, y1, x2, y2)) dentro = !dentro;
  }
  return dentro;
}

export function puntoInterior(poligono) {
  const latitudes = poligono.map(([, lat]) => lat);
  const lat = (Math.min(...latitudes) + Math.max(...latitudes)) / 2;
  const cruces = [];
  for (let i = 1; i < poligono.length; i++) {
    const [x1, y1] = poligono[i - 1], [x2, y2] = poligono[i];
    if (cruzaLatitud(lat, y1, y2)) cruces.push(cruce(lat, x1, y1, x2, y2));
  }
  cruces.sort((a, b) => a - b);
  if (cruces.length < 2) return {lng: poligono[0][0], lat: poligono[0][1]};
  return {lat, lng: (cruces[0] + cruces[1]) / 2};
}

export async function buscarLocalidades(nombre, signal) {
  const normalizado = nombre.normalize('NFD').replace(/\p{Diacritic}/gu, '').trim().toLowerCase();
  if (['caba', 'capital federal', 'ciudad autonoma de buenos aires'].includes(normalizado)) {
    return [{id: 'localidad:caba', nombre: 'Ciudad Autónoma de Buenos Aires', lat: -34.61, lng: -58.44}];
  }
  const url = new URL('https://apis.datos.gob.ar/georef/api/v2.0/localidades');
  url.search = new URLSearchParams({nombre, provincia: '02,06', max: '10', campos: 'id,nombre,provincia.nombre,departamento.nombre,centroide'});
  const respuesta = await fetch(url, {signal});
  if (!respuesta.ok) throw Error('No se pudo consultar Georef');
  const {localidades} = await respuesta.json();
  if (!Array.isArray(localidades)) throw Error('Respuesta de Georef inválida');
  const vistos = new Set();
  return localidades.flatMap(localidad => {
    const {id, nombre, provincia, departamento, centroide} = localidad;
    if (!nombre || !id || !Number.isFinite(centroide?.lat) || !Number.isFinite(centroide?.lon)) return [];
    const contexto = [departamento?.nombre, provincia?.nombre].filter(parte => parte && parte !== nombre);
    const etiqueta = [nombre, ...contexto].join(' · ');
    if (vistos.has(etiqueta)) return [];
    vistos.add(etiqueta);
    return [{id: `localidad:${id}`, nombre: etiqueta, lat: centroide.lat, lng: centroide.lon}];
  });
}
