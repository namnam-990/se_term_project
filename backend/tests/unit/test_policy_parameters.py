"""명세서 4.1 유지보수성 — "코드 변경 없이 정책 파라미터만 수정하여 동작이 바뀌어야 한다."

관리자 정책 API(US-15)로 값만 바꾼 뒤, 그 값을 쓰는 모든 기능의 동작이 바뀌는지 확인한다.
(노쇼 기준 횟수·체크인 제한 시간·이용 제한 기간·예약 가능 기간·최대 이용 시간, D-45)
기준 시각 2026-11-20 09:00 (conftest clock).
"""

from datetime import datetime, timedelta

import pytest

from app.models import ReservationStatus, Role
from app.repositories.restriction_repository import find_active
from app.services.no_show_service import NoShowService
from app.services.qr_service import qr_token

CHANGED = {
    "exam_mode": False,
    "normal_days_ahead": 3,  # 기본 7 → 3
    "normal_max_hours": 2,  # 기본 4 → 2
    "exam_days_ahead": 1,
    "exam_max_hours": 3,
    "check_in_minutes": 20,  # 기본 15 → 20
    "no_show_threshold": 2,  # 기본 3 → 2
    "restriction_days": 5,  # 기본 3 → 5
}


@pytest.fixture
def admin_headers(make_user, auth_headers):
    return auth_headers(make_user("admin", role=Role.ROLE_ADMIN))


@pytest.fixture
def changed(client, policy, admin_headers):
    res = client.put("/api/admin/policies/current", json=CHANGED, headers=admin_headers)
    assert res.status_code == 200
    return res.json()


def _reserve(client, headers, seat_id, start, end):
    body = {"seat_id": seat_id, "start_at": start, "end_at": end}
    return client.post("/api/reservations", json=body, headers=headers)


def test_changed_policy_is_shown_to_students(client, changed, make_user, auth_headers):
    """FR-R-03: 학생 화면이 읽는 정책 값도 바로 바뀜"""
    body = client.get("/api/policies/current", headers=auth_headers(make_user())).json()
    assert (body["days_ahead"], body["max_hours"], body["check_in_minutes"]) == (3, 2, 20)


def test_booking_window_and_max_hours_follow_policy(
    client, changed, seats, make_user, auth_headers
):
    """예약 가능 기간 +3일·최대 2시간으로 바뀜 (기본값이었다면 둘 다 허용)"""
    h = auth_headers(make_user())
    ok = _reserve(client, h, seats[0].id, "2026-11-23T10:00:00", "2026-11-23T12:00:00")
    assert ok.status_code == 200
    late = _reserve(client, h, seats[1].id, "2026-11-24T10:00:00", "2026-11-24T11:00:00")
    assert late.status_code == 400 and late.json()["code"] == "OUT_OF_BOOKING_WINDOW"
    long = _reserve(client, h, seats[2].id, "2026-11-21T10:00:00", "2026-11-21T13:00:00")
    assert long.status_code == 400 and long.json()["code"] == "EXCEEDS_MAX_HOURS"


def test_check_in_window_follows_policy(
    client, clock, changed, seats, make_user, make_reservation, admin_headers
):
    """체크인 제한 시간 20분: 10:17 체크인 허용 (기본 15분이었다면 거부), 10:20 정각 거부"""
    a = make_reservation(make_user("202200001"), seats[0], "10:00", "12:00")
    b = make_reservation(make_user("202200002"), seats[1], "10:00", "12:00")
    clock.advance(hours=1, minutes=17)  # 10:17
    res = client.post(
        f"/api/reservations/{a.id}/check-in", json={"token": qr_token(a.id)}, headers=admin_headers
    )
    assert res.status_code == 200
    clock.advance(minutes=3)  # 10:20
    res = client.post(
        f"/api/reservations/{b.id}/check-in", json={"token": qr_token(b.id)}, headers=admin_headers
    )
    assert res.status_code == 409 and "20분" in res.json()["message"]


def test_no_show_deadline_threshold_and_days_follow_policy(
    clock, db_session, changed, seats, make_user, make_reservation
):
    """노쇼 판정 20분, 기준 2회, 제한 5일로 바뀜"""
    me = make_user()
    me.no_show_count = 1
    db_session.commit()
    r = make_reservation(me, seats[0], "10:00", "12:00")
    clock.advance(hours=1, minutes=17)  # 10:17 → 기본 15분이면 노쇼, 지금은 아직 아님
    assert NoShowService(db_session, clock).run() == 0
    clock.advance(minutes=3)  # 10:20 → 노쇼
    assert NoShowService(db_session, clock).run() == 1
    db_session.refresh(r)
    db_session.refresh(me)
    assert r.status == ReservationStatus.AUTO_CANCELLED and me.no_show_count == 2
    active = find_active(db_session, me.id, clock.now())  # 2회째 → 제한
    assert active.ends_at == datetime(2026, 11, 20, 10, 20) + timedelta(days=5)


def test_student_cancel_deadline_follows_policy(
    client, clock, changed, seats, make_user, auth_headers, make_reservation
):
    """학생 취소 마감(D-26)도 체크인 제한 시간을 따름: 10:17 취소 허용"""
    me = make_user()
    r = make_reservation(me, seats[0], "10:00", "12:00")
    clock.advance(hours=1, minutes=17)
    res = client.post(
        f"/api/reservations/{r.id}/cancel",
        json={"reason": "SCHEDULE_CHANGE"},
        headers=auth_headers(me),
    )
    assert res.status_code == 200
