# 사용자 시나리오 — {자격증 시험 일정 및 성적 관리 시스템}

| 항목 | 내용 |
|---|---|
| 팀명 | CertLog |
| 팀원 (이름/학번) | 최다솜/2024112173 |
| 제출일 | 2026.12.20 |
| 문서 버전 | v2 |

## 1. 프로젝트 개요

사용자가 준비하고 있는 자격증의 시험 일정, 응시 기록, 시험 성적을 체계적으로 관리할 수 있는 웹 기반 시스템(CertLog)입니다. 일반 사용자는 자격증별 시험 일정과 원서 접수 기간을 조회하여 응시 신청을 진행하고, 시험 응시 후에는 점수와 합격 여부를 기록하여 성적 변화 및 취득 현황을 한눈에 파악할 수 있습니다. 관리자는 자격증 정보, 시험 일정, 시험 장소, 접수 정원 및 신청 마감 상태를 관리합니다.

## 2. 사용자

| 사용자 | 설명 | 데이터 접근 범위 |
|---|---|---|
| 사용자 | 자격증 취득을 목표로 시험을 접수하고 성적을 관리하는 회원 | 본인 회원정보 수정, 시험 일정 및 자격증 정보 조회, 시험 접수/취소, 본인 응시 기록 및 성적 등록·수정·조회, 취득 현황 및 통계 그래프 조회 |
| 관리자 | 시스템 전반의 자격증, 시험 일정, 장소 및 접수 상태를 관리하는 계정 |자격증 정보 등록·수정·삭제, 시험 일정/접수기간/시험장소 등록·수정, 전체 접수 내역 조회, 접수 상태 변경 및 접수 마감 처리 |

### 2.1 유스케이스 다이어그램

```mermaid
flowchart LR
    User(["일반 사용자"])
    Admin(["관리자"])

    subgraph CertLog["CertLog 시스템"]
        UC1("자격증 및 시험 일정 조회")
        UC2("시험 접수 및 취소")
        UC3("응시 성적 등록 및 조회")
        UC4("취득 현황 및 통계 조회")
        UC5("자격증 정보 등록·수정·삭제")
        UC6("시험 일정·장소·정원 및 마감 관리")
        UC7("전체 접수 내역 조회")
    end

    User --> UC1
    User --> UC2
    User --> UC3
    User --> UC4

    Admin --> UC1
    Admin --> UC5
    Admin --> UC6
    Admin --> UC7
```

## 3. 시나리오

### SC-01. 자격증 검색, 선착순 시험 접수 및 합격 성적 등록

- **사용자**: 일반 사용자 (`user_id = 1`)
- **상황**: 자격증 시험 일정을 확인하고 원서 접수 기간 내 접수한 뒤, 시험 응시 후 합격 점수를 등록하고자 할 때
- **목표**: 원서 접수 성공 후 성적(85점)을 입력했을 때, 합격 판정(`PASS`)과 자격증 취득 현황이 한 트랜잭션 내에서 원자적(Atomic)으로 반영됨

**진행 흐름**

1. 사용자가 자격증을 검색하여 공개 시험 일정을 조회합니다(`exams`, `certifications` 조회). 사용자가 '접수 신청' 버튼을 클릭합니다.
2. 시스템은 접수 기간 및 잔여 정원을 검증한 후 `registrations` 테이블에 접수 행을 생성하고 `exams.current_seats`를 1 증가시킵니다.
3. 사용자가 시험 응시 후 성적 관리 메뉴에서 85점을 입력하고 저장합니다.
4. 시스템은 트랜잭션을 시작하여 `exam_results`에 85점과 `'PASS'`를 저장하고, `user_certifications`에 취득 정보를 자동 등록/갱신한 후 커밋합니다.

**실행 예시**

```bash
$ python app.py register-exam --user-id 1 --exam-id 102
[SUCCESS] 시험 접수가 완료되었습니다. (접수 번호: 102)

$ python app.py record-result --reg-id 103 --score 85
[SUCCESS] 성적 처리 완료: 85점 (합격)
```

