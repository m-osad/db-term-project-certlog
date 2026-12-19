# CertLog 사용자 시나리오

> 제출 전에 `팀명`을 실제 팀명으로 바꾸고, 실제 화면 캡처가 준비되면 저장소 파일을 함께 추가합니다.

## 시나리오 1: 시험 일정 확인, 접수, 마이페이지 검증

- **사용자:** 로그인한 일반 회원
- **목표:** 접수 가능한 자격증 시험에 신청하고 내 접수 내역을 확인한다.
- **사전 조건:** PostgreSQL에 `schema.sql`과 `seed.sql`을 적용했고, 시험의 접수 기간이 열려 있으며 잔여 좌석이 있다.
- **기본 흐름:**
  1. 사용자는 `/exams`에서 종목과 날짜로 시험 일정을 검색한다.
  2. 앱은 공개된 시험의 일정, 시험장, 정원 현황을 보여 준다.
  3. 사용자가 로그인하고 시험 접수 버튼을 누른다.
  4. 서버는 시험 행을 잠근 뒤 접수 기간과 잔여 정원을 확인한다.
  5. 서버는 접수 내역을 만들고 좌석 수를 1 증가시킨다. 두 변경은 하나의 트랜잭션으로 처리된다.
  6. 사용자는 `/my`에서 접수 내역과 상태를 확인한다.
- **사후 조건:** 접수는 `REGISTERED`이고 시험의 `current_seats`가 1 증가한다.

## 시나리오 2: 동시 접수에서 마지막 좌석 보호 (예외 상황)

- **사용자:** 서로 다른 두 일반 회원
- **목표:** 마지막 좌석에 동시에 요청해도 정원을 초과하지 않는다.
- **사전 조건:** 시험 `205`의 `current_seats=99`, `max_capacity=100`이고 접수 기간이 열려 있다.
- **흐름:**
  1. 두 사용자가 거의 동시에 시험 `205`에 접수한다.
  2. 각 트랜잭션은 `SELECT ... FOR UPDATE`로 같은 시험 행의 잠금을 요청한다.
  3. 먼저 잠금을 얻은 트랜잭션이 좌석을 확인하고 접수를 만든 뒤 좌석 수를 100으로 갱신한다.
  4. 다음 트랜잭션은 잠금 해제 뒤 최신 좌석 수를 읽고 정원 초과 오류로 종료한다.
  5. 결과적으로 한 요청만 성공하고 `current_seats`는 100을 넘지 않는다.
- **검증 방법:** `python tests/run_current_test.py --exam-id 205 --users 1,2`를 실행한 다음 `SELECT current_seats, max_capacity FROM exams WHERE exam_id=205;`로 확인한다.

## 시나리오 3: 성적 저장 중 오류와 전체 롤백 (예외 상황)

- **사용자:** 성적 입력을 처리하는 앱 운영자
- **목표:** 성적 저장 이후 취득 자격증 반영 단계에서 실패하면 일부 데이터만 남지 않게 한다.
- **사전 조건:** 초기 시드 데이터의 접수 `reg_id=104`에 성적이 없다.
- **흐름:**
  1. 성적 입력 트랜잭션이 접수와 합격 기준을 조회하고 성적 행을 저장한다.
  2. 장애 주입 옵션이 의도적인 예외를 발생시킨다.
  3. 트랜잭션 컨텍스트가 전체 변경을 롤백한다.
  4. 오류 및 롤백 메시지를 출력하고, `exam_results`에는 `reg_id=104` 결과가 남지 않는다.
- **검증 명령:**

  ```bash
  python app.py record-result-fault-inject --reg-id 104 --score 85
  psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" \
    -c "SELECT COUNT(*) FROM exam_results WHERE reg_id=104;"
  ```

## 유스케이스 다이어그램

```mermaid
flowchart LR
    Guest[비회원] --> Search[자격증·시험 일정 조회]
    Guest --> Signup[회원가입·로그인]
    Member[일반 회원] --> Search
    Member --> Register[시험 접수]
    Member --> Cancel[접수 취소]
    Member --> Result[성적·취득 현황 조회]
    Admin[관리자] --> Manage[종목·시험장·일정 관리]
    Admin --> Search
```

## 시퀀스 다이어그램: 마지막 좌석 동시 접수

```mermaid
sequenceDiagram
    participant U1 as 사용자 1
    participant U2 as 사용자 2
    participant App as Flask 앱
    participant DB as PostgreSQL
    par 동시 요청
        U1->>App: 시험 205 접수 요청
        U2->>App: 시험 205 접수 요청
    end
    App->>DB: BEGIN / SELECT 시험 FOR UPDATE
    DB-->>App: 좌석 99/100, 행 잠금 획득
    App->>DB: INSERT registration; 좌석 +1; COMMIT
    DB-->>App: 접수 성공
    App->>DB: 두 번째 요청이 잠금 후 최신 좌석 조회
    DB-->>App: 좌석 100/100
    App-->>U2: 정원 초과 오류
```
