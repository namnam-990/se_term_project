"""NoShowService — US-10 노쇼 자동 취소·카운터·자동 제한, US-11 패널티, US-14 초기화. Sprint
2 스켈레톤.

담당: US-10 담당자 (run·apply_penalty — apply_penalty는 공유 부품)
      US-14 담당자 (reset) — sprint2-plan.md
명세서: FR-C-04, FR-X-10~13, FR-X-22, FR-A-12 / 설계서 Core Flow 3

결정
- D-37: 업무 로직은 전부 여기. 스케줄러(core/scheduler.py)는 run()을 호출만 한다.
        테스트는 FixedClock으로 run()을 직접 호출 (명세서 4.2 시간 조작).
- D-34: 마감(시작+15분) 후 run()이 처리할 때까지 좌석 점유 유지. 처리 순간 AUTO_CANCELLED →
  즉시 가용(FR-X-13).
- D-36: 잠금 순서 회원 → 예약. 건마다 트랜잭션 1개 (한 건 실패해도 나머지는 처리, 실패 건은
  다음 실행에서 재검사).
- D-17(개정): 카운터 +1 후 카운터 ≥ no_show_threshold면 RestrictionService로 restriction_days 제한.
        3회째부터 노쇼마다 다시 제한, 이미 제한 중이면 종료일 = max(기존, 지금+일수).
        자동 해제는 제한만 끝냄 — **카운터는 그대로**. 0으로 만드는 건 reset()뿐. 카운터는
          3에서 멈추지 않음(FR-X-11).
- D-41: 관리자 강제 취소의 패널티도 apply()를 같이 쓴다 (source=ADMIN).
- 제한 시작·노쇼 발생 시각 = 처리 시각(now) (Backlog US-10 AC2 "노쇼 처리가 완료되면 즉시").
"""

import logging
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.database import transaction
from app.core.exceptions import NotFoundError
from app.models import CancelOrigin, NoShowEvent, Reservation, ReservationStatus, Role, User
from app.repositories import no_show_event_repository, reservation_repository, user_repository
from app.services.policy_service import PolicyService
from app.services.restriction_service import RestrictionService

log = logging.getLogger("lsrs.no_show")