**결과**: registrations 추가, exams.current_seats 1 증가, exam_results 합격 처리, user_certifications에 자격증 취득 기록이 생성됩니다.

### SC-02. 잔여 정원 1명 시 동시 접수 정원 초과 예외 (동시성 제어)

- **사용자**: 일반 사용자 A (user_id = 1), 일반 사용자 B (user_id = 2)
- **상황**: 잔여 정원 1명이 남은 시험에 두 사용자가 동시에 접수 버튼을 클릭하는 경우
- **기대 동작**: 비관적 행 잠금(SELECT ... FOR UPDATE)을 통해 먼저 요청한 1명만 접수되고, 나중 요청자는 "정원 초과" 오류와 함께 트랜잭션이 롤백되어 정원 초과 접수를 방지함

**진행 흐름**

1. 사용자 A와 B가 정원 1명 남은 시험(`exam_id = 205`)에 동시에 접수를 요청합니다.
2. DB 트랜잭션 내에서 `SELECT current_seats, max_capacity FROM exams WHERE exam_id = 205 FOR UPDATE;`를 실행합니다.
3. 사용자 A가 먼저 행 잠금을 획득하여 정원 확인 후 `current_seats`를 `100`으로 증가시키고 커밋합니다.
4. 사용자 B는 잠금 해제 후 `current_seats == max_capacity`를 확인하고 접수 불가 처리되어 롤백됩니다.

**실행 예시**

```bash
# 두 터미널(또는 백그라운드 병렬 프로세스)에서 동시 요청
$ python app.py register-exam --user-id 1 --exam-id 205 & python app.py register-exam --user-id 2 --exam-id 205 & wait
[SUCCESS] 시험 접수가 완료되었습니다. (접수 번호: REG-2026-0201)
[ERROR] Transaction Aborted: 선택하신 시험의 정원(100/100)이 모두 찼습니다.
```

**결과**: exams.current_seats는 정원 수치를 초과하지 않으며 사용자 A의 접수 내역만 저장됩니다.

### SC-03. 동일 날짜 및 시간대 중복 시험 접수 예외 (DB 범위 제약조건)

- **사용자**: 일반 사용자 
- **상황**: 이미 특정 일시(2026-11-28 10:00~12:00)에 시험을 접수한 사용자가, 시간대가 겹치는 다른 자격증 시험(2026-11-28 11:00~13:00)을 중복 접수하려는 경우
- **기대 동작**: PostgreSQL의 EXCLUDE USING gist 제약조건에 의해 DB 차원에서 시간대 중복 예외를 발생시키고 요청을 롤백함

**진행 흐름**

1. 사용자가 기존 시험 접수를 완료한 상태에서 시간이 겹치는 타 시험(`exam_id = 309`) 접수를 시도합니다.
2. DB가 `registrations` 테이블의 GiST 범위 중복 제약조건(`gist_registrations_schedule`)을 검증하고 `ExclusionViolation` 예외를 발생시킵니다.
3. 응용 프로그램이 예외를 감지하여 롤백하고 안내 메시지를 출력합니다.

**실행 예시**

```bash
$ python app.py register-exam --user-id 1 --exam-id 309
[ERROR] Constraint Violation: 해당 일시에 이미 접수된 다른 시험과 시간이 겹칩니다.
```

**결과**: 중복 접수 행이 생성되지 않으며 데이터 일관성이 유지됩니다.

### SC-04. 시험 접수 취소 및 잔여 정원 환원

- **사용자**: 일반 사용자 
- **상황**: 원서 접수 기간 내 접수한 시험을 취소하고자 할 때
- **기대 동작**: registrations.status를 'CANCELLED'로 변경하고, exams.current_seats를 1 감소시켜 다른 사용자가 추가 접수할 수 있도록 환원함

**진행 흐름**

