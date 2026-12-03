"""공유 부품 — 노쇼 패널티·자동 제한·제한 시 예약 취소 (US-10·11·14 공용)

대상: NoShowService.apply_penalty, RestrictionService.apply_no_show_restriction·
      cancel_upcoming_reservations
결정: D-17(개정)·D-36·D-41·D-44·D-51
US-10(run)·US-11(강제 취소)이 구현되기 전에도 부품만 따로 검증하려고, 실제 호출 방식과 같이
'트랜잭션 안에서 회원 행을 먼저 잠근 뒤' 직접 부른다.
기준 시각 2026-11-20 09:00 (conftest clock).
"""

from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.core.database import transaction
from app.models import (
    CancelOrigin,
    NoShowEvent,
    ReservationStatus,
    RestrictionSource,
    Role,
    UserRestriction,
)
from app.repositories import user_repository
from app.repositories.restriction_repository import find_active
from app.services.no_show_service import NoShowService
from app.services.restriction_service import RESTRICTION_CANCEL_REASON, RestrictionService


def _penalize(db, clock, user, reservation, source=CancelOrigin.SYSTEM) -> bool:
    """US-10·11과 같은 호출 방식: 트랜잭션 → 회원 잠금(D-36) → apply_penalty."""
    with transaction(db):
        user_repository.lock_by_id(db, user.id)
        return NoShowService(db, clock).apply_penalty(user.id, reservation.id, source)


def _events(db, user_id) -> int:
    return db.scalar(
        select(func.count()).select_from(NoShowEvent).where(NoShowEvent.user_id == user_id)
    )


def _set_count(db, user, n):
    user.no_show_count = n
    db.commit()


# ───────────────────────────── apply_penalty ─────────────────────────────


def test_penalty_first_no_show_counts_without_restriction(
    clock, db_session, policy, seats, make_user, make_reservation
):
    me = make_user()
    r = make_reservation(me, seats[0], "08:00", "10:00")
    assert _penalize(db_session, clock, me, r) is True
    db_session.refresh(me)
    db_session.refresh(r)
    assert me.no_show_count == 1 and _events(db_session, me.id) == 1
    assert r.penalty_applied is True
    assert find_active(db_session, me.id, clock.now()) is None


def test_penalty_same_reservation_counted_once(
    clock, db_session, policy, seats, make_user, make_reservation
):
    """설계서: NoShowEvent.reservation_id UNIQUE — 재실행·중복 호출해도 1회만"""
    me = make_user()
    r = make_reservation(me, seats[0], "08:00", "10:00")
    assert _penalize(db_session, clock, me, r) is True
    assert _penalize(db_session, clock, me, r, CancelOrigin.ADMIN) is False
    db_session.refresh(me)
    assert me.no_show_count == 1 and _events(db_session, me.id) == 1


def test_penalty_records_source(clock, db_session, policy, seats, make_user, make_reservation):
    """D-41: 관리자 강제 취소 패널티는 source=ADMIN으로 같은 이력에 남음"""
    me = make_user()
    r = make_reservation(me, seats[0], "08:00", "10:00")
    _penalize(db_session, clock, me, r, CancelOrigin.ADMIN)
    event = db_session.scalar(select(NoShowEvent).where(NoShowEvent.reservation_id == r.id))
    assert event.source == CancelOrigin.ADMIN and event.occurred_at == clock.now()


def test_penalty_second_no_show_does_not_restrict(
    clock, db_session, policy, seats, make_user, make_reservation
):
    me = make_user()
    _set_count(db_session, me, 1)
    r = make_reservation(me, seats[0], "08:00", "10:00")
    _penalize(db_session, clock, me, r)
    assert find_active(db_session, me.id, clock.now()) is None


