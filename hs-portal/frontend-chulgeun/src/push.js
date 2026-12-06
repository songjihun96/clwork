// 웹 푸시 구독(금요일 한 주 체크 알림 등). 메일·문자를 대신하지 않고 더하는 통로다.
// 서버에 VAPID 공개 키가 없으면(빈 글) 화면에서 푸시 버튼을 숨긴다.
import { api, request } from "./api.js";

export const pushSupported = () =>
  typeof window !== "undefined" && window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

/** 서버 공개 키. 못 받거나 미설정이면 "" */
export async function vapidKey() {
  try { return (await api.get("/push/vapid-key"))?.public_key || ""; } catch { return ""; }
}

function keyBytes(b64) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function registration() {
  return (await navigator.serviceWorker.getRegistration("/")) || navigator.serviceWorker.register("/sw.js", { scope: "/" });
}

/** 이 기기가 지금 구독 중인지 */
export async function isSubscribed() {
  if (!pushSupported()) return false;
  try {
    const reg = await navigator.serviceWorker.getRegistration("/");
    return !!(reg && (await reg.pushManager.getSubscription()));
  } catch { return false; }
}

/** 알림 허락을 받고 이 기기를 구독해 서버에 등록한다. 실패하면 사용자에게 보일 문장으로 throw. */
export async function subscribe(publicKey) {
  if (!pushSupported()) throw new Error("이 브라우저는 웹 푸시를 지원하지 않아요.");
  const perm = await Notification.requestPermission();
  if (perm !== "granted") throw new Error("브라우저 알림이 허락되지 않았어요. 브라우저 설정에서 알림을 허용해 주세요.");
  const reg = await registration();
  await navigator.serviceWorker.ready;
  let sub = await reg.pushManager.getSubscription();
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(publicKey) });
  const j = sub.toJSON();
  await api.post("/me/push", { subscription: { endpoint: j.endpoint, keys: { p256dh: j.keys?.p256dh, auth: j.keys?.auth } } });
}

/** 이 기기 구독을 끊고 서버에서도 지운다. */
export async function unsubscribe() {
  if (!pushSupported()) return;
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = reg && (await reg.pushManager.getSubscription());
  if (!sub) return;
  const endpoint = sub.endpoint;
  await sub.unsubscribe().catch(() => {});
  // 약속서는 본문 {endpoint}. 서버가 쿼리로 읽어도 되게 둘 다 보낸다.
  await request("/me/push", { method: "DELETE", body: { endpoint }, params: { endpoint } }).catch(() => {});
}
