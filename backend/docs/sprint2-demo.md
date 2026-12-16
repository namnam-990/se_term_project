# Sprint 2 데모 준비 (최종 데모)

> 기준: 「텀 프로젝트 데모 준비 및 평가 루브릭」. 팀당 약 10분(시연 5~6분, Q&A 4~5분).
> 이 문서는 **제출하지 않고 팀이 보면서 진행**하는 시연 메모입니다. 형식은 [`sprint1-demo.md`](sprint1-demo.md)와 같습니다.
> PPT에는 ① 주제·기술 스택, ⑥ Git 이력, 그리고 [권장] **Backlog·설계서와 달라진 점**만 넣습니다(6장).

## 0. 채점 기준 요약

Sprint 1과 같은 루브릭 항목입니다. 배점은 최종 데모 루브릭에서 다시 확인하세요.

| 항목 | 만점 조건 | 이 문서에서 대비하는 곳 |
|---|---|---|
| 1. 핵심 시나리오 동작 (팀) | Sprint 2 US의 AC가 **모두** 시연되고 끊김 없이 동작 | 2장 시연 순서 |
| 2. 예외·경계 처리 (팀) | 중복·경계값·잘못된 입력·권한 오류 처리 | 3장 예외 케이스 |
| 3. 코드·설계 설명 (개인) | 왜 그렇게 동작하는지 + 설계 근거 + **AI 생성 vs 직접 수정·검증 구분** | 4장 코드 설명 |
| 4. 계획·설계 일치, 운영 (팀) | Backlog·설계서와 일치(다르면 이유 설명), 시간 내 안정 진행 | 1장 점검, 6장 차이 |

**보류(재시연) 조건**: 시연 환경에서 실행 안 됨 / 아무도 핵심 로직 설명 못 함 / 설계서 없이 개발한 정황

**Sprint 2 범위**: Backlog Sprint 2 전체 11개 — Must 9개(US-07 QR · US-08 체크인 · US-10 노쇼 · US-11 강제 취소 · US-12 대시보드 · US-13 학생 검색 · US-14 제한·초기화 · US-15 정책 전환 · US-19 퇴실) + Could 2개(US-16 통계 · US-17 관리자 권한).

---

## 1. 데모 전 준비 (전날 또는 당일 시작 전, 약 15분)

> 날짜 표기: **D** = 데모 당일, **D+1** = 다음 날.

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
docker compose up -d db
python -m scripts.init_db --reset          # ⚠️ 전부 삭제 — 준비를 시작할 때 1번만
python -m scripts.seed --reset-policy      # 좌석 40석 + 계정 6개(kiosk 포함) + 기본 정책
pytest                                     # 단위 테스트 전부 통과 확인 (243 passed 기준)
uvicorn app.main:app --reload                 # 노트북 한 대로 시연 (휴대폰 사용 안 함)
```

- [ ] `.env`에 `SCHEDULER_ENABLED=true` (노쇼 자동 처리 10분 주기, 없으면 기본값 true)
- [ ] seed 출력에 `kiosk (체크인 단말기): kiosk / Kiosk!2345` 표시
- [ ] `202200004`의 이용 제한은 seed 실행 시점부터 3일 → **데모 3일 이내에 seed 실행**
- [ ] 노트북 브라우저에서 `http://localhost:8000` 접속 확인 (카메라는 localhost 또는 HTTPS에서만 동작)

### 1.1 체크인 시연 장비 (노트북 1대, 휴대폰 사용 안 함)

체크인은 **학생이 가진 QR을 도서관 단말기가 스캔**하는 흐름입니다 (D-30). 시연은 노트북 한 대에서 **QR 발급 화면**과 **단말기 스캔 화면**을 보여 줍니다.

| 창 | 브라우저 | 주소 | 계정 | 보여 줄 것 |
|---|---|---|---|---|
| 창 A (학생) | Chrome 일반 창 | `http://localhost:8000` | `202200001` | 내 예약 → "QR 보기" (QR 발급) |
| 창 B (관리자) | Chrome 시크릿 창 | `http://localhost:8000/admin` | `admin` | 대시보드·학생 관리·정책·통계 |
| 창 C (단말기) | Edge 등 다른 브라우저 | `http://localhost:8000/kiosk` | `kiosk` | 웹캠 스캔 화면 |

