/* Tidal Echo — service worker (offline shell + Web Push).
   IMPORTANT: bump CACHE on every front-end change, or installed clients keep the
   old shell (the precached index.html won't refresh until the SW reinstalls). */
const AI_NAME = "Émoi";
const CACHE = "emoi-v104-aions-sync";
const scopedPrefix = "emoi-v";
const PRECACHE = [
  "./aionshome/catalog.js",
  "./aionshome/chatroom-markdown.js",
  "./aionshome/emoi-bridge.js",
  "./aionshome/toy-ankni-ai.js",
  "./aionshome/toy-ankni-controller.js",
  "./aionshome/toy-ankni-protocol.js",
  "./aionshome/toy-ankni.html",
  "./aionshome/toy-ankni.js",
  "./aionshome/toy-navigation.js",
  "./aionshome/toy-pages.css",
  "./aionshome/toy-sosexy-protocol.js",
  "./aionshome/toy-sosexy.html",
  "./aionshome/toy-sosexy.js",
  "./aionshome/toy-svakom-ai.js",
  "./aionshome/toy-svakom-protocol.js",
  "./aionshome/toy-svakom-web-ble.js",
  "./aionshome/toy-svakom.html",
  "./aionshome/toy-svakom.js",
  "./aionshome/vendor/markdown-it-15.0.1.min.js",
  "./index.html", "./legacy-storage.js", "./styles.css", "./polish.css", "./emoi-archive-glass.css", "./emoi-phone.css", "./emoi-liquid.css", "./emoi-imessage.css", "./emoi-crystal.css", "./emoi-responsive.css", "./emoi-clear-home.css", "./emoi-beauty.css", "./assets/emoi-white-lilies.webp", "./assets/cherry-dusk.webp", "./assets/rain-glass.webp", "./assets/green-canopy.webp", "./emoi-wallpapers.js", "./emoi-phone.js", "./emoi-albums.js", "./emoi-avatars.js", "./emoi-chat-tools.js", "./emoi-imessage.js", "./emoi-whisper-device.js", "./emoi-optics.js", "./assets/emoi-wallpaper-1.webp", "./assets/emoi-wallpaper-2.webp", "./assets/emoi-wallpaper-3.webp", "./assets/emoi-phone-aura.svg", "./assets/emoi-archive-botanical.svg", "./assets/emoi-archive-nocturne.svg", "./connection.css", "./app.js", "./reading.js", "./emoi-reading-together.js", "./reading.css", "./checklist.js", "./checklist.css", "./cinema-bridge.js", "./cinema-notebook.js", "./cinema.js", "./cinema.css", "./relay-client.js", "./emoi-device-backup.js", "./emoi-usage.js", "./model-connections.js", "./emoi-contact-media.js", "./emoi-worldbooks.js", "./emoi-capabilities.js", "./emoi-qq.js", "./emoi-image-studio.js", "./emoi-guest-visits.js", "./rich-text.js", "./memory.js", "./native-memory.js", "./ombre-memory.js", "./continuity.js", "./wren-room.js", "./wren-room.css", "./xinchao-room.js", "./xinchao-room.css", "./living-context.js", "./living-context.css",
  "./emoi-aionshome.js", "./emoi-aion-art.css", "./emoi-art.css", "./emoi-spaces.js", "./emoi-sensors.js", "./emoi-reality.js", "./emoi-group-memory.js", "./emoi-owner-profile.js", "./emoi-art-pages.js", "./emoi-family.js", "./emoi-trip-memories.js", "./emoi-home-activities.js", "./emoi-composition.js", "./emoi-home-features.js", "./emoi-netease.js", "./emoi-home-social.js", "./emoi-health.js", "./emoi-research.js", "./emoi-funds.js",
  "./emoi-notifications.js", "./guestbook.html", "./guestbook.js", "./guestbook.css",
  "./assets/water-light.webp", "./assets/lily-water.webp",
  "./assets/water-light-thumb.webp", "./assets/lily-water-thumb.webp",
].map(path => {
  if(['./emoi-imessage.js','./emoi-imessage.css','./emoi-aionshome.js','./emoi-phone.js','./emoi-group-memory.js'].includes(path)) return path+'?v=104';
  if (['./emoi-imessage.css', './emoi-phone.js', './emoi-aionshome.js', './emoi-group-memory.js', './aionshome/catalog.js'].includes(path)) return path+'?v=103';
  if(path==='./cinema.js') return path+'?v=102';
  if (['./emoi-phone.js', './emoi-imessage.js', './emoi-aionshome.js', './emoi-imessage.css', './cinema.js'].includes(path)) return path+"?v=100";
  if (["./emoi-usage.js","./model-connections.js","./emoi-imessage.js","./emoi-phone.js","./emoi-imessage.css"].includes(path)) return path + "?v=99";
  if (["./cinema-bridge.js", "./cinema-notebook.js", "./cinema.js", "./cinema.css", "./relay-client.js"].includes(path)) return path + "?v=98.1";
  if(path.startsWith("./aionshome/") || ["./emoi-imessage.js", "./emoi-whisper-device.js", "./emoi-reality.js", "./emoi-family.js", "./emoi-imessage.css"].includes(path)) return path + "?v=98";
  if (["./emoi-imessage.js", "./emoi-phone.js"].includes(path)) return path + "?v=97";
  if (["./emoi-worldbooks.js", "./emoi-phone.js", "./emoi-art-pages.js", "./emoi-notifications.js"].includes(path)) return path + "?v=96.1";
  if (["./emoi-contact-media.js", "./emoi-image-studio.js", "./emoi-phone.js", "./emoi-spaces.js",
       "./emoi-worldbooks.js", "./emoi-home-social.js", "./emoi-home-features.js", "./emoi-health.js", "./emoi-research.js", "./emoi-funds.js"].includes(path)) return path + "?v=96";
  if (["./emoi-phone.js", "./emoi-art-pages.js", "./emoi-capabilities.js", "./emoi-worldbooks.js", "./emoi-qq.js", "./emoi-spaces.js", "./emoi-imessage.js", "./emoi-home-activities.js", "./emoi-family.js"].includes(path)) return path + "?v=95";
  if (["./emoi-imessage.css", "./emoi-imessage.js", "./emoi-phone.js", "./emoi-image-studio.js", "./emoi-guest-visits.js", "./emoi-worldbooks.js", "./emoi-contact-media.js", "./emoi-spaces.js"].includes(path)) return path + "?v=94";
  if (["./emoi-imessage.css", "./emoi-imessage.js", "./emoi-whisper-device.js", "./emoi-phone.js", "./emoi-chat-tools.js", "./relay-client.js"].includes(path)) return path + "?v=93";
  if (path === "./app.js" || path === "./emoi-aionshome.js") return path + "?v=91";
  if (path === "./guestbook.js" || path === "./guestbook.css") return path + "?v=45";
  return /\.(js|css)$/.test(path) ? path + "?v=89" : path;
});

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(PRECACHE.map(path => new Request(new URL(path, self.registration.scope), {cache:"reload"}))))
      .then(() => self.skipWaiting())
  );
});
self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((ks) => Promise.all(ks.filter((k) => k !== CACHE && k.startsWith(scopedPrefix)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.pathname.includes("/emoi/cinema/") || url.pathname.startsWith("/relay/") || url.pathname.startsWith("/ombre/") || e.request.headers.has("Authorization") || url.searchParams.has("token")) return;
  if (e.request.mode === "navigate") {
    e.respondWith((async () => {
      const page = /\/aionshome\/toy-(sosexy|ankni|svakom)\.html$/.test(url.pathname) ? e.request : url.pathname.endsWith("/guestbook.html") ? "./guestbook.html" : "./index.html";
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 6500);
      try {
        const response = await fetch(e.request, {cache:"reload", signal:controller.signal});
        if (response.ok) return response;
        const cache = await caches.open(CACHE);
        return await cache.match(page) || response;
      } catch (_) {
        const cache = await caches.open(CACHE);
        return await cache.match(page) || Response.error();
      } finally {
        clearTimeout(timer);
      }
    })());
    return;
  }
  if (e.request.method === "GET" && url.origin === location.origin) {
    e.respondWith((async () => {
      const cache = await caches.open(CACHE);
      const cached = await cache.match(e.request);
      if (cached) return cached;
      const response = await fetch(e.request);
      if (response.ok && !/\.(js|css)$/.test(url.pathname)) {
        try { await cache.put(e.request, response.clone()); } catch (_) {}
      }
      return response;
    })());
  }
});

// ── Web Push (VAPID) ──────────────────────────────
// The relay sends a push when the AI replies and no PWA tab is holding the stream;
// here we surface it on the lock screen.
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; }
  catch (_) { d = { body: (e.data && e.data.text && e.data.text()) || "" }; }
  const title = d.title || AI_NAME;                        // backend sends RELAY_AI_NAME as title
  const body  = d.body  || "你有一条新消息";
  const tag   = d.id ? ("companion-" + d.id) : "companion-msg";
  e.waitUntil(
    self.registration.showNotification(title, {
      body,
      tag,
      renotify: true,
      icon:  "./icon-192.png",
      badge: "./icon-192.png",
      vibrate: [80, 40, 80],
      data: { url: d.url || "./" },
    })
  );
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const target = (e.notification.data && e.notification.data.url) || "./";
  e.waitUntil(
    // matchAll only returns clients this SW controls (our own scope), so focus the first one.
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((cls) => {
      for (const c of cls) {
        if ("focus" in c){ c.postMessage({ type: "backfill" }); return c.focus(); }
      }
      return self.clients.openWindow ? self.clients.openWindow(target) : null;
    })
  );
});
