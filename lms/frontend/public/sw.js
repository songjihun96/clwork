// 화면 껍데기(HTML·JS·CSS)와 오프라인 안내만 저장한다.
// 영상·API 응답은 저장하지 않는다 — 권한이 필요한 학습 자료가 기기에 남지 않게.
// 이름을 바꾸면 옛 저장분이 지워진다(v1 은 배포 뒤 옛 index.html 을 붙잡아 흰 화면을 냈다).
const CACHE = "lms-shell-v2";
self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(["/offline.html", "/manifest.webmanifest", "/icon.svg"])));
  self.skipWaiting();
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/")) return;
  if (e.request.mode === "navigate") {
    // 페이지(index.html)는 늘 서버에 확인한다. 브라우저에 남은 옛 사본을 쓰면
    // 배포로 지워진 옛 화면 파일을 찾다가 흰 화면이 된다.
    e.respondWith(fetch(e.request, { cache: "no-cache" }).catch(() => caches.match("/offline.html")));
    return;
  }
  if (url.pathname.startsWith("/assets/")) {
    e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request).then((res) => {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(e.request, copy));
      return res;
    })));
  }
});
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data.json(); } catch { d = { title: "알림", body: e.data && e.data.text() }; }
  e.waitUntil(self.registration.showNotification(d.title || "알림", { body: d.body, icon: "/icon-192.png" }));
});
self.addEventListener("notificationclick", (e) => { e.notification.close(); e.waitUntil(clients.openWindow("/notifications")); });