class NoShowService:
    def __init__(self, db: Session, clock: Clock):
        self.db, self.clock = db, clock

    def run(self) -> int:
        """US-10 AC1: 스케줄러가 10분마다 호출. 처리한 건수 반환.

        now = clock.now()
        ids = reservation_repository.find_no_show_candidates(db, now, policy.check_in_minutes)
        for id in ids: 건마다 try: self._auto_cancel(id) except: 로그 남기고 다음 건
        """
        now = self.clock.now()
        minutes = PolicyService(self.db).current().check_in_minutes
        candidate_ids = reservation_repository.find_no_show_candidates(self.db, now, minutes)

        processed = 0
        for reservation_id in candidate_ids:
            try:
                if self._auto_cancel(reservation_id):
                    processed += 1
            except Exception:  # noqa: BLE001 — 한 건 실패해도 나머지 처리, 다음 실행에서 재검사
                log.exception("노쇼 자동 취소 실패: reservation_id=%s", reservation_id)
        return processed

    def _auto_cancel(self, reservation_id: int) -> bool:
        """US-10 AC1~2: 후보 1건 처리. 처리했으면 True, 이미 처리됐거나 조건이 바뀌었으면 False.

        with transaction(db):
          1. 예약을 잠금 없이 읽어 user_id 확인 → user_repository.lock_by_id (회원 먼저, D-36)
          2. reservation_repository.lock_by_id → **다시 확인**: 아직 RESERVED이고 마감이 지났는가
             (그 사이 체크인·취소됐으면 False — 체크인과 경합 시 하나만 확정, 설계서 Core Flow 3)
          3. status = AUTO_CANCELLED, cancel_origin = SYSTEM, cancelled_at = now
          4. self.apply_penalty(user_id, reservation_id, CancelOrigin.SYSTEM)
        """
        with transaction(self.db):
            # 1. 잠금 없이 user_id만 확인 → 회원 먼저 잠금 (D-36: 회원 → 예약)
            snapshot = self.db.get(Reservation, reservation_id)
            if snapshot is None:
                return False
            user_repository.lock_by_id(self.db, snapshot.user_id)

            # 2. 예약 잠금 후 다시 확인 — 그 사이 체크인·취소됐으면 건너뜀 (Core Flow 3)
            reservation = reservation_repository.lock_by_id(self.db, reservation_id)
            now = self.clock.now()
            minutes = PolicyService(self.db).current().check_in_minutes
            if (
                reservation is None
                or reservation.status != ReservationStatus.RESERVED
                or now < reservation.start_at + timedelta(minutes=minutes)
            ):
                return False

            # 3. 자동 취소 → 좌석 즉시 가용 (FR-X-13)
            reservation.status = ReservationStatus.AUTO_CANCELLED
            reservation.cancel_origin = CancelOrigin.SYSTEM
            reservation.cancelled_at = now

            # 4. 노쇼 반영 (카운터 +1, 3회째부터 제한 + 시작 전 예약 취소)
            self.apply_penalty(reservation.user_id, reservation.id, CancelOrigin.SYSTEM)
        return True

    def apply_penalty(self, user_id: int, reservation_id: int, source: CancelOrigin) -> bool:
        """노쇼 1건 반영 — US-10(source=SYSTEM)·US-11(source=ADMIN, 패널티 선택 시) 공용.

        **호출하는 쪽의 트랜잭션 안에서, 회원 행을 이미 잠근 상태로** 부른다 (D-36).
          1. NoShowEvent(user_id, reservation_id, source, occurred_at=now) 추가 (UNIQUE →
            이중 집계 방지)
          2. user.no_show_count += 1
          3. no_show_count ≥ policy.no_show_threshold 이면
             RestrictionService.apply_no_show_restriction(user, now, policy.restriction_days)
             → 이 안에서 시작 전 예약도 취소됨 (D-51, 노쇼 카운터는 그대로)
          4. reservation.penalty_applied = True
        반환: 반영했으면 True, 이 예약이 이미 집계돼 있으면 아무것도 바꾸지 않고 False.
        """
        if no_show_event_repository.exists_for_reservation(self.db, reservation_id):
            return False  # 이중 집계 방지 (재실행·관리자 패널티 중복)

        now = self.clock.now()
        user = self.db.get(User, user_id)  # 호출자가 이미 잠금 → 세션에 있는 같은 객체
        reservation = self.db.get(Reservation, reservation_id)
        if user is None or reservation is None:
            raise ValueError(f"apply_penalty 대상 없음: user={user_id}, rsv={reservation_id}")

        no_show_event_repository.add(
            self.db,
            NoShowEvent(
                user_id=user_id, reservation_id=reservation_id, source=source, occurred_at=now
            ),
        )
        user.no_show_count = (user.no_show_count or 0) + 1
        reservation.penalty_applied = True

        policy = PolicyService(self.db).current()
        if user.no_show_count >= policy.no_show_threshold:  # D-17(개정): 3회째부터 매번
            RestrictionService(self.db, self.clock).apply_no_show_restriction(
                user, now, policy.restriction_days
            )
        return True

    def reset(self, admin: User, user_id: int) -> User:
        """US-14 AC3 (FR-A-12): 노쇼 카운터 0 + 이력 보존 (설계서 "노쇼 누적 초기화·이력 보존").

        with transaction(db):
          1. user_repository.lock_by_id → 없거나 학생이 아니면 404 USER_NOT_FOUND
          2. user.no_show_count = 0
          3. no_show_event_repository.mark_reset(db, user_id, now)  # 행은 지우지 않음
        진행 중인 이용 제한은 풀지 않는다 (해제는 RestrictionService.release, D-51).
        카운터가 이미 0이어도 오류 없이 그대로 반환.
        """
        with transaction(self.db):
            user = user_repository.lock_by_id(self.db, user_id)
            if user is None or user.role != Role.ROLE_STUDENT:
                raise NotFoundError("학생을 찾을 수 없습니다.", code="USER_NOT_FOUND")
            user.no_show_count = 0
            no_show_event_repository.mark_reset(self.db, user_id, self.clock.now())
        return user
