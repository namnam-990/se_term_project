"""RestrictionService — 이용 제한 생성·갱신·해제. US-10(자동)·US-14(수동) 공용. Sprint 2 스켈레톤.

담당: apply_no_show_restriction·cancel_upcoming_reservations = US-10 담당 (공유 부품, US-14가 사용)
      set_manual·release = US-14 담당 (sprint2-plan.md)
명세서: FR-R-12, FR-X-12, FR-A-11, FR-A-21 / 설계서:
  UserRestriction(startsAt·endsAt·releasedAt·source)

D-51 이용 제한 상태 정의
- 계정 상태(PENDING·ACTIVE·LOCKED)와 별개. UserRestriction 행으로 판단.
- 활성 = starts_at ≤ 지금 < ends_at 이고 released_at IS NULL (restriction_repository.find_active).
- 막는 것: 새 예약 생성 (Sprint 1 ReservationService.create에서 이미 검사, 403 USER_RESTRICTED).
- 제한이 새로 걸리거나 기간이 갱신될 때: 그 학생의 **시작 전 예약(RESERVED, start_at > now)을
  모두 취소** (D-44 개정) → cancel_upcoming_reservations()
  · 삭제가 아니라 CANCELLED + cancel_reason = USER_RESTRICTED, penalty_applied = False
  · 노쇼 카운터는 올리지 않는다 (취소 → 노쇼 → 제한 연쇄 방지)
  · 이미 시작된 예약(CHECKED_IN, 체크인 대기 중인 RESERVED)은 그대로 → 체크인·퇴실 가능
- 로그인·조회는 막지 않는다.
- 자동 해제: 별도 작업 없이 ends_at이 지나면 비활성. 이력은 삭제하지 않는다.
  해제·만료돼도 취소된 예약은 복구하지 않는다.
"""

from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.database import transaction
from app.core.exceptions import BadRequestError, NotFoundError
from app.models import (
    CancelOrigin,
    ReservationStatus,
    RestrictionSource,
    Role,
    User,
    UserRestriction,
)
from app.repositories import reservation_repository, restriction_repository, user_repository

# D-51: 이용 제한으로 취소된 예약의 cancel_reason (학생·관리자 취소 사유 목록과 구분)
RESTRICTION_CANCEL_REASON = "USER_RESTRICTED"


