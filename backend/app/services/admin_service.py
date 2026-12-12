"""관리자 기능 Service — US-11 강제 취소, US-12 대시보드, US-13 학생 검색,
US-16 통계, US-17 권한.

담당자는 sprint2-plan.md 참고 (클래스별로 담당이 다름). US-16·17은 D-53 개정으로 구현.
설계서 6장 추적표의 서비스 이름을 그대로 사용:
AdminReservationService · AdminDashboardService · AdminUserService · StatisticsService
모든 엔드포인트는 Router에서 require_admin으로 보호한다 (FR-U-12, D-07).
"""

from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.database import transaction
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models import CancelOrigin, Reservation, ReservationStatus, Role, User
from app.repositories import (
    reservation_repository,
    restriction_repository,
    seat_repository,
    user_repository,
)
from app.schemas.admin import (
    AdminCancelRequest,
    AdminReservationItem,
    AdminUserItem,
    AdminUserListResponse,
    DailyRate,
    DashboardResponse,
    DashboardSeat,
    DashboardSeatStatus,
    HourlyRate,
    StatisticsResponse,
)
from app.services.no_show_service import NoShowService
from app.services.policy_service import PolicyService


class AdminReservationService:
    """US-11 관리자 강제 취소 (FR-X-20~22)."""

    def __init__(self, db: Session, clock: Clock):
        self.db, self.clock = db, clock

    def cancel(self, admin: User, reservation_id: int, req: AdminCancelRequest) -> Reservation:
        """US-11 AC1~3.

        - req.reason 없으면 400 REASON_REQUIRED ("취소 사유를 선택해 주세요.") — AC3
        - 사유와 패널티는 독립 선택 (D-39)
        with transaction(db):
          1. 예약을 잠금 없이 읽어 user_id 확인 → 회원 잠금 → 예약 잠금 (D-36) → 없으면 404
          2. RESERVED·CHECKED_IN만 가능, 그 외 409 NOT_CANCELLABLE (D-40)
          3. status = CANCELLED, cancel_origin = ADMIN, cancel_reason, cancel_detail,
             cancelled_by = admin.id, cancelled_at = now
             CHECKED_IN이었으면 ended_at = now (설계서 "사용 중 강제 종료 시 endedAt 기록")
          4. req.apply_penalty면 NoShowService.apply_penalty(user_id, id,
            CancelOrigin.ADMIN) — AC2, D-41
             아니면 penalty_applied = False — AC1
        좌석은 CANCELLED가 되는 순간 겹침 검사에서 빠져 즉시 가용.
        """
        if req.reason is None:
            raise BadRequestError("취소 사유를 선택해 주세요.", code="REASON_REQUIRED")
        with transaction(self.db):
            snapshot = self.db.get(Reservation, reservation_id)
            if snapshot is None:
                raise NotFoundError("예약을 찾을 수 없습니다.", code="RESERVATION_NOT_FOUND")
            user_repository.lock_by_id(self.db, snapshot.user_id)
            reservation = reservation_repository.lock_by_id(self.db, reservation_id)
            if reservation is None:
                raise NotFoundError("예약을 찾을 수 없습니다.", code="RESERVATION_NOT_FOUND")
            if reservation.status not in (ReservationStatus.RESERVED, ReservationStatus.CHECKED_IN):
                raise ConflictError("이미 종료되거나 취소된 예약입니다.", code="NOT_CANCELLABLE")
            now = self.clock.now()  # D-36: 잠금 대기 후의 시각을 사용한다.
            if reservation.status == ReservationStatus.CHECKED_IN:
                reservation.ended_at = now
            reservation.status = ReservationStatus.CANCELLED
            reservation.cancel_origin = CancelOrigin.ADMIN
            reservation.cancel_reason = req.reason.value
            reservation.cancel_detail = req.detail
            reservation.cancelled_by = admin.id
            reservation.cancelled_at = now
            reservation.penalty_applied = False
            if req.apply_penalty:
                NoShowService(self.db, self.clock).apply_penalty(
                    reservation.user_id, reservation.id, CancelOrigin.ADMIN
                )
        return reservation


