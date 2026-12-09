"""US-11·13·14·19: 검색 시각, 제한 이력, 권한과 트랜잭션 경계 회귀."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import (
    CancelOrigin,
    NoShowEvent,
    ReservationStatus,
    RestrictionSource,
    Role,
    UserRestriction,
)
from app.repositories.restriction_repository import find_active


@pytest.fixture
def admin(make_user):
    return make_user("admin", role=Role.ROLE_ADMIN)


@pytest.mark.parametrize("action", ["restrict", "release", "reset", "cancel", "search"])
def test_student_cannot_manage_students(client, make_user, auth_headers, action):
    headers = auth_headers(make_user())
    methods = {
        "restrict": ("PUT", "/api/admin/users/1/restriction", {"until": "2026-11-22"}),
        "release": ("DELETE", "/api/admin/users/1/restriction", None),
        "reset": ("POST", "/api/admin/users/1/no-shows/reset", None),
        "cancel": ("POST", "/api/admin/reservations/1/cancel", {"reason": "OTHER"}),
        "search": ("GET", "/api/admin/users", None),
    }
    method, path, body = methods[action]
    response = client.request(method, path, json=body, headers=headers)
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN_ROLE"


@pytest.mark.parametrize("target", ["missing", "admin"])
@pytest.mark.parametrize(
    "method,suffix,body",
    [
        ("PUT", "restriction", {"until": "2026-11-22"}),
        ("DELETE", "restriction", None),
        ("POST", "no-shows/reset", None),
    ],
)
def test_management_requires_student(client, auth_headers, admin, target, method, suffix, body):
    uid = admin.id if target == "admin" else 99999
    res = client.request(
        method, f"/api/admin/users/{uid}/{suffix}", json=body, headers=auth_headers(admin)
    )
    assert res.status_code == 404 and res.json()["code"] == "USER_NOT_FOUND"


def test_seat_search_excludes_past_tomorrow_and_cancelled(
    client, clock, seats, make_user, make_reservation, admin, auth_headers
):
    current, later, tomorrow, past, cancelled = [make_user(f"20220000{i}") for i in range(1, 6)]
    make_reservation(current, seats[0], "10:00", "11:00", status=ReservationStatus.CHECKED_IN)
    make_reservation(later, seats[0], "12:00", "13:00")
    make_reservation(later, seats[0], "14:00", "15:00")  # 학생 중복 표시 금지
    make_reservation(tomorrow, seats[0], "10:00", "11:00", day=21)
    make_reservation(past, seats[0], "09:00", "10:00", status=ReservationStatus.CHECKED_IN)
    make_reservation(cancelled, seats[0], "13:00", "14:00", status=ReservationStatus.CANCELLED)
    clock.advance(hours=1)  # 10:00: 종료와 같은 시각인 과거 이용 제외
    headers = auth_headers(admin)
    res = client.get("/api/admin/users", params={"seat_number": "A-01"}, headers=headers)
    assert [u["id"] for u in res.json()["items"]] == [current.id, later.id]
    both = client.get(
        "/api/admin/users",
        params={"seat_number": " A-01 ", "student_no": f" {later.student_no} "},
        headers=headers,
    )
    assert [u["id"] for u in both.json()["items"]] == [later.id]
    assert len(both.json()["items"][0]["reservations"]) == 2
    clock.advance(hours=1)  # 11:00: 체크인 상태여도 종료한 예약 제외(D-50)
    res = client.get("/api/admin/users", params={"seat_number": "A-01"}, headers=headers)
    assert [u["id"] for u in res.json()["items"]] == [later.id]


def test_manual_restriction_replaces_all_active_history_and_expires_at_midnight(
    client, clock, db_session, admin, make_user, auth_headers
):
    user = make_user()
    old = [
        UserRestriction(
            user_id=user.id,
            starts_at=clock.now(),
            ends_at=clock.now() + timedelta(days=days),
            source=RestrictionSource.AUTO_NO_SHOW,
        )
        for days in (3, 5)
    ]
    db_session.add_all(old)
    db_session.commit()
    res = client.put(
        f"/api/admin/users/{user.id}/restriction",
        headers=auth_headers(admin),
        json={"until": "2026-11-20", "reason": "기간 재설정"},
    )
    assert res.status_code == 200 and res.json()["restricted_until"] == "2026-11-21T00:00:00"
    assert all(item.released_at == clock.now() for item in old)
    assert all(item.source == RestrictionSource.AUTO_NO_SHOW for item in old)
    assert len(list(db_session.scalars(select(UserRestriction)))) == 3
    clock.advance(hours=14, minutes=59, seconds=59)
    assert find_active(db_session, user.id, clock.now()) is not None
    clock.advance(seconds=1)
    assert find_active(db_session, user.id, clock.now()) is None


def test_restrict_keeps_started_reservations_but_cancels_future_without_penalty(
    client, clock, db_session, policy, seats, make_user, make_reservation, admin, auth_headers
):
    user = make_user()
    using = make_reservation(user, seats[0], "09:00", "10:00", status=ReservationStatus.CHECKED_IN)
    waiting = make_reservation(user, seats[1], "09:00", "10:00")
    future = make_reservation(user, seats[2], "10:00", "11:00")
    res = client.put(
        f"/api/admin/users/{user.id}/restriction",
        headers=auth_headers(admin),
        json={"until": "2026-11-22"},
    )
    assert res.status_code == 200
    for item in (using, waiting, future):
        db_session.refresh(item)
    assert (
        using.status == ReservationStatus.CHECKED_IN
        and waiting.status == ReservationStatus.RESERVED
    )
    assert future.status == ReservationStatus.CANCELLED
    assert future.cancelled_by == admin.id and future.cancelled_at == clock.now()
    assert user.no_show_count == 0 and not list(db_session.scalars(select(NoShowEvent)))
    out = client.post(f"/api/reservations/{using.id}/checkout", headers=auth_headers(user))
    assert out.status_code == 200  # 이용 제한 중에도 퇴실 가능


def test_reset_preserves_previous_reset_times(
    client, clock, db_session, seats, make_user, make_reservation, admin, auth_headers
):
    user = make_user()
    reservations = [make_reservation(user, seat, "10:00", "11:00") for seat in seats[:2]]
    previous = clock.now() - timedelta(days=1)
    events = [
        NoShowEvent(
            user_id=user.id,
            reservation_id=r.id,
            source=CancelOrigin.SYSTEM,
            occurred_at=previous,
            reset_at=previous if i == 0 else None,
        )
        for i, r in enumerate(reservations)
    ]
    db_session.add_all(events)
    user.no_show_count = 1
    db_session.commit()
    headers = auth_headers(admin)
    for _ in range(2):
        res = client.post(f"/api/admin/users/{user.id}/no-shows/reset", headers=headers)
        assert res.status_code == 200 and res.json()["no_show_count"] == 0
    assert events[0].reset_at == previous and events[1].reset_at == clock.now()
    assert len(list(db_session.scalars(select(NoShowEvent)))) == 2


def test_manual_restriction_max_date_is_400(client, admin, make_user, auth_headers):
    user = make_user()
    res = client.put(
        f"/api/admin/users/{user.id}/restriction",
        json={"until": "9999-12-31"},
        headers=auth_headers(admin),
    )
    assert res.status_code == 400 and res.json()["code"] == "INVALID_RESTRICTION_DATE"


def test_cancel_penalty_only_once_and_cancels_future_at_threshold(
    client, db_session, policy, seats, make_user, make_reservation, admin, auth_headers
):
    user = make_user()
    user.no_show_count = 2
    db_session.commit()
    target = make_reservation(user, seats[0], "10:00", "11:00")
    future = make_reservation(user, seats[1], "12:00", "13:00")
    path = f"/api/admin/reservations/{target.id}/cancel"
    headers = auth_headers(admin)
    req = {"reason": "OTHER", "detail": "반복 위반", "apply_penalty": True}
    assert client.post(path, json=req, headers=headers).status_code == 200
    assert client.post(path, json=req, headers=headers).status_code == 409
    db_session.refresh(user)
    db_session.refresh(future)
    assert user.no_show_count == 3 and future.status == ReservationStatus.CANCELLED
    assert future.penalty_applied is False
    assert len(list(db_session.scalars(select(NoShowEvent)))) == 1


def test_mutation_failure_rolls_back_cancel_and_penalty(
    client, db_session, policy, seats, make_user, make_reservation, admin, auth_headers, monkeypatch
):
    from app.services.no_show_service import NoShowService

    user = make_user()
    reservation = make_reservation(user, seats[0], "10:00", "11:00")

    def fail(self, user_id, reservation_id, source):
        user.no_show_count += 1
        self.db.flush()
        raise RuntimeError("패널티 저장 실패")

    monkeypatch.setattr(NoShowService, "apply_penalty", fail)
    with pytest.raises(RuntimeError, match="패널티 저장 실패"):
        client.post(
            f"/api/admin/reservations/{reservation.id}/cancel",
            json={"reason": "OTHER", "apply_penalty": True},
            headers=auth_headers(admin),
        )
    db_session.refresh(reservation)
    db_session.refresh(user)
    assert reservation.status == ReservationStatus.RESERVED and user.no_show_count == 0


def test_checkout_twice_and_missing_reservation(
    client, clock, policy, seats, make_user, make_reservation, auth_headers
):
    user = make_user()
    reservation = make_reservation(
        user, seats[0], "10:00", "11:00", status=ReservationStatus.CHECKED_IN
    )
    headers = auth_headers(user)
    clock.advance(hours=1, minutes=30)
    path = f"/api/reservations/{reservation.id}/checkout"
    assert client.post(path, headers=headers).status_code == 200
    clock.advance(minutes=1)
    assert client.post(path, headers=headers).status_code == 409
    assert reservation.ended_at.minute == 30
    assert client.post("/api/reservations/99999/checkout", headers=headers).status_code == 404