1. 사용자가 본인의 접수 내역 목록에서 접수 취소 버튼을 누릅니다.
2. 트랜잭션 내에서 해당 접수 상태를 'CANCELLED'로 변경합니다.
3. 해당 exams 행에 잠금을 걸고 current_seats를 1 차감(current_seats - 1)한 뒤 커밋합니다.

**실행 예시**

```bash
$ python app.py cancel-registration --user-id 1 --reg-id 105
[SUCCESS] 시험 접수가 성공적으로 취소되었습니다. 잔여 정원이 1명 늘어났습니다.
```

**결과**: 접수 상태가 'CANCELLED'로 변경되고, 잔여 정원이 정확히 환원됩니다.

### SC-05. 불합격 성적 입력 및 재응시 이력 관리

- **사용자**: 일반 사용자 
- **상황**: 응시한 시험 성적이 55점으로 해당 자격증의 합격 기준(pass_score = 60점) 미만인 경우
- **기대 동작**: exam_results에는 성적(기준 미달), 'FAIL'로 기록되지만, user_certifications에는 취득 기록이 생성되지 않아야 함

**진행 흐름**

1. 사용자가 응시 결과 점수로 55점을 입력합니다.
2. 시스템은 해당 자격증의 pass_score를 조회하여 비교 후 exam_results에 score=55, pass_status='FAIL'로 저장합니다.
3. 합격 기준 미달이므로 user_certifications 테이블에 대한 추가/갱신 작업을 수행하지 않고 트랜잭션을 종료합니다.

**실행 예시**

```bash
$ python app.py record-result --reg-id 106 --score 55
[INFO] 성적 처리 완료: 55점 (불합격). 취득 자격증 목록에는 반영되지 않습니다.
```

**결과**: 응시 이력 및 점수는 불합격으로 정상 기록되나, 취득 자격증 목록에는 누락되어 데이터 무결성을 유지합니다.

### SC-06. 성적 처리 트랜잭션 중 시스템 오류 시 원자적 롤백

- **사용자**: 일반 사용자 
- **상황**: 성적 저장(exam_results) 후 취득 자격증 갱신(user_certifications) 도중 네트워크 단절이나 DB 오류가 발생하는 경우
- **기대 동작**: 두 작업이 단일 트랜잭션으로 묶여 있어, 후속 작업 실패 시 앞선 성적 저장 건도 함께 ROLLBACK 되어 "점수는 합격인데 취득 목록엔 누락"되는 불일치를 방지함

**진행 흐름**

1. 사용자가 90점(합격) 입력 요청을 보냅니다.
2. DB 트랜잭션 시작 후 exam_results에 성적이 저장됩니다.
3. user_certifications 저장 단계에서 강제 예외/연결 끊김이 발생합니다.
4. catch 블록에서 DB ROLLBACK 명령이 실행됩니다.

**실행 예시**

```bash
python app.py record-result-fault-inject --reg-id 104 --score 85
[CRITICAL] System Error: 자격증 취득 반영 중 오류 발생.
[ROLLBACK] 모든 작업이 취소되었습니다. 성적 저장 이전 상태로 복구됩니다.
```

**결과**: exam_results와 user_certifications 두 테이블 모두에 데이터가 남아있지 않고 완전 롤백됩니다.

### SC-07. 관리자의 신규 자격증/시험 일정 등록 및 정원 관리

- **사용자**: 관리자
- **상황**: 신규 자격증 종목과 해당 자격증의 회차별 시험 일정, 장소, 접수 정원을 등록할 때
- **기대 동작**: 자격증 코드가 중복되지 않으며, 시험 시작 시간이 종료 시간보다 빠른 제약조건(CHECK (start_time < end_time))을 만족할 때 정상 등록됨

**진행 흐름**

1. 관리자가 자격증 정보(코드: CERT-SQLP, 자격증명: SQL 전문가)를 등록합니다.
2. 해당 자격증의 시험 일정(시험일: 2026-12-10, 10:00~12:00, 정원: 50명)을 등록합니다.
3. DB 제약조건 검증 후 정상 저장됩니다.