- 같은 노트북 화면에 뜬 QR은 그 노트북 웹캠으로 비출 수 없습니다. 그래서 스캔 화면을 보여 준 뒤, 창 C 개발자 도구(F12) 콘솔에서 **웹캠이 QR을 읽었을 때 부르는 함수 `submitCheckIn("QR 문자열")`**에 1.3 ④에서 출력한 QR 문자열을 넣어 체크인합니다. 화면 문구·서버 API(`POST /api/reservations/{id}/check-in`)·검증은 실제 스캔과 같습니다.
- QR 문자열은 QR 이미지에 인코딩된 값과 같습니다 (`LSRS|r=<예약ID>|seat=<좌석>|t=<토큰>`, 예약마다 고정, D-29). **Q&A에서 질문이 나오면 이렇게 진행했다고 그대로 설명**하고, 대체한 것은 jsQR 라이브러리가 웹캠 영상에서 문자열을 읽는 단계뿐이고, 체크인 판정(토큰·시간·중복)은 화면과 자동 테스트(3장)로 검증한다고 답합니다.
- 창 C 콘솔에 처음 붙여 넣을 때 Chrome/Edge가 막으면 안내대로 `allow pasting`을 입력합니다.

### 1.2 시연 데이터 준비

1. [ ] `202200001`로 로그인 → **D+1** 예약 3건: **A-05** 10:00~12:00, **A-06** 13:00~14:00, **A-09** 15:00~17:00 → 로그아웃
2. [ ] `202200002`로 로그인 → **D+1** 예약 2건: **A-07** 10:00~11:00, **A-08** 15:00~16:00 → 로그아웃
3. [ ] `202200002`의 노쇼 횟수를 2로 (3회째 노쇼 → 이용 제한 시연용)
```powershell
docker compose exec db mysql -ulsrs -plsrs_pw lsrs -e "UPDATE users SET no_show_count=2 WHERE login_id='202200002';"
```

### 1.3 시각 맞추기 명령 (시연 중에 붙여 넣기)

체크인은 **예약 시작부터 15분 안**에만 되고, 노쇼는 **15분이 지나야** 생기므로 데모 시간에 맞춰 예약 시각만 옮깁니다.
**Q&A에서 질문이 나오면 이렇게 준비했다고 그대로 설명합니다.** (자동 테스트는 FixedClock으로 같은 경계를 검증, 3장)

```powershell
# ① 체크인용: 202200001의 A-05 예약을 '2분 전 시작'으로 (US-08 직전에 실행)
docker compose exec db mysql -ulsrs -plsrs_pw lsrs -e "UPDATE reservations r JOIN users u ON r.user_id=u.id JOIN seats s ON r.seat_id=s.id SET r.start_at=DATE_SUB(NOW(), INTERVAL 2 MINUTE), r.end_at=DATE_ADD(NOW(), INTERVAL 2 HOUR) WHERE u.login_id='202200001' AND s.seat_number='A-05' AND r.status='RESERVED';"

# ② 노쇼용: 202200002의 A-07 예약을 '20분 전 시작'으로 (US-10 직전에 실행)
docker compose exec db mysql -ulsrs -plsrs_pw lsrs -e "UPDATE reservations r JOIN users u ON r.user_id=u.id JOIN seats s ON r.seat_id=s.id SET r.start_at=DATE_SUB(NOW(), INTERVAL 20 MINUTE), r.end_at=DATE_ADD(NOW(), INTERVAL 40 MINUTE) WHERE u.login_id='202200002' AND s.seat_number='A-07' AND r.status='RESERVED';"

# ③ 노쇼 작업 즉시 실행 (10분 주기를 기다리지 않음 — 스케줄러가 부르는 것과 같은 NoShowService.run())
python -c "from app.core.database import SessionLocal; from app.core.clock import Clock; from app.services.no_show_service import NoShowService; print('노쇼 처리', NoShowService(SessionLocal(), Clock()).run(), '건')"

# ④ 체크인 QR 문자열 출력 (QR 이미지에 들어 있는 값과 같음) — 1.2 준비 후 1번 실행해 A-05·A-06 줄을 메모장에 복사
python -c "from app.core.database import SessionLocal; from app.models.reservation import Reservation; from app.models.user import User; from app.services.qr_service import build_payload; db=SessionLocal(); [print(r.seat_number, build_payload(r.id, r.seat_number)) for r in db.query(Reservation).join(User, Reservation.user_id == User.id).filter(User.login_id == '202200001', Reservation.status == 'RESERVED').order_by(Reservation.start_at)]"
```

