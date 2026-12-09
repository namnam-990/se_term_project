"""NoShowEvent 저장·초기화 — US-10·11·14 (Sprint 2, 스켈레톤).

설계서: NoShowEvent.reservation_id UNIQUE → 같은 예약이 두 번 집계되지 않음 (이중 노쇼 방지).
초기화(FR-A-12)는 행을 지우지 않고 reset_at만 기록 → "노쇼 누적 초기화·이력 보존".
"""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import NoShowEvent


def exists_for_reservation(db: Session, reservation_id: int) -> bool:
    """US-10·11: 이 예약이 이미 노쇼로 집계됐는가 (이중 집계 방지 — UNIQUE 전에 먼저 확인)."""
    return (
        db.scalar(select(NoShowEvent.id).where(NoShowEvent.reservation_id == reservation_id))
        is not None
    )


def add(db: Session, event: NoShowEvent) -> NoShowEvent:
    """US-10·11: 노쇼 1건 기록. 호출 전에 exists_for_reservation으로 확인한다.

    그래도 겹치면 reservation_id UNIQUE가 IntegrityError로 막아 트랜잭션 전체가 롤백된다.
    """
    db.add(event)
    db.flush()
    return event


def mark_reset(db: Session, user_id: int, now: datetime) -> int:
    """US-14 AC3: 그 학생의 아직 초기화 안 된 노쇼(reset_at IS NULL)에 reset_at = now. 바뀐
    행 수 반환."""
    result = db.execute(
        update(NoShowEvent)
        .where(NoShowEvent.user_id == user_id, NoShowEvent.reset_at.is_(None))
        .values(reset_at=now)
    )
    return result.rowcount
