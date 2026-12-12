// US-16 이용 통계 (FR-A-03) — 시간대별·날짜별 가동률
// GET /api/admin/statistics?from=&to= → { daily: [{date, utilization_rate}], hourly: [{hour, utilization_rate}], message }
const statsForm = document.getElementById("stats-form");
const statsMessage = document.getElementById("stats-message");
const statsResult = document.getElementById("stats-result");
const kstDate = (offsetDays = 0) =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(new Date(Date.now() + offsetDays * 86400000));

function rateTable(title, rows, label) {
  const max = Math.max(...rows.map(([, rate]) => rate), 0);
  const section = document.createElement("section");
  const heading = document.createElement("h2");
  heading.textContent = title;
  const table = document.createElement("table");
  table.className = "reservation-table stats-table";
  table.innerHTML = `<thead><tr><th scope="col">${label}</th><th scope="col">가동률</th></tr></thead><tbody></tbody>`;
  for (const [name, rate] of rows) {
    const tr = table.tBodies[0].insertRow();
    tr.insertCell().textContent = name;
    const cell = tr.insertCell();
    const bar = document.createElement("span");
    bar.className = "stats-bar";
    // 막대는 표 안의 최댓값 대비 길이 (값 자체는 옆 숫자로 표시)
    bar.style.width = max > 0 ? `${(rate / max) * 160}px` : "0";
    const value = document.createElement("span");
    value.textContent = `${rate.toFixed(1)}%`;
    cell.append(bar, value);
  }
  section.append(heading, table);
  return section;
}

async function loadStatistics() {
  const from = statsForm.elements.from.value;
  const to = statsForm.elements.to.value;
  statsResult.replaceChildren();
  statsMessage.textContent = "통계를 불러오는 중입니다.";
  try {
    const data = await api("/api/admin/statistics", { query: { from, to } });
    statsResult.append(
      rateTable("날짜별 가동률", data.daily.map((d) => [d.date, d.utilization_rate]), "날짜"),
      rateTable(
        "시간대별 가동률 (기간 평균)",
        data.hourly.map((h) => [`${String(h.hour).padStart(2, "0")}:00~${String(h.hour + 1).padStart(2, "0")}:00`, h.utilization_rate]),
        "시간대",
      ),
    );
    statsMessage.textContent = data.message || `${from} ~ ${to} · 가동률 = 이용 좌석 시간 ÷ (운영 좌석 × 운영 시간)`;
  } catch (error) {
    statsMessage.textContent = error.message || "통계를 불러오지 못했습니다.";
  }
}

statsForm.elements.from.value = kstDate(-6);
statsForm.elements.to.value = kstDate(0);
statsForm.addEventListener("submit", (event) => {
  event.preventDefault();
  loadStatistics();
});
loadStatistics();