### 1.4 화면 준비

- [ ] **창 A(Chrome 일반)**: `202200001` 로그인 → "내 예약"
- [ ] **창 B(Chrome 시크릿)**: `admin` 로그인 → `/admin` 대시보드
- [ ] **창 C(Edge 등)**: `kiosk` 로그인 → `/kiosk` (카메라 권한 허용, "예약한 학생의 QR 코드를 카메라에 비춰 주세요." 확인) → F12 콘솔 열어 두기
- [ ] 1.3 ④ 출력(A-05·A-06 QR 문자열)을 메모장에 붙여 두기
- [ ] 명령 실행용 PowerShell 창 (1.3 명령 미리 붙여 두기), 테스트 실행용 창 (3장)
- [ ] IDE에 팀원별 핵심 파일 열어두기 (4장)
- [ ] GitHub Insights → Contributors / PR 목록(#11~#17) 탭

**테스트 계정** (`scripts/seed.py`)

| 계정 | 상태 | 비밀번호 | 용도 |
|---|---|---|---|
| `202200001` | 학생 ACTIVE | `Student!234` | 주 시연 계정 (창 A): QR·체크인·퇴실 |
| `202200002` | 학생 ACTIVE, 노쇼 2회(1.2) | `Student!234` | 3회째 노쇼 → 자동 제한·시작 전 예약 취소 |
| `202200004` | 학생 + 이용 제한 3일 | `Student!234` | (예비) 제한 학생 예약 거부 |
| `admin` | 관리자 | `Admin!2345` | 대시보드·학생 관리·정책 (창 B) |
| `kiosk` | 단말기 전용 (ROLE_ADMIN) | `Kiosk!2345` | `/kiosk` 체크인 단말 (창 C) |

---

## 2. 시연 순서 (US별)

문구는 현재 main 코드에서 화면에 실제로 나오는 문장입니다. 시간 배분 목표: 약 5분 30초 (⏱ 누적).

### US-07·08·12 QR 발급 → 단말기 체크인 → 대시보드 ⏱ 0:00~2:00
| AC | 입력 | 보여야 할 것 |
|---|---|---|
| 준비 | PowerShell에서 **1.3 ①** 실행 | |
| US-12 AC1·2 | 창 B 대시보드 "새로고침" | 지표 "이용 인원 0명 · 잔여 좌석 39석", 범례 3색(빈 좌석·사용 중·체크인 대기), **A-05 '체크인 대기'**(주황), "마지막 갱신: … (30초마다 자동 갱신)" |
| US-07 AC1 | 창 A "내 예약" → A-05 행 **"QR 보기"** | QR 이미지 + "A-05 좌석 · 체크인 단말기에 QR을 보여 주세요." (다시 열어도 같은 QR, D-33) |
| US-08 화면 | 창 C 단말기 화면 | 웹캠 영상 + "예약한 학생의 QR 코드를 카메라에 비춰 주세요." + 체크인 가능 시간 "15분"(정책 값) |
| US-08 AC1 | 창 C 콘솔 `submitCheckIn("<A-05 QR 문자열>")` (1.1 참고) | "체크인 완료 — 좌석 A-05 (HH:MM~HH:MM)" (초록) |
| US-12 AC3 | 창 B "새로고침" | **A-05 '사용 중'**, "이용 인원 1명", 가동률 2.5% |
| US-08 AC2 | 같은 명령을 한 번 더 실행 | "이미 체크인된 예약입니다." |
| US-08 AC3 | 창 A A-06(D+1 13:00) "QR 보기" → 창 C 콘솔 `submitCheckIn("<A-06 QR 문자열>")` | "체크인은 예약 시작부터 15분 이내에만 가능합니다. (체크인 가능 시간: 13:00 ~ 13:15 전)" |
| US-08 AC2 보충 | (시간 여유 시) 창 C 콘솔 `submitCheckIn("https://example.com")` (LSRS가 아닌 QR 내용) | "LSRS 체크인 QR이 아닙니다. 내 예약 화면의 QR을 보여 주세요." |

> 잘못된 토큰(위조 QR) 거부(400 INVALID_QR), 타인 QR 조회 403(US-07 AC3)은 화면으로 만들기 어려워 **자동 테스트로 제시** (3장).
> US-12 D-52: 화면을 열어 두면 30초마다 자동으로 바뀝니다. "새로고침"은 바로 보여 주기 위한 버튼입니다.

### US-13 학생 검색 ⏱ 2:00~2:30 — 창 B `/admin/users`
| AC | 입력 | 보여야 할 것 |
|---|---|---|
| AC1 | 메뉴 "학생 관리" | 전체 학생 목록 (학번·이메일·계정 상태·노쇼·이용 제한·예약), "학생 N명" |
| AC2 | 좌석번호 `A-05` → 검색 | `202200001` 1명, 예약 칸 "A-05 · … · 체크인 완료" (지금 점유 + 오늘 남은 예약 기준, D-43) |
| AC3 | 학번 `202299999` → 검색 | "검색 결과가 없습니다." (오류 아님) |

### US-19 퇴실 ⏱ 2:30~3:00 — 창 A
| AC | 입력 | 보여야 할 것 |
|---|---|---|
| AC1 | "내 예약" → A-05 행 **"퇴실"** → 확인 창 "A-05 좌석에서 퇴실할까요? 퇴실하면 좌석이 반환됩니다." | "퇴실했습니다. 좌석이 반환되었으며 노쇼 패널티는 없습니다." → 상태 '이용 완료', 창 B 새로고침하면 A-05 '빈 좌석' |
| AC2~4 | (설명) "퇴실" 버튼은 '사용 중' 예약에만 표시 | 체크인 전·취소 거부, 타인 403, 노쇼 불변 → 자동 테스트 |

### US-10 노쇼 자동 처리 + 이용 제한 ⏱ 3:00~4:00
| AC | 입력 | 보여야 할 것 |
|---|---|---|
| 준비 | **1.3 ②** 실행 → 창 B 새로고침 | A-07 '체크인 대기' (마감이 지났어도 처리 전까지는 점유 유지, D-34) |
| AC1 | **1.3 ③** 실행 (스케줄러가 10분마다 부르는 것과 같은 함수) | 터미널 "노쇼 처리 1 건" → 창 B 새로고침하면 A-07 '빈 좌석' |
| AC2 | 창 B 학생 관리 → 학번 `202200002` 검색 | 노쇼 **3**, 이용 제한 "YYYY-MM-DD HH:MM까지" (처리 시각 + 3일) |
| D-51 | 같은 행의 예약 칸 | "현재·예정 예약 없음" ← D+1 A-08 예약도 **자동 취소됨** (노쇼 횟수는 늘지 않음) |
| AC2 확인 | 창 A 로그아웃 → `202200002` 로그인 → 아무 좌석 예약 | "이용 제한 중이라 예약할 수 없습니다. 해제일: YYYY-MM-DD HH:MM" |
| AC3·4 | (설명) 3일 뒤 자동 해제, 15분·3일 경계 | 자동 테스트 (FixedClock으로 10:14 처리 안 함 / 10:15 처리, 해제 정각) |

> 같은 학생 화면 "내 예약"에서 A-07 '자동 취소', A-08 '취소'로 보여 줘도 됩니다.

### US-14·11 제한 해제·초기화, 강제 취소 ⏱ 4:00~5:00 — 창 B `/admin/users`
| AC | 입력 | 보여야 할 것 |
|---|---|---|
| US-14 AC2 | `202200002` 행 "제한 해제" → 확인 | "처리되었습니다." → 이용 제한 '없음' (노쇼 3은 그대로) |
| US-14 AC3 | 같은 행 "노쇼 초기화" → 확인 | 노쇼 **0** (이력은 보존, 진행 중 제한은 풀지 않음) |
| US-14 AC2 확인 | 창 A(`202200002` 로그인 상태)에서 다시 예약 | 예약 성공 |
| US-11 AC3 | 학번 `202200001` 검색 → A-09 "강제 취소" → 사유 선택 없이 "확인" | 브라우저가 "사유 선택" 칸을 먼저 막음 (서버도 400 "취소 사유를 선택해 주세요.") |
| US-11 AC2 | 사유 '시설 점검' + **"노쇼 패널티 부여"** 체크 → 확인 | "처리되었습니다." → `202200001` 노쇼 **1**, A-09 사라짐 (좌석 즉시 반환) |
| US-14 AC1 | `202200001` "제한 설정" → 날짜 = D → 확인 | 이용 제한 "D+1 00:00까지", D+1 **A-06 예약 자동 취소** (D-51) → 바로 "제한 해제" |

> US-11 AC1(패널티 없이 취소)은 AC2와 같은 화면에서 체크만 빼면 됩니다. 시간이 남으면 시연, 아니면 자동 테스트.

### US-15 정책 전환 ⏱ 5:00~5:45 — 창 B `/admin/policy` + 창 A
| AC | 입력 | 보여야 할 것 |
|---|---|---|
| AC1 | "시험 기간 정책 사용" 체크 → 저장 | "시험 기간 정책을 저장했습니다. 새 예약부터 적용됩니다." |
| AC1·3 | 창 A 좌석 조회 D+1 10시~14시 | 정책 줄 "시험 기간 · 예약 가능 기간 당일~다음 날 · 최대 예약 3시간 · …" + "시험 기간에는 최대 3시간까지 예약할 수 있습니다. (현황 확인만 가능해요)" |
| AC3 | D+2 조회 | "당일~다음 날(MM월 DD일)까지만 조회할 수 있습니다. …" |
| AC2 | 체크 해제 → 저장 → 창 A 다시 조회 | "평상시 정책을 저장했습니다. …" → 정책 줄 "평상시 · … 오늘부터 7일 후까지 · 최대 예약 4시간" (코드 변경 없음) |

> 잘못된 값(최대 시간 0 등) 400, 기존 예약 유지(소급 없음, D-45)는 자동 테스트.
> 시간이 넘치면 줄일 후보: US-08 AC2 보충, US-14 AC1, US-15 AC3.

### US-16·17 통계·관리자 권한 ⏱ 5:45~6:15 — 창 B
| AC | 입력 | 보여야 할 것 |
|---|---|---|
| US-16 AC1 | 메뉴 "통계" (기본: 최근 7일) | 날짜별·시간대별 가동률 표 (오늘 A-05 체크인~퇴실 이용이 반영됨) |
| US-16 AC2 | 시작일을 종료일보다 늦게 → 조회 | "시작일이 종료일보다 늦습니다. 기간을 다시 선택해 주세요." |
| US-17 AC1 | 학생 관리 → `202200002` 행 "관리자 권한 부여" → 확인 | 아래 "관리자 계정" 목록에 `202200002` 추가 (학생 목록에서는 빠짐) |
| US-17 AC2 | 관리자 계정 목록의 `202200002` "권한 회수" → 확인 | 목록에서 빠지고 학생으로 돌아감 (회수 즉시 관리자 API 403은 자동 테스트) |
| US-17 AC3 | (설명) 본인 계정은 "본인 계정"으로 표시, 버튼 없음 | 서버도 400 `CANNOT_CHANGE_OWN_ROLE` → 자동 테스트 |

> US-16 AC3(이용 기록 없음 → 0%)은 자동 테스트. 집계 기준(운영 시간 안, 체크인~퇴실)은 D-54.

---

## 3. 예외·경계 케이스 (팀 선택 3개 + 자동 테스트)

루브릭 2번은 "중복·경계값·잘못된 입력·권한 오류"를 봅니다. Sprint 2 기능으로 네 유형을 모두 덮었습니다.

| # | 유형 | 시나리오 | 기대 결과 | 자동 테스트 |
|---|---|---|---|---|
| 1 | **중복(동시성)** | 마감 직전 체크인과 노쇼 자동 취소가 동시에 / 노쇼 작업 4개 동시 실행 / 관리자 강제 취소 vs 노쇼·퇴실 | 예약마다 **하나만 확정**, 노쇼는 예약당 1회만 집계 | `pytest -m integration -v tests/integration/test_us08_us10_race.py tests/integration/test_admin_races.py` |
| 2 | **경계값** | 체크인 10:00·10:14 허용, 09:59·10:15 거부 / 노쇼 10:14 처리 안 함, 10:15 처리 / 3회째부터 노쇼마다 3일 / 제한 해제 정각 | 반열린 구간 `시작 ≤ 지금 < 시작+15분` (D-32) | `pytest -v -k "us08_boundary or us08_ac3 or us10_ac1 or us10_ac3 or every_no_show"` |
| 3 | **권한 오류** | 학생이 체크인 API·관리자 API 호출 / 타인 예약 QR·퇴실 | 403 FORBIDDEN_ROLE / 403 NOT_OWNER | `pytest -v -k "student_cannot or other_students or student_forbidden or management_requires"` |
| (예비) | 잘못된 입력 | 위조 QR 토큰, 정책 잘못된 값, 과거 제한 날짜, 강제 취소 사유 없음 | 400 + 안내 | `pytest -v -k "invalid_token or invalid_values or past_date or reason_required or max_date"` |

화면으로 보여줄 수 없는 AC: `pytest -v -k "us07_ac3 or us08_ac2_invalid or run_twice or us19_ac2 or us19_ac3 or us19_ac4 or us11_ac3 or reset_no_show"`

통합 테스트는 `TEST_DATABASE_URL`이 필요합니다 (PowerShell):
`$env:TEST_DATABASE_URL="mysql+pymysql://lsrs:lsrs_pw@127.0.0.1:3306/lsrs_test?charset=utf8mb4"` → `pytest -m integration -v` (9 passed)

데모 직전 한 번에 확인: `pytest -v` → 통과 개수 화면(243 passed, 9 skipped)을 캡처해 두면 Q&A에서 바로 보여줄 수 있어요. skipped 9개 = MySQL 통합 테스트(따로 실행).

---

## 4. 코드 설명 준비 (개인 4점)

각자 **1~2분**, IDE에서 아래 순서로 말합니다.
1. 이 함수가 하는 일 (AC 한 줄)
2. **왜 이렇게 동작하는가** — 설계서 근거 (Core Flow, Business Rule, 명세서 FR, 결정 D-xx)
3. 다른 방법을 안 쓴 이유 (대안 질문 대비)
4. **AI가 만든 부분 / 내가 직접 고치고 검증한 부분** — 커밋·PR로 보여주기

| 담당 | 열어둘 파일·함수 | 꼭 설명할 "왜" | 예상 질문 |
|---|---|---|---|
| 조성민 (US-08·10·16·17, 공유 부품) | `services/checkin_service.py` `check_in` / `services/no_show_service.py` `run`, `_auto_cancel`, `apply_penalty` / `restriction_service.py` `cancel_upcoming_reservations` / `admin_service.py` `StatisticsService.statistics`, `AdminUserService.change_role` | 체크인은 왜 **예약만** 잠그고 노쇼는 **회원 → 예약** 순서인가(D-36, 교착 방지) / 잠근 **뒤에 상태를 다시 확인**하는 이유(체크인 vs 자동 취소 하나만 확정) / 노쇼 이중 집계를 어떻게 막나(재확인 + `reservation_id` UNIQUE) / 스케줄러에 로직을 두지 않은 이유(D-37, 시간 조작 테스트) / 가동률 식: 운영시간 안의 체크인~퇴실(미퇴실이면 min(종료, 지금)) ÷ (좌석 수 × 운영 분)(D-54) / 권한 회수가 바로 반영되는 이유(요청마다 DB에서 역할 확인, D-46), 본인 권한 변경은 400 `CANNOT_CHANGE_OWN_ROLE` | "마감 직전에 체크인과 자동 취소가 동시에 오면?" "서버가 꺼져 있던 동안 밀린 노쇼는?" "왜 3회째부터 매번 제한?" "체크인 안 한 예약은 가동률에 들어가나요?" "권한 회수하면 이미 로그인한 관리자는?" |
| 김현진 (US-07·12·15) | `services/qr_service.py` `qr_token`, `get_qr` / `admin_service.py` `AdminDashboardService.dashboard` / `policy_service.py` `update` | QR 토큰을 왜 HMAC으로 만들고 DB엔 해시만 저장하나(D-29, 위조 방지·재발급 없음) / 대시보드를 왜 3상태로(D-42), 가동률 식 / 정책 변경이 왜 코드 수정 없이 반영되나(조회·예약이 매번 정책을 읽음), 기존 예약은 왜 안 바꾸나(D-45) | "QR을 캡처해서 남이 쓰면?" "체크인 대기는 언제 빈 좌석이 되나요?" |
| 남준혁 (US-11·13·14·19) | `admin_service.py` `AdminReservationService.cancel`, `AdminUserService.list_users` / `restriction_service.py` `set_manual`, `release` / `reservation_service.py` `checkout` | 사유와 패널티를 왜 따로 고르나(D-39) / 사용 중 예약도 강제 취소되는 근거(D-40) / 제한 시 시작 전 예약을 왜 취소하나(D-44·51) / 좌석번호 검색 범위(D-43) / 퇴실은 왜 노쇼를 안 올리나 | "제한을 풀면 취소된 예약은 돌아오나요?" "노쇼 초기화하면 이력은?" |

**AI 생성 vs 직접 수정 구분 표** (각자 작성 → 스프린트 로그②에도 그대로 사용)

| 파일·함수 | AI가 만든 것 | 내가 고치거나 검증한 것 | 근거(테스트·커밋·PR) |
|---|---|---|---|
| 예) `qr_service.get_qr` | QR SVG를 `svg_inline()`으로 생성 | 화면 확인에서 QR이 빈 이미지로 나오는 문제 발견(xmlns 없음) → xmlns 포함 SVG로 수정, 학생 QR → 단말기 체크인까지 확인 | PR #17 |
| | | | |

