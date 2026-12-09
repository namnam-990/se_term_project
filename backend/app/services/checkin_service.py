"""CheckInService — US-08 예약 시작 15분 이내 QR 체크인 (FR-C-02·03). Sprint 2 스켈레톤.

담당: US-08 담당자 (sprint2-plan.md)
설계서 Core Flow 2: "도서관 단말 또는 웹/앱 카메라로 스캔하며, 본인·토큰·RESERVED·시작 후
  15분 이내를 검증"

결정
- D-30: 학생이 가진 QR을 **도서관 단말기**가 스캔.
  단말기 = 단말기 전용 ROLE_ADMIN 계정 `kiosk`로 띄운 /kiosk 화면.
  그래서 요청자는 단말기(관리자)이고, 설계서의 '본인' 검증은 "본인에게만 발급된 QR 토큰을
    가졌는가"로 확인.
- D-31: 단말기 카메라 스캔만. 코드 직접 입력·학생 앱 카메라는 구현하지 않음.
- D-32: 체크인 가능 = 시작 ≤ 지금 < 시작 + check_in_minutes (D-14·D-26과 같은 반열린 구간)
- D-36: 잠금 순서 회원 → 좌석 → 예약. 체크인은 회원 값을 바꾸지 않으므로 **예약 행만** 잠근다.
  노쇼 스케줄러(회원 → 예약)와 동시에 와도 예약 잠금 + 상태 재확인으로 하나만 확정.
- D-51: 제한이 걸리면 시작 전 예약은 취소되지만, 이미 시작된 예약(체크인 대기)은 남으므로
  제한 중이어도 체크인 허용. 이 서비스는 제한 여부를 검사하지 않는다.
"""

import hmac
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.database import transaction
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models import Reservation, ReservationStatus
from app.repositories import reservation_repository
from app.services.policy_service import PolicyService
from app.services.qr_service import qr_token


class CheckInService:
    def __init__(self, db: Session, clock: Clock):
        self.db, self.clock = db, clock

    def check_in(self, reservation_id: int, token: str) -> Reservation:
        """US-08 AC1~3.

        with transaction(db):
          1. reservation_repository.lock_by_id → 없으면 404 RESERVATION_NOT_FOUND
          2. 토큰 검증: hmac.compare_digest(token, qr_service.qr_token(reservation_id)) →
            틀리면 400 INVALID_QR
             (토큰은 예약 ID로 다시 계산되므로 학생이 QR 화면을 먼저 열지 않았어도 검증 가능, D-29)
          3. 상태: CHECKED_IN이면 409 ALREADY_CHECKED_IN, RESERVED가 아니면 409
            RESERVATION_NOT_ACTIVE
          4. 시간: now < start_at 또는 now ≥ start_at + check_in_minutes → 409 CHECKIN_WINDOW
             (안내: "체크인은 예약 시작부터 15분 이내에만 가능합니다." — 분은 정책 값)
          5. status = CHECKED_IN, checked_in_at = now
        반환한 예약은 ReservationResponse로 변환된다.
        """
        now = self.clock.now()
        with transaction(self.db):
            # 1. 예약 행만 잠금 (D-36) — 노쇼 자동 취소와 동시에 와도 하나만 확정
            reservation = reservation_repository.lock_by_id(self.db, reservation_id)
            if reservation is None:
                raise NotFoundError("예약을 찾을 수 없습니다.", code="RESERVATION_NOT_FOUND")

            # 2. 본인에게 발급된 QR인가 (D-29·D-30). 비교 시간이 같은 compare_digest 사용
            if not hmac.compare_digest(token, qr_token(reservation.id)):
                raise BadRequestError("유효하지 않은 QR 코드입니다.", code="INVALID_QR")

            # 3. 상태 (AC2) — 잠금 '후' 다시 본 상태라 자동 취소가 먼저 끝났으면 여기서 거부
            if reservation.status == ReservationStatus.CHECKED_IN:
                raise ConflictError("이미 체크인된 예약입니다.", code="ALREADY_CHECKED_IN")
            if reservation.status != ReservationStatus.RESERVED:
                raise ConflictError(
                    "취소되었거나 이용이 끝난 예약이라 체크인할 수 없습니다.",
                    code="RESERVATION_NOT_ACTIVE",
                )

            # 4. 시간 (AC3, D-32): 시작 ≤ now < 시작 + check_in_minutes
            minutes = PolicyService(self.db).current().check_in_minutes
            deadline = reservation.start_at + timedelta(minutes=minutes)
            if not (reservation.start_at <= now < deadline):
                raise ConflictError(
                    f"체크인은 예약 시작부터 {minutes}분 이내에만 가능합니다. "
                    f"(체크인 가능 시간: {reservation.start_at:%H:%M} ~ {deadline:%H:%M} 전)",
                    code="CHECKIN_WINDOW",
                )

            # 5. 확정 (AC1)
            reservation.status = ReservationStatus.CHECKED_IN
            reservation.checked_in_at = now
        return reservation
