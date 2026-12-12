// US-11·13·14 학생 검색·강제 취소·이용 제한 관리.
const userSearch = document.getElementById("user-search");
const userTable = document.getElementById("user-table");
const userMessage = document.getElementById("user-message");
const userRetry = document.getElementById("user-retry");
const actionPanel = document.getElementById("user-action-panel");
const untilInput = document.getElementById("restriction-until");
const reasonInput = document.getElementById("admin-cancel-reason");
const accountLabels = { PENDING: "이메일 미인증", ACTIVE: "정상", LOCKED: "로그인 잠금" };
const statusLabels = { RESERVED: "예약됨", CHECKED_IN: "체크인 완료" };
const titles = {
  cancel: "예약 강제 취소", restrict: "이용 제한 설정", release: "이용 제한 해제", reset: "노쇼 횟수 초기화",
  grant: "관리자 권한 부여", revoke: "관리자 권한 회수", // US-17
};
const notices = {
  cancel: "선택한 예약을 취소하고 좌석을 반환합니다. 사용 중이면 이용도 종료합니다.",
  restrict: "선택한 날짜가 끝날 때까지 새 예약을 차단하고 시작 전 예약을 모두 취소합니다. 노쇼 횟수는 증가하지 않습니다.",
  release: "모든 활성 제한을 해제합니다. 노쇼 횟수는 유지되며 취소된 예약은 복구하지 않습니다.",
  reset: "노쇼 횟수만 0으로 바꾸고 이력은 보존합니다. 진행 중인 이용 제한은 유지됩니다.",
  grant: "이 계정에 관리자 권한을 부여합니다. 다음 요청부터 바로 관리자 기능을 쓸 수 있고, 학생 목록에서는 빠집니다.",
  revoke: "관리자 권한을 회수해 학생 권한으로 바꿉니다. 다음 요청부터 관리자 기능이 차단됩니다.",
};
// US-17: 관리자 목록·본인 계정 (본인 권한은 바꿀 수 없음, CANNOT_CHANGE_OWN_ROLE)
const adminTable = document.getElementById("admin-table");
const adminMessage = document.getElementById("admin-message");
let myUserId = null;
let userQuery = 0;
let actionTarget = null;
let mutating = false;
const displayTime = (value) => value.slice(0, 16).replace("T", " ");
function actionButton(label, callback) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn secondary small";
  button.textContent = label;
  button.addEventListener("click", callback);
  return button;
}
async function refreshUsers() {
  const query = ++userQuery;
  userMessage.textContent = "학생 목록을 불러오는 중입니다.";
  userTable.hidden = true;
  userRetry.hidden = true;
  try {
    const { items, message } = await api("/api/admin/users", { query: {
      // 처리 중 disabled 입력은 FormData에서 빠지므로 DOM의 값을 직접 읽는다.
      student_no: userSearch.elements.student_no.value.trim() || null,
      seat_number: userSearch.elements.seat_number.value.trim() || null,
    } });
    if (query !== userQuery) return;
    userTable.tBodies[0].replaceChildren();
    for (const user of items) {
      const row = userTable.tBodies[0].insertRow();
      for (const value of [user.student_no, user.email, accountLabels[user.account_status], user.no_show_count,
        user.restricted_until ? `${displayTime(user.restricted_until)}까지` : "없음"]) {
        row.insertCell().textContent = value ?? "—";
      }
      const reservations = row.insertCell();
      for (const reservation of user.reservations) {
        const entry = document.createElement("p");
        const summary = document.createElement("span");
        summary.textContent = `${reservation.seat_number} · ${displayTime(reservation.start_at)}~` +
          `${displayTime(reservation.end_at)} · ${statusLabels[reservation.status] || reservation.status} `;
        entry.append(summary, actionButton("강제 취소", () => openAction("cancel", user, reservation)));
        reservations.append(entry);
      }
      if (!user.reservations.length) reservations.textContent = "현재·예정 예약 없음";
      const controls = row.insertCell();
      for (const [label, mode] of [["제한 설정", "restrict"], ["제한 해제", "release"], ["노쇼 초기화", "reset"], ["관리자 권한 부여", "grant"]]) {
        const line = document.createElement("p");
        line.append(actionButton(label, () => openAction(mode, user)));
        controls.append(line);
      }
    }
    userMessage.textContent = items.length ? `학생 ${items.length}명` : message || "검색 결과가 없습니다.";
    userTable.hidden = items.length === 0;
  } catch (error) {
    if (query !== userQuery) return;
    userMessage.textContent = error.message || "학생 목록을 불러오지 못했습니다.";
    userRetry.hidden = false;
  }
}
function closeAction() {
  actionTarget = null;
  actionPanel.hidden = true;
}
function openAction(mode, user, reservation = null) {
  if (mutating) return;
  actionPanel.reset();
  actionTarget = { mode, user, reservation };
  document.getElementById("user-action-title").textContent = titles[mode];
  document.getElementById("user-action-summary").textContent = (user.student_no ? `학번 ${user.student_no}` : `ID ${user.login_id}`) +
    (reservation ? ` · ${reservation.seat_number} · ${displayTime(reservation.start_at)}` : "");
  document.getElementById("user-action-notice").textContent = notices[mode];
  document.getElementById("restriction-fields").hidden = mode !== "restrict";
  document.getElementById("admin-cancel-fields").hidden = mode !== "cancel";
  untilInput.disabled = mode !== "restrict";
  reasonInput.disabled = mode !== "cancel";
  const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(new Date());
  untilInput.min = today;
  untilInput.value = today;
  actionPanel.hidden = false;
  document.getElementById("user-action-confirm").focus();
  actionPanel.scrollIntoView({ block: "nearest" });
}
actionPanel.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!actionTarget || mutating || !actionPanel.reportValidity()) return;
  const { mode, user, reservation } = actionTarget;
  const base = `/api/admin/users/${user.id}`;
  const requests = {
    cancel: () => api(`/api/admin/reservations/${reservation.id}/cancel`, { method: "POST", body: {
      reason: reasonInput.value,
      detail: document.getElementById("admin-cancel-detail").value.trim() || null,
      apply_penalty: document.getElementById("admin-cancel-penalty").checked,
    } }),
    restrict: () => api(`${base}/restriction`, { method: "PUT", body: {
      until: untilInput.value,
      reason: document.getElementById("restriction-reason").value.trim() || null,
    } }),
    release: () => api(`${base}/restriction`, { method: "DELETE" }),
    reset: () => api(`${base}/no-shows/reset`, { method: "POST" }),
    grant: () => api(`${base}/role`, { method: "PUT", body: { role: "ROLE_ADMIN" } }),
    revoke: () => api(`${base}/role`, { method: "PUT", body: { role: "ROLE_STUDENT" } }),
  };
  mutating = true;
  ++userQuery; // 변경 전에 시작한 검색으로 화면을 덮어쓰지 않는다.
  const controls = Array.from(document.querySelectorAll(".container button, #user-search input, #user-action-panel input, #user-action-panel select"));
  const disabled = controls.map((control) => control.disabled);
  controls.forEach((control) => { control.disabled = true; });
  try {
    await requests[mode]();
    closeAction();
    toast("처리되었습니다.", true);
    await Promise.all([refreshUsers(), refreshAdmins()]);
  } catch (error) {
    toast(error.message || "처리하지 못했습니다.");
    if (error.status === 404 || error.status === 409) {
      closeAction();
      await refreshUsers();
    }
  } finally {
    controls.forEach((control, index) => { control.disabled = disabled[index]; });
    mutating = false;
  }
});
document.getElementById("user-action-close").addEventListener("click", closeAction);
userSearch.addEventListener("submit", (event) => {
  event.preventDefault();
  if (mutating) return;
  closeAction();
  refreshUsers();
});
userRetry.addEventListener("click", refreshUsers);

// ───────────── US-17 관리자 계정 목록 ─────────────
async function refreshAdmins() {
  try {
    const { items } = await api("/api/admin/users", { query: { role: "ROLE_ADMIN" } });
    adminTable.tBodies[0].replaceChildren();
    for (const admin of items) {
      const row = adminTable.tBodies[0].insertRow();
      row.insertCell().textContent = admin.login_id;
      row.insertCell().textContent = admin.name || "—";
      const control = row.insertCell();
      if (admin.id === myUserId) {
        control.textContent = "본인 계정";
      } else {
        control.append(actionButton("권한 회수", () => openAction("revoke", admin)));
      }
    }
    adminMessage.textContent = `관리자 ${items.length}명`;
    adminTable.hidden = items.length === 0;
  } catch (error) {
    adminMessage.textContent = error.message || "관리자 목록을 불러오지 못했습니다.";
  }
}

refreshUsers();
api("/api/auth/me").then((me) => { myUserId = me.id; }).catch(() => {}).finally(refreshAdmins);