def test_penalty_third_no_show_restricts_3_days_from_now(
    clock, db_session, policy, seats, make_user, make_reservation
):
    """US-10 AC2 / D-17: 3회째 → 즉시 3일 제한 (처리 시각 기준), 출처 AUTO_NO_SHOW"""
    me = make_user()
    _set_count(db_session, me, 2)
    r = make_reservation(me, seats[0], "08:00", "10:00")
    _penalize(db_session, clock, me, r)
    db_session.refresh(me)
    active = find_active(db_session, me.id, clock.now())
    assert me.no_show_count == 3
    assert active.source == RestrictionSource.AUTO_NO_SHOW
    assert active.starts_at == clock.now()
    assert active.ends_at == clock.now() + timedelta(days=3)


def test_penalty_every_no_show_after_third_extends(
    clock, db_session, policy, seats, make_user, make_reservation
):
    """D-17(개정): 3회째부터 노쇼마다 다시 3일. 제한 중이면 지금+3일로 늘어남, 카운터는 계속 증가"""
    me = make_user()
    _set_count(db_session, me, 2)
    _penalize(db_session, clock, me, make_reservation(me, seats[0], "08:00", "10:00"))
    first_end = find_active(db_session, me.id, clock.now()).ends_at

    clock.advance(seconds=24 * 3600)  # 하루 뒤, 아직 제한 중
    _penalize(db_session, clock, me, make_reservation(me, seats[1], "08:00", "10:00", day=21))
    db_session.refresh(me)
    assert me.no_show_count == 4
    active = find_active(db_session, me.id, clock.now())
    assert active.ends_at == clock.now() + timedelta(days=3) > first_end


def test_penalty_does_not_shorten_longer_admin_restriction(
    clock, db_session, policy, seats, make_user, make_reservation
):
    """D-17(개정): 종료일 = max(기존, 지금+3일) — 관리자가 건 7일 제한은 그대로"""
    me = make_user()
    _set_count(db_session, me, 2)
    db_session.add(
        UserRestriction(
            user_id=me.id,
            source=RestrictionSource.ADMIN,
            starts_at=clock.now(),
            ends_at=clock.now() + timedelta(days=7),
        )
    )
    db_session.commit()
    _penalize(db_session, clock, me, make_reservation(me, seats[0], "08:00", "10:00"))
    active = find_active(db_session, me.id, clock.now())
    assert active.source == RestrictionSource.ADMIN
    assert active.ends_at == datetime(2026, 11, 27, 9, 0)
    # 짧은 자동 제한 행을 추가로 만들지 않음
    assert db_session.scalar(select(func.count()).select_from(UserRestriction)) == 1


def test_penalty_follows_policy_threshold_and_days(
    clock, db_session, policy, seats, make_user, make_reservation
):
    """US-15와 연결: 기준 횟수·기간은 정책값을 읽음 (하드코딩 아님)"""
    policy.no_show_threshold, policy.restriction_days = 2, 5
    db_session.commit()
    me = make_user()
    _set_count(db_session, me, 1)
    _penalize(db_session, clock, me, make_reservation(me, seats[0], "08:00", "10:00"))
    assert find_active(db_session, me.id, clock.now()).ends_at == clock.now() + timedelta(days=5)


def test_restriction_released_by_time_keeps_count(
    clock, db_session, policy, seats, make_user, make_reservation
):
    """US-10 AC3 / D-17: 3일 지나면 자동 해제(정각 경계), 카운터는 0이 되지 않음"""
    me = make_user()
    _set_count(db_session, me, 2)
    _penalize(db_session, clock, me, make_reservation(me, seats[0], "08:00", "10:00"))
    ends = find_active(db_session, me.id, clock.now()).ends_at
    assert find_active(db_session, me.id, ends - timedelta(minutes=1)) is not None
    assert find_active(db_session, me.id, ends) is None
    db_session.refresh(me)
    assert me.no_show_count == 3


# ───────────────────────── 제한 시 시작 전 예약 취소 (D-51) ─────────────────────────