class AdminDashboardService:
    """US-12 실시간 대시보드 (FR-A-01·02)."""

    def __init__(self, db: Session, clock: Clock):
        self.db, self.clock = db, clock

    def dashboard(self) -> DashboardResponse:
        """US-12 AC1~3 / D-42 (기준 시각 = 지금, 그리드 3상태 고정).

        - 운영 좌석(enabled) 전체 + reservation_repository.list_active_at(now)
        - 좌석별: CHECKED_IN(퇴실 전) → IN_USE / RESERVED → WAITING / 나머지 → EMPTY
        - in_use, waiting, remaining = total − (in_use + waiting), utilization_rate = in_use
          / total × 100
          (total 0이면 0.0, 소수 첫째 자리 반올림)
        """
        now = self.clock.now()
        statuses = {}
        for reservation in reservation_repository.list_active_at(self.db, now):
            if reservation.status == ReservationStatus.CHECKED_IN:
                statuses[reservation.seat_id] = DashboardSeatStatus.IN_USE
            else:
                statuses.setdefault(reservation.seat_id, DashboardSeatStatus.WAITING)
        seats = [
            DashboardSeat(
                seat_id=seat.id,
                seat_number=seat.seat_number,
                grid_row=seat.grid_row,
                grid_col=seat.grid_col,
                status=statuses.get(seat.id, DashboardSeatStatus.EMPTY),
            )
            for seat in seat_repository.list_enabled(self.db)
        ]
        total = len(seats)
        in_use = sum(seat.status == DashboardSeatStatus.IN_USE for seat in seats)
        waiting = sum(seat.status == DashboardSeatStatus.WAITING for seat in seats)
        return DashboardResponse(
            as_of=now,
            total_seats=total,
            in_use=in_use,
            waiting=waiting,
            remaining=total - in_use - waiting,
            utilization_rate=round(in_use * 100 / total, 1) if total else 0.0,
            seats=seats,
        )


class AdminUserService:
    """US-13 학생 목록·검색 (FR-A-10), US-17 관리자 권한 변경 (FR-A-13, Could)."""

    def __init__(self, db: Session, clock: Clock):
        self.db, self.clock = db, clock

    def list_admins(self) -> AdminUserListResponse:
        """US-17: 관리자 계정 목록 — 권한 회수 대상을 고르기 위한 화면용 (D-54)."""
        admins = user_repository.list_admins(self.db)
        return AdminUserListResponse(
            items=[self.to_item(user) for user in admins],
            message=None if admins else "관리자 계정이 없습니다.",
        )

    def list_users(
        self, student_no: str | None = None, seat_number: str | None = None
    ) -> AdminUserListResponse:
        """US-13 AC1~3.

        - 조건 없음: 전체 학생 / student_no: 학번 일치 / seat_number: 그 좌석을 지금 점유 중이거나
          오늘 남은 예약이 있는 학생 (D-43)
        - 항목: 학번·이메일·계정 상태·노쇼 횟수·restricted_until(활성 제한 종료, D-51)
          + reservations(현재·예정 예약, D-38 강제 취소 대상 찾기용)
        - 결과 없으면 items=[] + message="검색 결과가 없습니다." (AC3, 오류 아님)
        """
        student_no = student_no.strip() if student_no else None
        seat_number = seat_number.strip() if seat_number else None
        if seat_number:
            users = user_repository.find_students_by_seat(self.db, seat_number, self.clock.now())
            if student_no:
                users = [user for user in users if user.student_no == student_no]
        else:
            users = user_repository.list_students(self.db, student_no or None)
        return AdminUserListResponse(
            items=[self.to_item(user) for user in users],
            message=None if users else "검색 결과가 없습니다.",
        )

    def to_item(self, user: User) -> AdminUserItem:
        """User → AdminUserItem (restricted_until·reservations 채우기). US-13·14·17 응답 공용."""
        now = self.clock.now()
        restriction = restriction_repository.find_active(self.db, user.id, now)
        reservations = reservation_repository.list_current_and_upcoming_for_user(
            self.db, user.id, now
        )
        return AdminUserItem(
            id=user.id,
            login_id=user.login_id,
            student_no=user.student_no,
            email=user.email,
            name=user.name,
            role=user.role,
            account_status=user.account_status,
            no_show_count=user.no_show_count,
            restricted_until=restriction.ends_at if restriction else None,
            reservations=[
                AdminReservationItem(
                    id=item.id,
                    seat_number=item.seat.seat_number,
                    start_at=item.start_at,
                    end_at=item.end_at,
                    status=item.status,
                )
                for item in reservations
            ],
        )

    def change_role(self, admin: User, user_id: int, role: Role) -> AdminUserItem:
        """US-17 AC1~3 (Could).

        - 본인 계정이면 400 CANNOT_CHANGE_OWN_ROLE (AC3)
        - 대상 없으면 404 USER_NOT_FOUND
        - role 변경. 권한은 요청마다 DB에서 확인하므로 즉시 반영 (D-46)
        """
        if user_id == admin.id:
            raise BadRequestError(
                "본인 계정의 권한은 변경할 수 없습니다.", code="CANNOT_CHANGE_OWN_ROLE"
            )
        with transaction(self.db):
            target = user_repository.lock_by_id(self.db, user_id)
            if target is None:
                raise NotFoundError("사용자를 찾을 수 없습니다.", code="USER_NOT_FOUND")
            target.role = role
        return self.to_item(target)


