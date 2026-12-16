// US-08 체크인 단말 — 학생이 내민 QR을 웹캠으로 읽어 체크인 (FR-C-02·03)
// D-30: 단말기 전용 계정(seed `kiosk`, ROLE_ADMIN)으로 로그인한 화면이 POST /api/reservations/{id}/check-in {token}
// D-31: 카메라 스캔만 (코드 직접 입력 없음). QR 해석은 jsQR(app/static/vendor/jsQR.js, Apache-2.0)
// QR 문자열 형식 (D-29, app/services/qr_service.py): "LSRS|r=<예약ID>|seat=<좌석>|t=<토큰>"
const kioskVideo = document.getElementById("kiosk-video");
const kioskCanvas = document.getElementById("kiosk-canvas");
const kioskMessage = document.getElementById("kiosk-message");
const kioskContext = kioskCanvas.getContext("2d", { willReadFrequently: true });

const RESULT_HOLD_MS = 3000; // 결과를 보여 주는 시간. 그동안은 스캔을 멈춘다
const SAME_CODE_IGNORE_MS = 5000; // 같은 QR을 계속 비추고 있어도 다시 보내지 않음

let busy = false;
let lastPayload = "";
let lastPayloadAt = 0;

function parseQrPayload(text) {
  const parts = String(text).trim().split("|");
  if (parts.length !== 4 || parts[0] !== "LSRS") return null;
  const fields = Object.fromEntries(parts.slice(1).map((p) => p.split("=", 2)));
  if (!/^\d+$/.test(fields.r || "") || !fields.t) return null;
  return { reservationId: Number(fields.r), seat: fields.seat, token: fields.t };
}

function showMessage(text, kind = "") {
  kioskMessage.textContent = text;
  kioskMessage.className = `seat-message kiosk-result ${kind}`.trim();
}

function waitingMessage() {
  showMessage("예약한 학생의 QR 코드를 카메라에 비춰 주세요.");
}

const hhmm = (iso) => String(iso).slice(11, 16);

async function submitCheckIn(payloadText) {
  const qr = parseQrPayload(payloadText);
  if (!qr) {
    showMessage("LSRS 체크인 QR이 아닙니다. 내 예약 화면의 QR을 보여 주세요.", "warn");
    return;
  }
  showMessage(`좌석 ${qr.seat} 체크인 확인 중…`);
  try {
    const r = await api(`/api/reservations/${qr.reservationId}/check-in`, {
      method: "POST",
      body: { token: qr.token },
    });
    showMessage(
      `체크인 완료 — 좌석 ${r.seat_number} (${hhmm(r.start_at)}~${hhmm(r.end_at)})`,
      "ok",
    );
  } catch (error) {
    // 서버 안내 문구를 그대로 표시 (INVALID_QR · ALREADY_CHECKED_IN · CHECKIN_WINDOW 등, US-08 AC2·3)
    if (error.status === 403) {
      showMessage("단말기 계정(kiosk)으로 로그인한 화면에서만 체크인할 수 있습니다.", "warn");
    } else {
      showMessage(error.message || "체크인하지 못했습니다. 다시 시도해 주세요.", "warn");
    }
  }
}

function scanFrame() {
  if (!busy && kioskVideo.readyState === kioskVideo.HAVE_ENOUGH_DATA) {
    const { videoWidth: w, videoHeight: h } = kioskVideo;
    kioskCanvas.width = w;
    kioskCanvas.height = h;
    kioskContext.drawImage(kioskVideo, 0, 0, w, h);
    const code = jsQR(kioskContext.getImageData(0, 0, w, h).data, w, h, {
      inversionAttempts: "dontInvert",
    });
    const now = Date.now();
    if (code && code.data && !(code.data === lastPayload && now - lastPayloadAt < SAME_CODE_IGNORE_MS)) {
      lastPayload = code.data;
      lastPayloadAt = now;
      busy = true;
      submitCheckIn(code.data).finally(() => {
        setTimeout(() => {
          busy = false;
          lastPayloadAt = Date.now(); // 결과 표시 후에도 같은 QR은 잠시 무시
          waitingMessage();
        }, RESULT_HOLD_MS);
      });
    }
  }
  requestAnimationFrame(scanFrame);
}

async function ensureTerminalAccount() {
  try {
    const me = await api("/api/auth/me", { redirectOnUnauthorized: false });
    if (me.role !== "ROLE_ADMIN") {
      showMessage("체크인 단말은 단말기 계정(kiosk)으로 로그인해야 합니다.", "warn");
      return false;
    }
    return true;
  } catch (error) {
    if (error.status === 401) {
      location.href = "/login";
      return false;
    }
    showMessage(error.message || "로그인 상태를 확인하지 못했습니다.", "warn");
    return false;
  }
}

async function startKiosk() {
  if (typeof jsQR !== "function") {
    showMessage("QR 인식 라이브러리를 불러오지 못했습니다 (static/vendor/jsQR.js).", "warn");
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    showMessage(
      "이 브라우저에서는 카메라를 쓸 수 없습니다. 서버 PC에서 http://localhost:8000/kiosk 로 열어 주세요 (HTTPS 또는 localhost 필요).",
      "warn",
    );
    return;
  }
  if (!(await ensureTerminalAccount())) return;
  // 체크인 가능 시간은 운영 정책 값 (명세 4.1 하드코딩 금지, D-32)
  api("/api/policies/current")
    .then((policy) => { document.getElementById("kiosk-window").textContent = `${policy.check_in_minutes}분`; })
    .catch(() => {});
  try {
    kioskVideo.srcObject = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: "environment" },
      audio: false,
    });
    await kioskVideo.play();
    waitingMessage();
    requestAnimationFrame(scanFrame);
  } catch (error) {
    const denied = error && (error.name === "NotAllowedError" || error.name === "SecurityError");
    showMessage(
      denied
        ? "카메라 권한이 거부되었습니다. 주소창의 카메라 권한을 허용한 뒤 새로고침해 주세요."
        : "카메라를 찾을 수 없습니다. 웹캠 연결을 확인해 주세요.",
      "warn",
    );
  }
}

startKiosk();
