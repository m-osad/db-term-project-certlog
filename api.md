# CertLog 웹앱 경로 및 데이터베이스 문서

## 1. 문서 목적

CertLog는 자격증 시험 일정을 확인하고, 시험 접수와 취소, 성적 및 취득 자격증을 관리하는 Flask 웹앱입니다. 이 문서는 현재 구현된 웹 경로와 `sql/schema.sql`의 실제 테이블을 연결해 설명합니다.

> 현재 앱은 브라우저 폼과 Flask 세션으로 동작합니다. 별도의 JSON API는 구현되어 있지 않으므로, 이 문서에는 JSON 요청·응답 예시를 넣지 않았습니다. 브라우저가 폼을 제출하면 서버가 데이터베이스를 처리하고 보통 화면으로 이동(redirect)합니다.

## 2. 요청과 데이터 처리 흐름

```text
브라우저 → Flask 경로(폼/쿼리 값) → PostgreSQL
브라우저 ← HTML 화면 또는 redirect ← Flask
```

데이터베이스 비밀번호는 서버 환경변수 `DB_PASSWORD`로 설정하며 브라우저에 전달하지 않습니다.

## 3. 실제 데이터베이스 테이블

| 테이블 | 주요 컬럼 | 역할 |
|---|---|---|
| `users` | `user_id`, `email`, `password_hash`, `name`, `role`, `created_at` | 회원 및 권한. 비밀번호 원문 대신 해시 저장 |
| `certifications` | `cert_id`, `code`, `title`, `description`, `exam_guide`, `issuer`, `pass_score` | 자격증 종목과 합격 기준 |
| `exam_venues` | `venue_id`, `name`, `address`, `capacity` | 시험장 |
| `exams` | `exam_id`, `cert_id`, `venue_id`, `exam_date`, `start_time`, `end_time`, `reg_start_date`, `reg_end_date`, `result_announce_date`, `max_capacity`, `current_seats`, `status` | 시험 일정 및 좌석 현황 |
| `registrations` | `reg_id`, `user_id`, `exam_id`, `start_time`, `end_time`, `status`, `registered_at` | 시험 접수 이력 |
| `exam_results` | `result_id`, `reg_id`, `score`, `pass_status`, `graded_at` | 접수 건별 성적 |
| `user_certifications` | `user_cert_id`, `user_id`, `cert_id`, `result_id`, `acquired_date` | 합격으로 취득한 자격증 |

주요 관계는 다음과 같습니다.

- `exams.cert_id` → `certifications.cert_id`
- `exams.venue_id` → `exam_venues.venue_id`
- `registrations.user_id` → `users.user_id`
- `registrations.exam_id` → `exams.exam_id`
- `exam_results.reg_id` → `registrations.reg_id`
- `user_certifications`는 `users`, `certifications`, `exam_results`를 연결합니다.

## 4. 현재 구현된 경로

| 기능 | 메서드 | 경로 | 로그인/권한 | 데이터베이스 동작 |
|---|---|---|---|---|
| 첫 화면 및 월별 일정 | `GET` | `/` | 공개 | `certifications`, `exams` 조회 |
| 자격증 종목 목록 | `GET` | `/certifications` | 공개 | `certifications` 조회; `q` 검색어 선택 가능 |
| 자격증 상세·일정 | `GET` | `/certifications/<cert_id>` | 공개 | `certifications`, 해당 종목의 공개 `exams` 조회 |
| 시험 일정 검색 | `GET` | `/exams` | 공개 | `exams`, `certifications` 조회; `cert_id`, `start_date`, `sort`, `page` 검색 값 지원 |
| 회원가입 | `GET`, `POST` | `/register` | 공개 | `users`에 회원 추가 |
| 로그인 | `GET`, `POST` | `/login` | 공개 | `users` 인증 후 Flask 세션 설정 |
| 로그아웃 | `POST` | `/logout` | 로그인 필요 | 세션 삭제 |
| 시험 접수 | `POST` | `/exams/<exam_id>/register` | 로그인 필요 | `registrations` 추가, `exams.current_seats` 갱신 |
| 마이페이지·접수/성적 확인 | `GET` | `/my` | 로그인 필요 | 본인 `registrations`, `exam_results` 및 통계 조회 |
| 접수 취소 | `POST` | `/registrations/<reg_id>/cancel` | 본인 로그인 필요 | 접수 상태를 `CANCELLED`로 변경하고 좌석 갱신 |
| 성적 입력 | `POST` | `/registrations/<reg_id>/result` | 본인 로그인 필요 | `exam_results` 저장; 합격 시 `user_certifications` 갱신 |
| 내 프로필 보기/수정 | `GET`, `POST` | `/profile` | 로그인 필요 | `users` 정보 수정 |
| 관리자 화면 | `GET` | `/admin` | 관리자 | 종목, 시험장, 시험, 접수 내역 조회 |
| 관리자 종목 추가/수정/삭제 | `POST` | `/admin/certifications` | 관리자 | `certifications` INSERT/UPDATE/DELETE |
| 관리자 시험장 추가/수정/삭제 | `POST` | `/admin/venues` | 관리자 | `exam_venues` INSERT/UPDATE/DELETE |
| 관리자 일정 추가/수정/삭제 | `POST` | `/admin/exams` | 관리자 | `exams` INSERT/UPDATE/DELETE 또는 상태 변경 |
| 관리자 접수 상태 변경 | `POST` | `/admin/registrations/<reg_id>/status` | 관리자 | 접수 상태 변경 |

