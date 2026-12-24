self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const paginas = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
    const mapa = paginas.find(pagina => pagina.url.startsWith(self.registration.scope));
    if (mapa) await mapa.focus();
    else await self.clients.openWindow(self.registration.scope);
  })());
});

self.addEventListener('push', event => {
  const aviso = event.data?.json() ?? {};
  event.waitUntil(self.registration.showNotification(aviso.titulo || 'Alerta del SMN', {body: aviso.mensaje || ''}));
});