> 스켈레톤(구조·스텁·AC 테스트 틀)은 AI가 만들었습니다. **`@pending`을 지운 테스트를 통과시키고, MySQL 통합 테스트와 화면에서 직접 확인한 과정**을 커밋·PR로 보여 주세요.

---

## 5. Git 이력 (PPT 6번)

- 기능별 브랜치 → `main`으로 PR 병합. Sprint 2 PR: #11 스켈레톤 · #12 결정 반영 · #13 공유 부품 · #14 US-08·10 · #15 US-11·13·14·19 · #16 US-07·12·15 · #17 QR 표시 수정
- PPT에 넣을 것: GitHub **Insights → Contributors** 캡처, 팀원별 커밋 수와 담당 US, PR 목록 캡처
- 리뷰 흔적: PR #16 리뷰에서 QR 표시 버그를 찾아 #17로 수정한 흐름은 "리뷰가 실제로 동작했다"는 예시로 쓸 수 있습니다

---

## 6. Backlog·설계서와 달라진 점 (PPT [권장] 항목)

**원칙**: 구현은 설계서를 따르고, 설계서가 정하지 않은 부분은 명세서를 근거로 정했습니다. Backlog는 수정 가능한 문서로 두고 변경 이력을 남겼습니다. 상세 근거는 [`decisions.md`](decisions.md) 5·6장.

