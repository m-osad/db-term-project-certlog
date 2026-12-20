# CertLog

CertLog는 자격증 종목과 시험 일정을 조회하고, 회원별 시험 접수·응시 성적·자격증 취득 내역을 통합 관리하는 Flask 기반 웹 애플리케이션입니다.
일반 회원은 시험 일정 검색, 접수·취소, 성적 및 취득 통계를 확인할 수 있으며, 관리자는 자격증 종목·시험장·시험 일정과 접수 상태를 관리합니다.
PostgreSQL의 행 잠금(`FOR UPDATE`), `EXCLUDE`/`CHECK`/`UNIQUE` 제약조건, 원자적 트랜잭션을 통해 좌석 초과와 시간 중복 접수를 방지합니다.

## 실행 환경

- **데이터베이스**: PostgreSQL 16
- **언어 및 버전**: Python 3.12 이상 (기준 환경: Python 3.12.3)
- **웹 프레임워크 및 드라이버**: Flask 3.x (`>=3.1,<4`), psycopg 3.3 (`psycopg-binary` 포함)
- **실행 셸**: Bash 기준

## 실행 절차

기본 DB 접속 정보는 `DB_HOST=127.0.0.1`, `DB_PORT=5433` 기준이며, `<DB_USER>`와 `<DB_NAME>`은 할당받은 PostgreSQL 계정 및 데이터베이스명으로 입력합니다. (`schema.sql` 실행 시 기존 테이블과 데이터가 초기화됩니다.)

### 1. 스키마 생성

```bash
psql -h 127.0.0.1 -p 5433 -U <DB_USER> -d <DB_NAME> -W -v ON_ERROR_STOP=1 -f sql/schema.sql
```

### 2. 초기 데이터 입력

```bash
psql -h 127.0.0.1 -p 5433 -U <DB_USER> -d <DB_NAME> -W -v ON_ERROR_STOP=1 -f sql/seed.sql
```

### 3. 접속 정보 설정

`.env.example`을 복사해 `.env` 파일을 만들고 `DB_PASSWORD` 등 실제 DB 접속 정보를 입력한 뒤, 가상환경 및 패키지를 설치합니다. (`.env`는 `.gitignore`에 포함되어 저장소에 커밋되지 않습니다.)

```bash
cp .env.example .env
# .env 파일을 열어 DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD 값을 환경에 맞게 수정합니다.

python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

set -a
source .env
set +a
```

### 4. 프로그램 실행

```bash
python web.py
```

실행 후 브라우저에서 `http://127.0.0.1:60888`로 접속합니다. (포트는 `.env`의 `WEB_PORT`로 변경할 수 있습니다.)

### 데모 계정

| 구분 | 이메일 | 비밀번호 |
|---|---|---|
| 일반 회원 | `user01@certlog.kr` | `user01pass` |
| 성적 기록 회원 | `user02@certlog.kr` | `user02pass` |
| 관리자 | `admin@certlog.kr` | `admin1234` |

## 시연 절차

아래 명령은 프로젝트 루트에서 `.venv` 활성화 및 `source .env` 적용 후 실행하는 기준입니다. 시연 후 초기 상태로 되돌리려면 1~2단계(`schema.sql`, `seed.sql`)를 다시 실행하세요.

### 1. 정상 실행과 결과 검증

웹 브라우저에서 `user01@certlog.kr`로 로그인해 시험 일정을 검색·접수하고 마이페이지에서 내역을 확인합니다. CLI에서는 예시 접수(`reg_id=103`)에 합격 점수를 등록하고 DB 반영 결과를 검증합니다.

```bash
python app.py record-result --reg-id 103 --score 85

psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -c \
  "SELECT r.reg_id, er.score, er.pass_status FROM registrations r JOIN exam_results er USING (reg_id) WHERE r.reg_id = 103;"
```

### 2. 동시 트랜잭션

잔여 정원이 1석(99/100) 남은 시험 `205`에 두 회원의 접수 명령을 백그라운드(`&`)로 동시 실행하고 `wait`로 완료를 대기합니다. `SELECT ... FOR UPDATE` 행 잠금에 의해 먼저 잠금을 획득한 1건만 `[SUCCESS] 시험 접수가 완료되었습니다. (접수 번호: REG-2026-0201)`로 성공하고, 나머지 1건은 `[ERROR] Transaction Aborted: 선택하신 시험의 정원(100/100)이 모두 찼습니다.`와 함께 롤백·거부되며 최종 `current_seats`는 `100 / 100`으로 유지됩니다. *(시드 데이터의 접수 마감일이 지난 경우 `exams.reg_end_date`를 현재 시각 이후로 조정한 뒤 실행합니다.)*

```bash
python app.py register-exam --user-id 1 --exam-id 205 & python app.py register-exam --user-id 2 --exam-id 205 & wait

psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -c \
  "SELECT exam_id, current_seats, max_capacity FROM exams WHERE exam_id = 205;"
```

### 3. 잘못된 입력

성적 입력 허용 범위(0~100점)를 벗어난 `101`점을 입력해 애플리케이션 검증 및 DB `CHECK` 제약조건에 의해 오류 종료되고 저장되지 않는지 확인합니다.

```bash
python app.py record-result --reg-id 104 --score 101
```

### 4. 실행 중 중단과 롤백

성적 `INSERT` 직후 강제 예외를 발생시키는 장애 주입 옵션(`record-result-fault-inject`)을 실행해 트랜잭션 전체가 `ROLLBACK`되고 `exam_results`에 데이터가 남지 않는지(`result_count = 0`) 확인합니다.

```bash
python app.py record-result-fault-inject --reg-id 104 --score 85

psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -c \
  "SELECT COUNT(*) AS result_count FROM exam_results WHERE reg_id = 104;"
```

## 시연 동영상

- **기본 동작 시연**: https://youtu.be/D_8-SY70v6s
- **핵심 트랜잭션 및 무결성 시나리오 시연**: https://youtu.be/65IGM6TQRU0

## 저장소 구성

```text
.
├── README.md
├── api.md
├── app.py                   # CLI 및 장애 주입 시연 명령
├── web.py                   # Flask 웹 애플리케이션
├── requirements.txt
├── .env.example
├── .gitignore
├── docs/                    # 명세서, 사용자 시나리오, ERD, 최종 보고서(.tex/.pdf)
├── slides/                  # 발표 자료
├── sql/
│   ├── schema.sql           # 테이블, 제약조건, 인덱스 생성
│   ├── seed.sql             # 시연용 초기 데이터
│   └── analyze_queries.sql  # EXPLAIN (ANALYZE, BUFFERS) 실행 계획 확인
├── src/                     # DB 연결, 인증, 접수, 성적, 통계 모듈
├── templates/               # Jinja2 HTML 템플릿
└── static/                  # CSS 정적 파일
```
