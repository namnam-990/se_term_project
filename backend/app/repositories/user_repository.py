"""User 조회·저장·잠금 — US-01·02·03·05 공용.

Repository는 '어떻게 꺼내고 저장하는가'만 담당한다. 업무 판단(if …)은 Service에서.
"""

from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models import Reservation, ReservationStatus, Role, Seat, User


def find_by_login_id(db: Session, login_id: str) -> User | None:
    """US-02: 학생은 학번, 관리자는 관리자 ID로 로그인 (FR-U-10)."""
    return db.scalar(select(User).where(User.login_id == login_id))


def exists_student_no_or_email(db: Session, student_no: str, email: str) -> tuple[bool, bool]:
    """US-01 AC4 (FR-U-06): (학번 중복 여부, 이메일 중복 여부)."""
    rows = db.execute(
        select(User.student_no, User.email).where(
            or_(User.student_no == student_no, User.email == email)
        )
    ).all()
    return any(r.student_no == student_no for r in rows), any(r.email == email for r in rows)


def find_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


def get_by_id(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def lock_by_id(db: Session, user_id: int) -> User | None:
    """US-05 Core Flow 1: 회원 행 FOR UPDATE (같은 학생 동시 예약 직렬화)."""
    return db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def add(db: Session, user: User) -> User:
    db.add(user)
    db.flush()  # id 채우기
    return user


# ───────────────────────── Sprint 2 (스켈레톤 — 담당자가 구현) ─────────────────────────


def list_admins(db: Session) -> list[User]:
    """US-17: 관리자 계정 목록 (권한 회수 대상 확인용). 로그인 ID순."""
    return list(
        db.scalars(select(User).where(User.role == Role.ROLE_ADMIN).order_by(User.login_id))
    )


def list_students(db: Session, student_no: str | None = None) -> list[User]:
    """US-13 AC1·2: 학생 목록 (학번 검색 시 일치하는 학생만). 학번순."""
    query = select(User).where(User.role == Role.ROLE_STUDENT)
    if student_no is not None:
        query = query.where(User.student_no == student_no)
    return list(db.scalars(query.order_by(User.student_no, User.id)))


def find_students_by_seat(db: Session, seat_number: str, now: datetime) -> list[User]:
    """US-13 AC2 좌석번호 검색 (D-43 확정).

    지금 점유 중(CHECKED_IN, 또는 시작 ≤ now < 종료인 RESERVED) + 오늘 남은 예약
    (start_at 날짜 = 오늘, end_at > now, RESERVED)의 학생. 지난·내일 이후 예약 제외.
    """
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    matches = (
        select(Reservation.user_id)
        .join(Seat, Seat.id == Reservation.seat_id)
        .where(
            Seat.seat_number == seat_number,
            Reservation.end_at > now,
            or_(
                and_(
                    Reservation.status == ReservationStatus.CHECKED_IN,
                    Reservation.start_at <= now,
                ),
                and_(
                    Reservation.status == ReservationStatus.RESERVED,
                    Reservation.start_at >= today,
                    Reservation.start_at < today + timedelta(days=1),
                ),
            ),
        )
    )
    return list(
        db.scalars(
            select(User)
            .where(User.role == Role.ROLE_STUDENT, User.id.in_(matches))
            .order_by(User.student_no, User.id)
        )
    )