| # | 달라진 점 | Backlog·설계서 | 구현 (근거) | 결정 |
|---|---|---|---|---|
| 1 | 퇴실 US-19 추가 | 설계서·문제정의서엔 있고 Backlog엔 없음 | Backlog v1.1.0 → **v1.2.0**에 US-19(Must/2) 추가, 변경 이력 기록 | D-01·47 |
| 2 | 체크인 요청자 | 설계서 API "본인(단말·카메라)" | 학생 QR을 **단말기 전용 계정 `kiosk`**가 스캔, '본인' = QR 토큰 (명세 FR-C-02 "도서관 내 단말기") | D-30 |
| 3 | 이용 제한 시 기존 예약 | 명세 FR-R-12는 "예약 생성 불가"만 | 제한이 걸리면 **시작 전 예약 모두 취소** (좌석 사유화·강제 노쇼 연쇄 방지) | D-44·51 |
| 4 | 노쇼 3회 이후 | 명세 "3회 누적 시 3일" | **3회째부터 노쇼마다 3일**, 이미 제한 중이면 더 긴 쪽 유지. 자동 해제는 횟수를 0으로 만들지 않음 | D-17 |
| 5 | 사용 중 예약 강제 취소 | 상태 전이 목록에 없음 | 설계서 "사용 중 강제 종료" 문구 근거로 허용, 퇴실 시각 기록 | D-40 |
| 6 | 관리자 대시보드 상태 | 좌석 조회는 4상태 | 관리자 그리드는 **3상태**(빈 좌석·사용 중·체크인 대기), 30초 자동 갱신 | D-42·52 |

설계서와 다르게 구현한 것: **없음** (설계서에 없는 부분을 더하거나 해석한 것은 decisions.md 5장에 기록).

**미완료 US**: 없음 — Backlog v1.2.0 Sprint 2의 11개 US(37 SP)를 모두 구현했습니다.
