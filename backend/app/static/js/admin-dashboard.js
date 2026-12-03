// US-12 관리자 대시보드 (Sprint 2 스켈레톤) — 담당: US-12 담당자
// GET /api/admin/dashboard → { total_seats, in_use, waiting, remaining, utilization_rate, seats: [{seat_number, grid_row, grid_col, status: EMPTY|IN_USE|WAITING}] }
// TODO(US-12): 지표 채우기, 축소 그리드 그리기(3상태), 새로고침 버튼
// D-52 실시간 갱신: 30초마다 다시 조회 (setInterval), document.hidden이면 건너뛰고
//   visibilitychange로 돌아오면 즉시 조회. 마지막 갱신 시각(as_of)을 화면에 표시.
const DASHBOARD_REFRESH_MS = 30_000;
document.getElementById("dashboard-message").textContent = "대시보드는 아직 구현 중입니다 (US-12).";
