const refreshButton = document.getElementById("dashboard-refresh");
const dashboardMessage = document.getElementById("dashboard-message");
const dashboardGrid = document.getElementById("dashboard-grid");
const dashboardLabels = { EMPTY: "빈 좌석", IN_USE: "사용 중", WAITING: "체크인 대기" };

async function refreshDashboard() {
  if (document.hidden || refreshButton.disabled) return;
  refreshButton.disabled = true;
  try {
    const data = await api("/api/admin/dashboard");
    const seats = data.seats.map((seat) => {
      const cell = document.createElement("span");
      cell.className = "seat " + seat.status;
      cell.style.gridRow = seat.grid_row;
      cell.style.gridColumn = seat.grid_col;
      cell.textContent = seat.seat_number;
      cell.title = seat.seat_number + " · " + dashboardLabels[seat.status];
      cell.setAttribute("aria-label", cell.title);
      return cell;
    });
    dashboardGrid.replaceChildren(...seats);
    document.getElementById("metric-in-use").textContent = data.in_use + "명";
    document.getElementById("metric-remaining").textContent = data.remaining + "석";
    document.getElementById("metric-rate").textContent = data.utilization_rate.toFixed(1) + "%";
    document.getElementById("dashboard-as-of").textContent = data.as_of.slice(0, 19).replace("T", " ");
    dashboardMessage.textContent = seats.length ? "" : "운영 중인 좌석이 없습니다.";
  } catch (error) {
    dashboardMessage.textContent = error.message || "이용 현황을 불러오지 못했습니다.";
  } finally {
    refreshButton.disabled = false;
  }
}

let dashboardTimer;
function updateDashboardTimer() {
  clearInterval(dashboardTimer);
  if (document.hidden) return;
  refreshDashboard();
  dashboardTimer = setInterval(refreshDashboard, 30_000);
}

refreshButton.addEventListener("click", refreshDashboard);
document.addEventListener("visibilitychange", updateDashboardTimer);
updateDashboardTimer();