def test_restriction_cancels_only_upcoming_reservations(
    clock, db_session, policy, seats, make_user, make_reservation
):
    """D-44·D-51 ②: 시작 전 RESERVED만 취소. 이미 시작된 예약(체크인 대기·사용 중)은 그대로.
    취소는 노쇼가 아니므로 카운터·이벤트 증가 없음"""
    me = make_user()
    _set_count(db_session, me, 2)
    no_show = make_reservation(me, seats[0], "08:00", "10:00")
    waiting = make_reservation(me, seats[1], "09:00", "10:00")  # 시작 = 지금 → 체크인 대기
    in_use = make_reservation(me, seats[2], "08:30", "10:30", status=ReservationStatus.CHECKED_IN)
    later = make_reservation(me, seats[1], "15:00", "17:00")
    future = make_reservation(me, seats[3], "10:00", "12:00", day=22)
    done = make_reservation(
        me, seats[3], "10:00", "12:00", day=21, status=ReservationStatus.CANCELLED
    )

    _penalize(db_session, clock, me, no_show)
    for r in (waiting, in_use, later, future, done):
        db_session.refresh(r)
    db_session.refresh(me)

    assert me.no_show_count == 3 and _events(db_session, me.id) == 1
    assert waiting.status == ReservationStatus.RESERVED
    assert in_use.status == ReservationStatus.CHECKED_IN
    assert done.cancel_reason is None  # 원래 취소돼 있던 예약은 건드리지 않음
    for r in (later, future):
        assert r.status == ReservationStatus.CANCELLED
        assert r.cancel_reason == RESTRICTION_CANCEL_REASON == "USER_RESTRICTED"
        assert r.cancel_origin == CancelOrigin.SYSTEM
        assert r.cancelled_by is None and r.cancelled_at == clock.now()
        assert r.penalty_applied is False


def test_cancelled_upcoming_seat_becomes_available(
    client, clock, db_session, policy, seats, make_user, auth_headers, make_reservation
):
    """CANCELLED는 겹침 검사 대상이 아니므로 다른 학생이 바로 예약 가능"""
    me, other = make_user("202200001"), make_user("202200002")
    _set_count(db_session, me, 2)
    make_reservation(me, seats[1], "15:00", "17:00")
    _penalize(db_session, clock, me, make_reservation(me, seats[0], "08:00", "10:00"))
    res = client.post(
        "/api/reservations",
        json={
            "seat_id": seats[1].id,
            "start_at": "2026-11-20T15:00:00",
            "end_at": "2026-11-20T17:00:00",
        },
        headers=auth_headers(other),
    )
    assert res.status_code == 200, res.text


def test_cancel_upcoming_for_manual_restriction(
    clock, db_session, policy, seats, make_user, make_reservation
):
    """US-14 set_manual이 쓰는 방식: origin=ADMIN, cancelled_by=관리자 id, 취소 건수 반환"""
    admin = make_user("admin", role=Role.ROLE_ADMIN)
    me = make_user()
    a = make_reservation(me, seats[0], "15:00", "17:00")
    b = make_reservation(me, seats[1], "10:00", "12:00", day=21)
    with transaction(db_session):
        user_repository.lock_by_id(db_session, me.id)
        n = RestrictionService(db_session, clock).cancel_upcoming_reservations(
            me.id, clock.now(), CancelOrigin.ADMIN, admin.id
        )
    assert n == 2
    for r in (a, b):
        db_session.refresh(r)
        assert r.status == ReservationStatus.CANCELLED
        assert r.cancel_origin == CancelOrigin.ADMIN and r.cancelled_by == admin.id
    db_session.refresh(me)
    assert me.no_show_count == 0  # 수동 제한 취소도 노쇼가 아님


def test_cancel_upcoming_none_returns_zero(clock, db_session, policy, make_user):
    me = make_user()
    with transaction(db_session):
        n = RestrictionService(db_session, clock).cancel_upcoming_reservations(
            me.id, clock.now(), CancelOrigin.SYSTEM
        )
    assert n == 0