**실행 예시**

```bash
$ python app.py add-certification --code CERT-SQLP --title "SQL 전문가"
[SUCCESS] 자격증이 신규 등록되었습니다. (Cert ID: 15)

$ python app.py add-exam --cert-id 15 --venue-id 1 --date 2026-12-10 --time 10:00-12:00 --max-capacity 50
[SUCCESS] 시험 일정이 성공적으로 등록되었습니다
```

**결과**: certifications 및 exams 테이블에 정상 데이터가 추가됩니다.

### SC-08. 이미 합격/취득한 자격증의 중복 취득 처리 방지

- **사용자**: 일반 사용자
- **상황**: 이미 취득 완료한 자격증 시험에 다시 응시하여 합격 점수를 기록하는 경우
- **기대 동작**: user_certifications의 UNIQUE(user_id, cert_id) 제약조건 또는 ON CONFLICT DO NOTHING 처리를 통해 중복 취득 데이터가 생성되지 않고 기존 최초 취득일이 유지됨

**진행 흐름**

1. 이미 정보처리기사를 취득한 사용자가 동일 자격증 시험의 성적(95점)을 재입력합니다.
2. exam_results에는 새로운 응시 성적이 추가됩니다.
3. user_certifications 갱신 시 ON CONFLICT (user_id, cert_id) DO NOTHING 쿼리가 수행되어 기존 취득 정보가 보존됩니다.

**실행 예시**

```bash
$ python app.py record-result --reg-id 201 --score 95
[INFO] 응시 성적(95점)이 추가되었습니다. 이미 취득한 자격증이므로 최초 취득일이 유지됩니다.
```

**결과**: exam_results에는 응시 이력이 늘어나지만, user_certifications에는 중복 레코드가 생기지 않습니다.

### SC-09. 자격증 취득 현황 및 성적 통계 그래프 데이터 집계

- **사용자**: 일반 사용자
- **상황**: 마이페이지에서 본인의 자격증 취득 현황, 총 응시 횟수, 합격률, 평균 점수 추이를 확인할 때
- **기대 동작**: 복합 인덱스(idx_registrations_user)를 활용하여 빠르게 응시 이력을 집계하고, 취득 자격증과 준비 중 자격증을 구분하여 통계 데이터를 제공함

**진행 흐름**

1. 사용자가 '마이페이지 - 성적 통계' 메뉴에 접속합니다.
2. 시스템이 registrations와 exam_results를 조인하여 총 응시 횟수, 합격 횟수, 합격률((pass_count/total)*100), 평균 점수를 계산합니다.
3. 응시 및 취득 통계 데이터를 프론트엔드/CLI 그래프 형태로 출력합니다.

**실행 예시**

```bash
$ python app.py get-stats --user-id 1
=== [user_id=1 자격증 성적 통계] ===
- 총 응시 횟수: 4회
- 취득 자격증: 2건
- 합격률: 50.0% / 평균 점수: 72.5점
- 준비 중인 자격증: 1건
```

**결과**: 인덱스 스캔을 활용한 고성능 통계 데이터 조회가 이루어집니다.

### SC-10. 접수 마감 시험에 대한 접수 시도 예외 처리

- **사용자**: 일반 사용자
- **상황**: 관리자가 접수 상태를 마감('CLOSED') 처리했거나, 원서 접수 기간(reg_end_date)이 지난 시험에 접수를 시도하는 경우
- **기대 동작**: 접수 가능 상태 검증 비즈니스 로직에 의해 신청이 차단되고 예외 메시지가 출력됨

**진행 흐름**

1. 사용자가 접수 마감된 시험(Exam ID: 401, status='CLOSED')에 접수 요청을 보냅니다.
2. 시스템이 exams의 status 및 접수 기간 조건을 확인합니다.
3. 접수 불가능 상태임을 확인하고 DB CUD 수행 없이 조기에 요청을 거부합니다.