class RestrictionService:
    def __init__(self, db: Session, clock: Clock):
        self.db, self.clock = db, clock

    def apply_no_show_restriction(self, user: User, now: datetime, days: int) -> UserRestriction:
        """US-10 AC2 / D-17(개정): 노쇼 기준 이상일 때 호출 (회원 행은 호출자가 이미 잠금).

        - 활성 제한이 없으면: UserRestriction(source=AUTO_NO_SHOW, starts_at=now,
          ends_at=now+days) 추가
        - 이미 활성 제한이 있으면: 종료일 = max(기존 ends_at, now+days) — 관리자가 더 길게
          건 제한은 줄이지 않음
          · 늘려야 하면 기존 행을 고치지 않고 AUTO_NO_SHOW 행을 새로 추가한다 (누가 언제
            건 제한인지 이력이 남고, find_active는 가장 늦게 끝나는 행을 보므로 결과는 max)
          · 기존 제한이 더 길면 새 행 없이 기존 제한을 그대로 반환
        - 그다음 self.cancel_upcoming_reservations(user.id, now, CancelOrigin.SYSTEM) (D-51 ②)
        반환: 지금 적용 중인(가장 늦게 끝나는) 제한
        """
        new_end = now + timedelta(days=days)
        active = restriction_repository.list_active(self.db, user.id, now)
        if active and active[0].ends_at >= new_end:
            restriction = active[0]
        else:
            restriction = restriction_repository.add(
                self.db,
                UserRestriction(
                    user_id=user.id,
                    source=RestrictionSource.AUTO_NO_SHOW,
                    starts_at=now,
                    ends_at=new_end,
                    reason="노쇼 누적",
                ),
            )
        self.cancel_upcoming_reservations(user.id, now, CancelOrigin.SYSTEM)
        return restriction

    def set_manual(self, admin: User, user_id: int, until: date, reason: str | None) -> User:
        """US-14 AC1 (FR-A-11·21): 관리자 수동 제한.

        - ends_at = until 다음 날 00:00 (그 날짜가 끝날 때까지 차단, D-51)
        - until이 오늘보다 이전이면 400 INVALID_RESTRICTION_DATE
        - 이미 활성 제한이 있으면 종료일을 새 값으로 갱신 (설계서 "제한 설정·기간 갱신")
        - 없으면 UserRestriction(source=ADMIN, starts_at=now, ends_at=…, reason) 추가
        - 대상이 없거나 학생이 아니면 404 USER_NOT_FOUND
        - 회원 잠금(D-36) 후 같은 트랜잭션에서
          self.cancel_upcoming_reservations(user_id, now, CancelOrigin.ADMIN, admin.id) (D-51 ②)
        """
        with transaction(self.db):
            user = user_repository.lock_by_id(self.db, user_id)
            if user is None or user.role != Role.ROLE_STUDENT:
                raise NotFoundError("학생을 찾을 수 없습니다.", code="USER_NOT_FOUND")
            now = self.clock.now()
            if until < now.date() or until == date.max:
                raise BadRequestError(
                    "유효한 오늘 이후의 제한 일자를 선택해 주세요.", code="INVALID_RESTRICTION_DATE"
                )
            # D-51: 과거 제한 이력을 덮어쓰지 않고 새 관리자 설정으로 교체한다.
            for active in restriction_repository.list_active(self.db, user_id, now):
                active.released_at = now
            restriction_repository.add(
                self.db,
                UserRestriction(
                    user_id=user_id,
                    source=RestrictionSource.ADMIN,
                    starts_at=now,
                    ends_at=datetime.combine(until + timedelta(days=1), datetime.min.time()),
                    reason=reason,
                ),
            )
            self.cancel_upcoming_reservations(user_id, now, CancelOrigin.ADMIN, admin.id)
        return user

    def release(self, admin: User, user_id: int) -> User:
        """US-14 AC2 (FR-A-11·21): 활성 제한 전부에 released_at = now → 즉시 예약 가능.

        노쇼 카운터는 건드리지 않는다 (초기화는 NoShowService.reset, D-17).
        제한 때문에 취소된 예약은 복구하지 않는다 (D-51 ⑥).
        활성 제한이 없어도 오류 없이 그대로 반환.
        """
        with transaction(self.db):
            user = user_repository.lock_by_id(self.db, user_id)
            if user is None or user.role != Role.ROLE_STUDENT:
                raise NotFoundError("학생을 찾을 수 없습니다.", code="USER_NOT_FOUND")
            now = self.clock.now()
            for active in restriction_repository.list_active(self.db, user_id, now):
                active.released_at = now
        return user

    def cancel_upcoming_reservations(
        self,
        user_id: int,
        now: datetime,
        origin: CancelOrigin,
        cancelled_by: int | None = None,
    ) -> int:
        """D-44·D-51 ②: 제한이 걸린 학생의 시작 전 예약을 모두 취소. 취소한 건수 반환.

        **호출하는 쪽의 트랜잭션 안에서, 회원 행을 이미 잠근 상태로** 부른다 (D-36).
          1. reservation_repository.find_upcoming_reserved_for_user(db, user_id, now)
             (status = RESERVED AND start_at > now)
          2. 건마다 예약 잠금 후 다시 확인(아직 RESERVED인가) →
             status = CANCELLED, cancel_reason = RESTRICTION_CANCEL_REASON,
             cancel_origin = origin, cancelled_by = cancelled_by, cancelled_at = now,
             penalty_applied = False
        - NoShowEvent를 만들지 않고 no_show_count도 그대로 (노쇼가 아님)
        - CANCELLED는 겹침 검사 대상이 아니므로 좌석은 즉시 가용
        US-10(자동 제한)·US-14(수동 제한) 공용 — US-10 담당이 만들고 US-14가 사용.
        """
        cancelled = 0
        for candidate in reservation_repository.find_upcoming_reserved_for_user(
            self.db, user_id, now
        ):
            reservation = reservation_repository.lock_by_id(self.db, candidate.id)
            # 잠그는 사이 취소됐으면 건너뜀 (시작 전이라 체크인은 불가하지만 방어적으로 확인)
            if reservation is None or reservation.status != ReservationStatus.RESERVED:
                continue
            reservation.status = ReservationStatus.CANCELLED
            reservation.cancel_reason = RESTRICTION_CANCEL_REASON
            reservation.cancel_origin = origin
            reservation.cancelled_by = cancelled_by
            reservation.cancelled_at = now
            reservation.penalty_applied = False
            cancelled += 1
        return cancelled
