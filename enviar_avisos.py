"""Manda por Web Push las alertas nuevas de CABA, aunque el mapa esté cerrado.

Lee el secreto AVISOS_PUSH, que genera site/avisos-cerrado.html.
Nunca imprime la suscripción: los registros de GitHub Actions son públicos.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

ART = ZoneInfo('America/Argentina/Buenos_Aires')
ORIGEN = 'https://frandg-cmd.github.io'
NIVELES = {'Moderate': 'amarilla', 'Severe': 'naranja', 'Extreme': 'roja'}


def clave(item):
    # El SMN reemite con otro identificador e inicio: se avisa una vez por nivel y vencimiento.
    return '|'.join(str(item[k]) for k in ('category', 'severity', 'hail', 'expires'))


def hora(texto):
    return datetime.fromisoformat(texto).astimezone(ART).strftime('%d/%m %H:%M')


def mensaje(item):
    nivel = NIVELES.get(item['severity'])
    titulo = ('Alerta ' + nivel if nivel else 'Aviso') + (' · posible granizo' if item['hail'] else '')
    return {'titulo': titulo,
            'mensaje': f"{item['event']} en CABA · {hora(item['onset'])} a {hora(item['expires'])}"}


def avisar(feed, enviados, enviar, ahora):
    """Devuelve el registro actualizado; solo anota lo que se pudo enviar."""
    vigentes = {k: v for k, v in enviados.items() if datetime.fromisoformat(v) > ahora}
    if feed.get('stale'):
        return vigentes
    for item in feed['items']:
        vence = datetime.fromisoformat(item['expires'])
        if vence <= ahora or clave(item) in vigentes:
            continue
        enviar(mensaje(item), int((vence - ahora).total_seconds()))
        vigentes[clave(item)] = item['expires']
    return vigentes


def enviar_push(config, contenido, ttl):
    from pywebpush import webpush
    webpush(config['suscripcion'], json.dumps(contenido), vapid_private_key=config['clave'],
            vapid_claims={'sub': ORIGEN}, ttl=ttl, headers={'Urgency': 'high'}, timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prueba', action='store_true')
    args = parser.parse_args()
    secreto = os.environ.get('AVISOS_PUSH', '').strip()
    if not secreto:
        print('Sin secreto AVISOS_PUSH: no se envían avisos.')
        return 0
    registro = Path('avisos-enviados.json')
    enviados = json.loads(registro.read_text(encoding='utf-8')) if registro.exists() else {}
    try:
        config = json.loads(secreto)

        def enviar(contenido, ttl):
            enviar_push(config, contenido, ttl)
            print('Aviso enviado.')

        if args.prueba:
            enviar({'titulo': 'Prueba del mapa SMN', 'mensaje': 'Los avisos con el mapa cerrado funcionan.'}, 600)
        feed = json.loads(Path('site/feed.json').read_text(encoding='utf-8'))
        enviados = avisar(feed, enviados, enviar, datetime.now(timezone.utc))
    except Exception as error:
        # El texto de la excepción puede incluir la suscripción.
        codigo = getattr(getattr(error, 'response', None), 'status_code', '')
        print(f'No se pudo avisar: {type(error).__name__} {codigo}')
        return 1
    registro.write_text(json.dumps(enviados, sort_keys=True) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
