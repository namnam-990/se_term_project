"""US-11·14·19 MySQL 잠금 경합. 반드시 삭제 가능한 *_test DB에서 실행."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.clock import FixedClock
from app.core.database import Base
from app.core.exceptions import AppError
from app.models import (
    AccountStatus,
    CancelOrigin,
    NoShowEvent,
    OperationPolicy,
    Reservation,
    ReservationStatus,
    Role,
    Seat,
    User,
)
from app.schemas.admin import AdminCancelRequest
from app.services.admin_service import AdminReservationService
from app.services.no_show_service import NoShowService
from app.services.reservation_service import ReservationService

pytestmark = pytest.mark.integration


@pytest.fixture
def admin_race_db(mysql_url):
    if not (make_url(mysql_url).database or "").endswith("_test"):
        pytest.fail("삭제 가능한 *_test DB만 사용하세요.")
    engine = create_engine(mysql_url, isolation_level="READ COMMITTED", pool_size=4)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        user = User(
            login_id="student",
            student_no="student",
            password_hash="x",
            role=Role.ROLE_STUDENT,
            account_status=AccountStatus.ACTIVE,
        )
        admin = User(
            login_id="admin",
            password_hash="x",
            role=Role.ROLE_ADMIN,
            account_status=AccountStatus.ACTIVE,
        )
        seat = Seat(seat_number="A-01", grid_row=1, grid_col=1)
        db.add_all([user, admin, seat, OperationPolicy(id=1)])
        db.flush()
        r = Reservation(
            user_id=user.id,
            seat_id=seat.id,
            start_at=datetime(2026, 12, 9, 10),
            end_at=datetime(2026, 12, 9, 12),
            status=ReservationStatus.RESERVED,
        )
        db.add(r)
        db.commit()
        ids = (user.id, admin.id, r.id)
    try:
        yield factory, ids
    finally:
        engine.dispose()


def race(factory, actions):
    barrier = Barrier(len(actions))

    def execute(action):
        with factory() as db:
            barrier.wait(timeout=10)
            try:
                action(db)
                return "ok"
            except AppError as exc:
                return exc.code

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        return list(pool.map(execute, actions))


def test_admin_cancel_vs_no_show_counts_penalty_once(admin_race_db):
    factory, (uid, aid, rid) = admin_race_db
    clock = FixedClock(datetime(2026, 12, 9, 10, 15))
    race(
        factory,
        [
            lambda db: AdminReservationService(db, clock).cancel(
                db.get(User, aid), rid, AdminCancelRequest(reason="OTHER", apply_penalty=True)
            ),
            lambda db: NoShowService(db, clock).run(),
        ],
    )
    with factory() as db:
        r = db.get(Reservation, rid)
        events = list(db.scalars(select(NoShowEvent)))
        assert r.status in (ReservationStatus.CANCELLED, ReservationStatus.AUTO_CANCELLED)
        assert len(events) == 1 and db.get(User, uid).no_show_count == 1
        assert events[0].source == r.cancel_origin
        assert r.penalty_applied is True


def test_reset_vs_admin_penalty_preserves_serial_order(admin_race_db):
    factory, (uid, aid, rid) = admin_race_db
    clock = FixedClock(datetime(2026, 12, 9, 10, 5))
    outcomes = race(
        factory,
        [
            lambda db: AdminReservationService(db, clock).cancel(
                db.get(User, aid), rid, AdminCancelRequest(reason="OTHER", apply_penalty=True)
            ),
            lambda db: NoShowService(db, clock).reset(db.get(User, aid), uid),
        ],
    )
    assert outcomes == ["ok", "ok"]
    with factory() as db:
        events = list(db.scalars(select(NoShowEvent)))
        assert len(events) == 1 and events[0].source == CancelOrigin.ADMIN
        assert db.get(User, uid).no_show_count == (0 if events[0].reset_at else 1)


def test_checkout_vs_admin_cancel_only_one_transition(admin_race_db):
    factory, (uid, aid, rid) = admin_race_db
    clock = FixedClock(datetime(2026, 12, 9, 10, 5))
    with factory() as db:
        db.get(Reservation, rid).status = ReservationStatus.CHECKED_IN
        db.commit()
    outcomes = race(
        factory,
        [
            lambda db: ReservationService(db, clock).checkout(db.get(User, uid), rid),
            lambda db: AdminReservationService(db, clock).cancel(
                db.get(User, aid), rid, AdminCancelRequest(reason="OTHER")
            ),
        ],
    )
    assert outcomes.count("ok") == 1
    with factory() as db:
        r = db.get(Reservation, rid)
        assert r.status in (ReservationStatus.COMPLETED, ReservationStatus.CANCELLED)
        assert r.ended_at == clock.now() and db.get(User, uid).no_show_count == 0
        assert not list(db.scalars(select(NoShowEvent)))
