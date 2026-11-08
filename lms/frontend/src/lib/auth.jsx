// 로그인 상태와 기관 정보(브랜딩). 기관 색·이름은 여기서 화면 전체에 입힌다.
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, deviceId, setAuthLostHandler, tokens } from "./api";

const Ctx = createContext(null);

function applyBranding(t) {
  if (!t) return;
  const b = t.branding || {};
  if (b.primary_color) document.documentElement.style.setProperty("--brand", b.primary_color);
  if (b.theme && b.theme !== "auto") document.documentElement.dataset.theme = b.theme;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta && b.primary_color) meta.setAttribute("content", b.primary_color);
}

export function AuthProvider({ children }) {
  const [tenant, setTenant] = useState(null);
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);
  const [tenantError, setTenantError] = useState(null);
  const [lostReason, setLostReason] = useState(null);

  const load = useCallback(async () => {
    try {
      const t = await api.get("/api/auth/tenant");
      setTenant(t);
      applyBranding(t);
    } catch (e) {
      setTenantError(e);
    }
    if (tokens.get()) {
      try {
        const me = await api.get("/api/auth/me");
        setUser(me.user);
      } catch {
        tokens.set(null);
        setUser(null);
      }
    }
    setReady(true);
  }, []);

  useEffect(() => {
    setAuthLostHandler((e, platform) => {
      if (platform) { tokens.setPlatform(null); return; }
      tokens.set(null);
      setUser(null);
      // 다른 기기 로그인·강제 로그아웃처럼 사용자가 알아야 할 이유만 로그인 화면에 보여 준다
      if (e.code === "session_revoked") setLostReason(e.message);
    });
    load();
  }, [load]);

  const login = async (login_id, password) => {
    const r = await api.post("/api/auth/login", { login_id, password, device_id: deviceId(), device_label: navigator.userAgent.slice(0, 180) });
    tokens.set(r.token);
    setUser(r.user);
    setLostReason(null);
    return r.user;
  };
  const acceptToken = (token, u) => { tokens.set(token); setUser(u); setLostReason(null); };
  const logout = async () => {
    try { await api.post("/api/auth/logout"); } catch { /* 이미 만료 */ }
    tokens.set(null);
    setUser(null);
  };
  const refresh = async () => { const me = await api.get("/api/auth/me"); setUser(me.user); };
  const can = (...perms) => !!user && perms.some((p) => (user.permissions || []).includes(p));
  const isStaff = !!user && (user.permissions || []).length > 0;

  return (
    <Ctx.Provider value={{ tenant, user, ready, tenantError, lostReason, login, logout, refresh, acceptToken, can, isStaff, setTenant }}>
      {children}
    </Ctx.Provider>
  );
}

export const useAuth = () => useContext(Ctx);