**실행 예시**

```bash
$ python app.py register-exam --user-id 1 --exam-id 401
[ERROR] Access Denied: 해당 시험은 원서 접수가 마감되었거나 접수 기간이 아닙니다.
```

**결과**: DB 상태 변경 없이 정상적으로 접수 시도가 차단됩니다.


## 4. 시스템 구조

### 4.1 구성 요소

[사용자/관리자] ──명령 (Web UI / CLI)──▶ [응용 프로그램 (Python/Flask/psycopg)] ──SQL──▶ [PostgreSQL 16]
                                      │                                                                                             └─ DB: choidasom
                                      └── 예외/오류 발생 시 ROLLBACK, 사용자에게 메시지 출력

| 구성 요소 | 역할 | 사용 기술 |
|---|---|---|
| Python App | 비즈니스 로직 처리, 사용자 입출력, 트랜잭션 및 예외 처리 제어 | Python 3.11+, psycopg3 (PostgreSQL DB Driver) |
| PostgreSQL DB |3NF 데이터베이스 스키마 관리, 데이터 무결성 제약조건 적용, 동시성 제어 및 인덱싱|PostgreSQL 16|

### 4.2 테이블 구성

| 테이블 | 설명 | 기본키 | 외래키 | 주요 제약조건 (UNIQUE, CHECK, NOT NULL) |
|---|---|---|---|---|
| users | 회원 및 관리자 계정 정보 저장 | user_id |  | email UNIQUE, role CHECK (role IN ('USER', 'ADMIN')) |
| certifications | 자격증 종목 및 합격기준 점수 저장 | cert_id |  | code UNIQUE, title NOT NULL, pass_score CHECK (pass_score BETWEEN 0 AND 100) |
| exam_venues | 시험장 장소 및 수용 인원 정보 저장 | venue_id |  | name NOT NULL, capacity CHECK (capacity > 0) |
| exams | 시험 회차, 일시 및 접수 정원 관리 | exam_id | cert_id -> certifications, venue_id -> exam_venues | CHECK (start_time < end_time), CHECK (current_seats <= max_capacity)
| registrations | 사용자의 시험 접수 내역 관리 | reg_id | user_id -> users, exam_id -> exams | UNIQUE(user_id, exam_id), status CHECK (status IN ('REGISTERED', 'CANCELLED')), CHECK (start_time < end_time) |
| exam_results | 시험 응시 기록, 점수 및 합격 여부 | result_id | reg_id → registrations | reg_id UNIQUE, score CHECK (score BETWEEN 0 AND 100), pass_status CHECK (pass_status IN ('PASS', 'FAIL')) |
| user_certifications | 최종 자격증 취득 현황 | user_cert_id | user_id -> users, cert_id -> certifications, result_id -> exam_results | UNIQUE(user_id, cert_id) |

- 정규화 수준: 3NF (모든 테이블은 제3정규형을 충족하며 이행적 함수 종속성을 완전히 제거함)

### 4.3 트랜잭션·동시성 처리

| 작업 | 트랜잭션 범위 (포함되는 질의 ID) | 격리 수준 · 잠금 방식 | 사용 이유 |
|---|---|---|---|
| 선착순 시험 접수 처리 | QRY-05 ~ QRY-07 | READ COMMITTED + SELECT ... FOR UPDATE (행 잠금) | 잔여 정원 1명 시 동시 요청에 따른 정원 초과 접수(Over-booking) 현상을 방지하기 위해 해당 exams 행을 비관적 잠금으로 보호함 |
| 성적 입력 및 자격증 취득 등록 | QRY-10 ~ QRY-12 | READ COMMITTED + 단일 트랜잭션 (Explicit Transaction) | 점수가 자격증별 pass_score 이상일 때 성적 기록(exam_results)과 취득 현황(user_certifications) 갱신을 원자적(Atomic) 작업으로 묶어 데이터 불일치 방지 |
| 접수 취소 및 정원 환원 | QRY-08 ~ QRY-09 | READ COMMITTED + SELECT ... FOR UPDATE | 접수 상태 변경(CANCELLED)과 접수 인원 차감(current_seats - 1)이 원자적으로 수행되도록 보장 |

