"""US-08 × US-10 — 체크인과 노쇼 자동 취소가 동시에 일어나도 하나만 확정 (MySQL 필요).

설계서 Core Flow 3: "체크인과 경합 시 하나만 확정하고, 실패 시 전체 롤백·다음 실행 재검사한다."
설계서 5장 테스트: "MySQL 별도 연결로 … 체크인·자동 취소 경합, 재실행·롤백 … 을 검증한다."
결정: D-32 (체크인 마감 = 시작 + 15분, 반열린 구간), D-36 (잠금 순서 회원 → 예약)

실행 (⚠️ 테이블을 지우고 다시 만드므로 반드시 테스트 전용 DB lsrs_test 사용):
    $env:TEST_DATABASE_URL="mysql+pymysql://lsrs:lsrs_pw@127.0.0.1:3306/lsrs_test?charset=utf8mb4"
    pytest -m integration -v

시나리오
1. 마감 직전(10:14:59) 체크인 요청과 마감 직후(10:15:00) 노쇼 처리 run()을 별도 세션·스레드로
   동시에 실행 → 예약마다 최종 상태는 CHECKED_IN 또는 AUTO_CANCELLED 중 **하나**,
   AUTO_CANCELLED인 예약만 NoShowEvent 1건·노쇼 카운터 1
   (실제로는 두 시계가 1초 차이라 같은 순간에 둘 다 유효할 수 없지만, 서버 시계 차이·처리
   지연으로 '체크인 검증 통과 직후 자동 취소가 끼어드는' 상황을 강제로 만든 것)
2. run()을 여러 세션에서 동시에 실행 → 노쇼 카운터는 예약당 1만 증가 (회원·예약 잠금 + 재확인
   + NoShowEvent.reservation_id UNIQUE)
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.core.clock import FixedClock
from app.core.database import Base
from app.core.exceptions import AppError
from app.models import (
    AccountStatus,
    NoShowEvent,
    OperationPolicy,
    Reservation,
    ReservationStatus,
    Role,
    Seat,
    User,
)
from app.services.checkin_service import CheckInService
from app.services.no_show_service import NoShowService
from app.services.qr_service import qr_token

pytestmark = pytest.mark.integration

N = 8  # 동시에 경합시키는 예약(학생) 수
START = datetime(2026, 11, 20, 10, 0)


@pytest.fixture
def race_db(mysql_url):
    if not (make_url(mysql_url).database or "").endswith("_test"):
        pytest.fail("이름이 _test로 끝나는 전용 DB에서만 실행하세요.")
    engine = create_engine(mysql_url, isolation_level="READ COMMITTED", pool_size=2 * N + 4)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


def _seed(factory, n: int) -> list[int]:
    """학생 n명이 각자 다른 좌석을 10:00~12:00 예약 (RESERVED). 예약 ID 목록 반환."""
    with factory() as db:
        db.add(OperationPolicy(id=1))
        seats = [Seat(seat_number=f"A-{i:02d}", grid_row=1, grid_col=i + 1) for i in range(n)]
        users = [
            User(
                login_id=f"2022{i:05d}",
                student_no=f"2022{i:05d}",
                email=f"s{i}@example.ac.kr",
                password_hash="x",  # 로그인하지 않으므로 해시 불필요
                role=Role.ROLE_STUDENT,
                account_status=AccountStatus.ACTIVE,
            )
            for i in range(n)
        ]
        db.add_all(seats + users)
        db.flush()
        reservations = [
            Reservation(
                user_id=u.id,
                seat_id=s.id,
                start_at=START,
                end_at=START.replace(hour=12),
                status=ReservationStatus.RESERVED,
            )
            for u, s in zip(users, seats, strict=True)
        ]
        db.add_all(reservations)
        db.commit()
        return [r.id for r in reservations]


def test_check_in_vs_auto_cancel_only_one_wins(race_db):
    reservation_ids = _seed(race_db, N)
    checkin_clock = FixedClock(datetime(2026, 11, 20, 10, 14, 59))  # 마감 1초 전 → 체크인 유효
    no_show_clock = FixedClock(datetime(2026, 11, 20, 10, 15, 0))  # 마감 정각 → 노쇼 대상
    barrier = Barrier(N + 1)  # 체크인 N개 + run() 1개를 동시에 출발

    def check_in(rid: int) -> str:
        with race_db() as db:
            barrier.wait()
            try:
                CheckInService(db, checkin_clock).check_in(rid, qr_token(rid))
                return "checked_in"
            except AppError as e:  # 자동 취소가 먼저 확정됨 → RESERVATION_NOT_ACTIVE
                return e.code

    def run_no_show() -> int:
        with race_db() as db:
            barrier.wait()
            return NoShowService(db, no_show_clock).run()

    with ThreadPoolExecutor(max_workers=N + 1) as pool:
        no_show_future = pool.submit(run_no_show)
        checkin_results = list(pool.map(check_in, reservation_ids))
        processed = no_show_future.result()

    with race_db() as db:
        rows = db.scalars(select(Reservation).order_by(Reservation.id)).all()
        statuses = [r.status for r in rows]
        # 1) 예약마다 둘 중 하나로만 확정
        assert set(statuses) <= {ReservationStatus.CHECKED_IN, ReservationStatus.AUTO_CANCELLED}
        cancelled = [r for r in rows if r.status == ReservationStatus.AUTO_CANCELLED]
        checked_in = [r for r in rows if r.status == ReservationStatus.CHECKED_IN]
        # 2) 양쪽 결과가 서로 맞음 (체크인 성공 수 = CHECKED_IN 수, run() 처리 수 = 자동 취소 수)
        assert checkin_results.count("checked_in") == len(checked_in)
        assert processed == len(cancelled)
        assert set(checkin_results) <= {"checked_in", "RESERVATION_NOT_ACTIVE"}
        # 3) 체크인된 예약에는 노쇼 흔적이 없고, 자동 취소된 예약만 노쇼 1건
        assert all(r.checked_in_at is None and r.penalty_applied for r in cancelled)
        assert all(r.checked_in_at is not None and not r.penalty_applied for r in checked_in)
        assert db.scalar(select(func.count()).select_from(NoShowEvent)) == len(cancelled)
        counts = {u.id: u.no_show_count for u in db.scalars(select(User))}
        for r in rows:
            assert counts[r.user_id] == (1 if r.status == ReservationStatus.AUTO_CANCELLED else 0)


def test_concurrent_no_show_runs_count_once(race_db):
    reservation_ids = _seed(race_db, N)
    clock = FixedClock(datetime(2026, 11, 20, 10, 30))  # 모두 마감 지남
    workers = 4
    barrier = Barrier(workers)

    def run_no_show() -> int:
        with race_db() as db:
            barrier.wait()
            return NoShowService(db, clock).run()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        processed = list(pool.map(lambda _: run_no_show(), range(workers)))

    assert sum(processed) == len(reservation_ids)  # 여러 실행이 나눠 처리해도 합은 정확히 N
    with race_db() as db:
        assert all(
            r.status == ReservationStatus.AUTO_CANCELLED for r in db.scalars(select(Reservation))
        )
        assert db.scalar(select(func.count()).select_from(NoShowEvent)) == len(reservation_ids)
        assert all(u.no_show_count == 1 for u in db.scalars(select(User)))
