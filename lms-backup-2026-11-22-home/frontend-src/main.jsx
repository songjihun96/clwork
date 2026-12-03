import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { reportClientError } from "./lib/api";
import "./styles.css";
import "./site/site.css";

window.addEventListener("error", (e) => reportClientError(e.message, { file: e.filename, line: e.lineno }));
window.addEventListener("unhandledrejection", (e) => {
  const m = e.reason?.message || String(e.reason);
  if (!/서버에 연결할 수 없습니다|로그인/.test(m)) reportClientError(m, { kind: "promise" });
});

// PWA: 서비스 워커는 화면 껍데기와 오프라인 안내만 저장한다(영상은 저장하지 않는다).
if ("serviceWorker" in navigator && import.meta.env.PROD) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

createRoot(document.getElementById("root")).render(<StrictMode><App /></StrictMode>);