`<cert_id>`, `<exam_id>`, `<reg_id>`는 해당 레코드의 정수 ID입니다. 예를 들어 `/exams/308/register`는 `exam_id`가 308인 시험에 접수하는 경로입니다.

## 5. GET, POST, DELETE의 사용

- `GET`은 페이지나 데이터를 조회할 때 사용합니다. 예: `GET /exams`.
- `POST`는 폼 내용을 서버에 보내 회원가입, 접수, 수정 등 작업을 요청할 때 사용합니다. 현재 앱의 관리자 삭제 기능도 HTML 폼에서 `POST`로 요청하고 `action=delete` 값으로 삭제 작업을 구분합니다.
- 현재 구현에는 `DELETE` 메서드 경로가 없습니다. 삭제 버튼은 `POST` 폼으로 처리됩니다. `DELETE`는 REST API에서 자원을 직접 삭제하도록 설계할 때 쓰지만, 이 앱은 현재 그런 방식으로 구현되어 있지 않습니다.
- 시험 접수 취소는 삭제가 아니라 `registrations.status`를 `CANCELLED`로 바꿉니다. 취소 이력을 남기기 때문입니다.

## 6. 주요 데이터 규칙

- `users.role`은 `USER` 또는 `ADMIN`입니다.
- `exams.status`는 `OPEN` 또는 `CLOSED`입니다.
- `registrations.status`는 `REGISTERED` 또는 `CANCELLED`입니다.
- `exam_results.score`는 0~100 정수이며 `pass_status`는 `PASS` 또는 `FAIL`입니다.
- 합격 여부는 해당 종목의 `certifications.pass_score` 기준으로 결정됩니다.
- 같은 사용자는 같은 시험에 활성 접수를 중복 등록할 수 없습니다.
- 좌석 수 초과 및 동일 사용자의 시험 시간 중복은 데이터베이스 제약과 서버 로직으로 막습니다.
- 본인 접수 내역만 취소하거나 성적을 입력할 수 있고, 관리자 경로는 `ADMIN` 권한을 확인합니다.

## 7. 응답 방식

폼 제출이 성공하거나 실패하면 Flask가 알림 메시지를 세션에 담고 관련 HTML 페이지로 이동시킵니다. 따라서 현재 앱의 응답은 API용 JSON이 아니라 HTML 페이지 또는 redirect입니다. 오류도 현재는 웹 화면의 메시지로 표시합니다.

## 8. 보안 및 DB 연결

- DB 접속 비밀번호는 환경변수로 관리하고 GitHub에 올리지 않습니다.
- 비밀번호 원문은 저장하지 않고 `password_hash`에 해시를 저장합니다.
- 클라이언트는 DB에 직접 접속하지 않고 Flask 서버를 통해서만 데이터를 처리합니다.
- 실제 개인정보 대신 과제용 가상 데이터를 사용합니다.

## 9. 테이블별 함수 종속

함수 종속 `X → Y`는 같은 `X` 값을 가진 행들이 항상 같은 `Y` 값을 가진다는 뜻입니다. 아래는 `sql/schema.sql`의 기본키와 고유 제약을 기준으로 한 분석입니다.

| 테이블 | 함수 종속 | 근거 |
|---|---|---|
| `users` | `user_id → email, password_hash, name, role, created_at` | 기본키 |
| `users` | `email → user_id, password_hash, name, role, created_at` | `email UNIQUE NOT NULL` |
| `certifications` | `cert_id → code, title, description, exam_guide, issuer, pass_score` | 기본키 |
| `certifications` | `code → cert_id, title, description, exam_guide, issuer, pass_score` | `code UNIQUE NOT NULL` |
| `exam_venues` | `venue_id → name, address, capacity` | 기본키 |
| `exams` | `exam_id → cert_id, venue_id, exam_date, start_time, end_time, reg_start_date, reg_end_date, result_announce_date, max_capacity, current_seats, status` | 기본키 |
| `registrations` | `reg_id → user_id, exam_id, start_time, end_time, status, registered_at` | 기본키 |
| `registrations` | `(user_id, exam_id) → reg_id, start_time, end_time, status, registered_at` | `status = 'REGISTERED'`인 행에만 성립. 부분 고유 인덱스 `uq_user_exam_active` 때문 |
| `exam_results` | `result_id → reg_id, score, pass_status, graded_at` | 기본키 |
| `exam_results` | `reg_id → result_id, score, pass_status, graded_at` | `reg_id UNIQUE NOT NULL` |
| `user_certifications` | `user_cert_id → user_id, cert_id, result_id, acquired_date` | 기본키 |
| `user_certifications` | `(user_id, cert_id) → user_cert_id, result_id, acquired_date` | `(user_id, cert_id) UNIQUE` |

### 주의할 점

- 접수 테이블은 취소 이력을 남기므로 `(user_id, exam_id)`는 모든 행에서 함수 종속이 아닙니다. 활성 접수(`REGISTERED`)만 대상으로 할 때만 고유합니다.
- 시험 시간 중복 방지 제약은 겹치는 시간 접수를 막지만 함수 종속을 만들지는 않습니다.
- `pass_status`는 앱에서 점수와 자격증별 합격 기준으로 계산합니다. 스키마에 그 계산을 강제하는 제약은 없으므로 DB 제약만으로 `score → pass_status`라고 할 수 없습니다.
- `exams`는 `exam_id`가 기본키입니다. 종목, 날짜, 시간 조합을 고유하게 만드는 제약은 없습니다.