### 4.3.1 시퀀스 다이어그램 (합격 성적 입력 및 취득 반영 트랜잭션)

```mermaid
sequenceDiagram
    actor User as 일반 사용자
    participant App as Python App (Flask/CLI)
    participant DB as PostgreSQL (certlog_db)

    User->>App: 성적 등록 요청 (reg_id=103, score=85)
    App->>DB: BEGIN
    App->>DB: 합격 기준(pass_score) 조회
    DB-->>App: pass_score=60 (85 >= 60 -> PASS)
    App->>DB: INSERT INTO exam_results (score=85, pass_status='PASS')
    alt 취득 현황 갱신 성공
        App->>DB: INSERT INTO user_certifications ... ON CONFLICT DO NOTHING
        App->>DB: COMMIT
        App-->>User: [SUCCESS] 성적 처리 및 자격증 취득 반영 완료
    else 시스템/DB 오류 발생 (SC-06)
        App->>DB: ROLLBACK
        App-->>User: [CRITICAL] 오류 발생으로 전체 작업 롤백
    end
```

### 4.4 인덱스
| 인덱스 | 테이블(컬럼) | 사용하는 질의 ID | 이유 |
|---|---|---|---|
| `idx_exams_cert_date` | `exams(cert_id, exam_date, start_time) WHERE status = 'OPEN'` | QRY-04 | 공개 시험의 자격증별 일정 조회 및 날짜 범위 검색·정렬 성능 최적화 |
| `idx_registrations_user` | `registrations(user_id, status)` | QRY-08, QRY-13 | 사용자의 마이페이지 접수 내역 및 준비 중 종목·통계 집계 빠른 검색 |
| `idx_registrations_user_time` | `registrations(user_id, start_time, end_time)` | QRY-06, QRY-13 | 사용자의 접수 이력을 시험 시간순으로 조회하는 경로 최적화 |
| `uq_user_exam_active` | `registrations(user_id, exam_id) WHERE status = 'REGISTERED'` | QRY-06 | 취소 이력은 보존하면서 동일 시험에 대한 활성 중복 접수를 DB 차원에서 차단 |
| `gist_registrations_schedule` | `registrations(user_id, tsrange(start_time, end_time)) WHERE status = 'REGISTERED'` | QRY-06 | `btree_gist` 확장 기반 동일 사용자의 시간대 중복 시험 접수 차단 |

### 4.5 실행 환경과 초기화 절차

- **PostgreSQL 버전**: 16
- **스키마 생성**: `psql -h 127.0.0.1 -U postgres -d certlog_db -f sql/schema.sql`
- **초기 데이터 입력**: `psql -h 127.0.0.1 -U postgres -d certlog_db -f sql/seed.sql`
- **웹 서버 실행**: `python web.py` (기본 포트 `60888`)
- **CLI 실행**: `python app.py`


## 5. 역할 분담

| 팀원 | 담당 |
|---|---|
| 최다솜 | 데이터베이스 3NF 스키마 설계 (schema.sql), PostgreSQL 제약조건(EXCLUDE, CHECK) 및 인덱스 구성, Python DB 연동 및 동시성 제어(SELECT FOR UPDATE) 로직 구현, 명세서 작성 |


## 6. 기타 메모
시험 접수 시 일시 중복을 방지하기 위해 PostgreSQL의 btree_gist 확장 모듈을 활성화하여 EXCLUDE USING gist (user_id WITH =, tsrange(start_time, end_time) WITH &&) 제약조건을 적용합니다.

EXPLAIN ANALYZE를 활용하여 시험 일정 검색(idx_exams_cert_date) 및 마이페이지 접수 내역 조회 쿼리의 실행 계획을 분석하고 튜닝을 검증합니다.