class StatisticsService:
    """US-16 시간대별·날짜별 가동률 통계 (FR-A-03, Could)."""

    def __init__(self, db: Session, clock: Clock):
        self.db, self.clock = db, clock

    def statistics(self, from_date: date, to_date: date) -> StatisticsResponse:
        """US-16 AC1~3.

        - from > to 이면 400 INVALID_PERIOD (AC2)
        - 설계서 5장: 체크인 이력을 구간과 교차해 집계. 이용 끝 = 퇴실·강제
          종료(ended_at)·예약 종료·현재 중
          가장 이른 시각. 가동률 = 이용 좌석 분 ÷ (운영 좌석 × 운영 분) × 100
        - 이력 없으면 0% (AC3, 오류 아님)

        세부 (D-54):
        - 운영 시간(정책 open_hour~close_hour) 안의 이용만 센다. 운영 좌석 = 지금 운영 중인 좌석 수
        - daily: 날짜마다 이용 분 ÷ (좌석 × 운영 분)
        - hourly: 운영 시간대의 각 시(hour)마다, 기간 전체의 이용 분 ÷ (좌석 × 60분 × 일수)
        - 아직 오지 않은 시간은 이용 0으로 계산 (분모는 기간 전체 기준으로 고정)
        """
        if from_date > to_date:
            raise BadRequestError(
                "시작일이 종료일보다 늦습니다. 기간을 다시 선택해 주세요.", code="INVALID_PERIOD"
            )
        policy = PolicyService(self.db).current()
        open_h, close_h = policy.open_hour, policy.close_hour
        seat_count = len(seat_repository.list_enabled(self.db))
        now = self.clock.now()
        days = [from_date + timedelta(days=i) for i in range((to_date - from_date).days + 1)]
        start = datetime.combine(from_date, datetime.min.time())
        end = datetime.combine(to_date + timedelta(days=1), datetime.min.time())

        # 이용 구간 = [체크인, 이용 끝) — 설계서 5장
        intervals = []
        for r in reservation_repository.list_checked_in_between(self.db, start, end):
            # 끝난 이용은 퇴실·강제 종료 시각, 아직 사용 중이면 min(예약 종료, 지금)
            used_end = r.ended_at if r.ended_at is not None else min(r.end_at, now)
            if used_end > r.checked_in_at:
                intervals.append((r.checked_in_at, used_end))

        def overlap_minutes(a: datetime, b: datetime) -> float:
            total = 0.0
            for s, e in intervals:
                lo, hi = max(s, a), min(e, b)
                if hi > lo:
                    total += (hi - lo).total_seconds() / 60
            return total

        def rate(used: float, capacity: float) -> float:
            return round(used * 100 / capacity, 1) if capacity > 0 else 0.0

        day_capacity = seat_count * (close_h - open_h) * 60
        daily = []
        for d in days:
            base = datetime.combine(d, datetime.min.time())
            used = overlap_minutes(base + timedelta(hours=open_h), base + timedelta(hours=close_h))
            daily.append(DailyRate(date=d, utilization_rate=rate(used, day_capacity)))

        hourly = []
        for h in range(open_h, close_h):
            used = sum(
                overlap_minutes(
                    datetime.combine(d, datetime.min.time()) + timedelta(hours=h),
                    datetime.combine(d, datetime.min.time()) + timedelta(hours=h + 1),
                )
                for d in days
            )
            hourly.append(
                HourlyRate(hour=h, utilization_rate=rate(used, seat_count * 60 * len(days)))
            )

        return StatisticsResponse(
            from_date=from_date,
            to_date=to_date,
            daily=daily,
            hourly=hourly,
            message=None if intervals else "선택한 기간에 이용 기록이 없습니다.",
        )
