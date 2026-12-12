"""US-16 시간대별·날짜별 좌석 사용 통계 — FR-A-03 (Could / 2 SP)"""

from datetime import datetime

import pytest

from app.models import ReservationStatus, Role


@pytest.fixture
def admin_headers(make_user, auth_headers):
    return auth_headers(make_user("admin", role=Role.ROLE_ADMIN))


def _stats(client, headers, start, end):
    return client.get("/api/admin/statistics", params={"from": start, "to": end}, headers=headers)


def test_us16_ac1_rate_for_used_day(
    client, db_session, policy, seats, make_user, make_reservation, admin_headers
):
    """Given 체크인 이력 When 기간 조회 Then 날짜별·시간대별 가동률(%)"""
    r = make_reservation(
        make_user(), seats[0], "10:00", "12:00", status=ReservationStatus.COMPLETED
    )
    r.checked_in_at = datetime(2026, 11, 20, 10, 0)
    r.ended_at = datetime(2026, 11, 20, 11, 0)
    db_session.commit()
    body = _stats(client, admin_headers, "2026-11-20", "2026-11-20").json()
    assert body["daily"][0]["utilization_rate"] > 0
    assert next(h for h in body["hourly"] if h["hour"] == 10)["utilization_rate"] > 0


def test_us16_ac2_invalid_period(client, policy, admin_headers):
    """Given 시작일 > 종료일 When 조회 Then 기간 설정 오류 안내"""
    res = _stats(client, admin_headers, "2026-11-21", "2026-11-20")
    assert res.status_code == 400 and res.json()["code"] == "INVALID_PERIOD"


def test_us16_ac3_no_data_is_zero(client, policy, seats, admin_headers):
    """Given 이용 기록 없음 When 조회 Then 오류 없이 0%"""
    body = _stats(client, admin_headers, "2026-11-20", "2026-11-21").json()
    assert all(d["utilization_rate"] == 0 for d in body["daily"])


def test_us16_rate_value_and_open_hours_only(
    client, db_session, policy, seats, make_user, make_reservation, admin_headers
):
    """D-54: 좌석 4석 × 운영 17시간(06~23시). 1석이 10:00~11:00 이용 → 하루 60 / (4×1020) = 1.5%,
    10시 = 60 / (4×60) = 25%. 운영 시간 밖 시간대는 목록에 없음"""
    r = make_reservation(
        make_user(), seats[0], "10:00", "12:00", status=ReservationStatus.COMPLETED
    )
    r.checked_in_at = datetime(2026, 11, 20, 10, 0)
    r.ended_at = datetime(2026, 11, 20, 11, 0)
    db_session.commit()
    body = _stats(client, admin_headers, "2026-11-20", "2026-11-20").json()
    assert body["daily"][0]["utilization_rate"] == 1.5
    hourly = {h["hour"]: h["utilization_rate"] for h in body["hourly"]}
    assert hourly[10] == 25.0 and hourly[11] == 0.0
    assert min(hourly) == 6 and max(hourly) == 22


def test_us16_in_use_counts_until_now_and_student_forbidden(
    client,
    clock,
    db_session,
    policy,
    seats,
    make_user,
    make_reservation,
    admin_headers,
    auth_headers,
):
    """사용 중(CHECKED_IN)은 지금까지만 집계, 학생은 403"""
    me = make_user()
    r = make_reservation(me, seats[0], "08:00", "12:00", status=ReservationStatus.CHECKED_IN)
    r.checked_in_at = datetime(2026, 11, 20, 8, 0)
    db_session.commit()  # clock = 09:00 → 60분만 이용
    body = _stats(client, admin_headers, "2026-11-20", "2026-11-20").json()
    hourly = {h["hour"]: h["utilization_rate"] for h in body["hourly"]}
    assert hourly[8] == 25.0 and hourly[9] == 0.0
    assert _stats(client, auth_headers(me), "2026-11-20", "2026-11-20").status_code == 403
