// CSRF 토큰 쿠키 읽기 (D-02, app/core/csrf.py)
function getCookie(name) {
  const m = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
  return m ? decodeURIComponent(m[1]) : null;
}

// 공통 fetch 래퍼 — 모든 화면은 이 함수로 API를 호출한다.
// 서버 오류 형식: { code, message }  (docs/api-contract.md)
let refreshInFlight = null;

async function api(path, { method = "GET", body, query, redirectOnUnauthorized = true, retried = false } = {}) {
  const url = new URL(path, location.origin);
  if (query) Object.entries(query).forEach(([k, v]) => v != null && url.searchParams.set(k, v));
  const res = await fetch(url, {
    method,
    credentials: "same-origin", // HttpOnly 쿠키 자동 전송
    headers: {
      ...(body ? { "Content-Type": "application/json" } : {}),
      ...(method !== "GET" ? { "X-CSRF-Token": getCookie("csrf_token") ?? "" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  const protectedRequest = !path.startsWith("/api/auth/") ||
    ["/api/auth/me", "/api/auth/logout"].includes(path);
  if (res.status === 401 && protectedRequest && !retried && getCookie("csrf_token")) {
    if (!refreshInFlight) {
      refreshInFlight = api("/api/auth/refresh", {
        method: "POST", redirectOnUnauthorized: false,
      }).finally(() => { refreshInFlight = null; });
    }
    try {
      await refreshInFlight;
    } catch (error) {
      if (redirectOnUnauthorized && error.status === 401) location.href = "/login";
      throw error;
    }
    return api(path, { method, body, query, redirectOnUnauthorized, retried: true });
  }
  if (!res.ok) {
    const err = new Error(data?.message || `요청 실패 (${res.status})`);
    err.status = res.status;
    err.code = data?.code;
    err.data = data;
    if (redirectOnUnauthorized && res.status === 401) location.href = "/login";
    throw err;
  }
  return data;
}

function toast(message, ok = false) {
  const el = document.getElementById("toast");
  if (!el) return alert(message);
  el.textContent = message;
  el.className = ok ? "toast ok" : "toast";
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => (el.hidden = true), 4000);
}

// 예약 중복 전송 방지용 요청 키 (US-05)
const newRequestKey = () => crypto.randomUUID();

async function updateAuthNavigation() {
  const login = document.getElementById("nav-login");
  const logout = document.getElementById("nav-logout");
  if (!login || !logout) return;
  logout.addEventListener("click", async () => {
    logout.disabled = true;
    try {
      await api("/api/auth/logout", { method: "POST" });
      location.href = "/login";
    } catch (error) {
      toast(error.message || "로그아웃하지 못했습니다.");
      logout.disabled = false;
    }
  });
  if (!getCookie("csrf_token")) return;
  try {
    const user = await api("/api/auth/me", { redirectOnUnauthorized: false });
    const dashboard = document.getElementById("home-admin-dashboard");
    if (dashboard) dashboard.hidden = user.role !== "ROLE_ADMIN";
    login.hidden = true;
    logout.hidden = false;
  } catch (_) {
    login.hidden = false;
    logout.hidden = true;
  }
}
updateAuthNavigation();
