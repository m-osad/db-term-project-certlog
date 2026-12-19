DROP TABLE IF EXISTS user_certifications CASCADE;
DROP TABLE IF EXISTS exam_results CASCADE;
DROP TABLE IF EXISTS registrations CASCADE;
DROP TABLE IF EXISTS exams CASCADE;
DROP TABLE IF EXISTS exam_venues CASCADE;
DROP TABLE IF EXISTS certifications CASCADE;
DROP TABLE IF EXISTS users CASCADE;

CREATE EXTENSION IF NOT EXISTS btree_gist;

-- 1. 회원 및 관리자 테이블
CREATE TABLE users (
    user_id SERIAL PRIMARY KEY,
    email VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    name VARCHAR(50) NOT NULL,
    role VARCHAR(10) NOT NULL DEFAULT 'USER' CHECK (role IN ('USER', 'ADMIN')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. 자격증 종목 테이블
CREATE TABLE certifications (
    cert_id SERIAL PRIMARY KEY,
    code VARCHAR(30) UNIQUE NOT NULL,
    title VARCHAR(100) NOT NULL,
    description TEXT,
    exam_guide TEXT,
    issuer VARCHAR(100),
    pass_score INT NOT NULL DEFAULT 60 CHECK (pass_score BETWEEN 0 AND 100)
);

-- 3. 시험장 장소 테이블
CREATE TABLE exam_venues (
    venue_id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    address VARCHAR(255) NOT NULL,
    capacity INT NOT NULL CHECK (capacity > 0)
);

-- 4. 시험 회차 및 일정 테이블
CREATE TABLE exams (
    exam_id SERIAL PRIMARY KEY,
    cert_id INT NOT NULL REFERENCES certifications(cert_id) ON DELETE CASCADE,
    venue_id INT NOT NULL REFERENCES exam_venues(venue_id) ON DELETE RESTRICT,
    exam_date DATE NOT NULL,
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL,
    reg_start_date TIMESTAMP NOT NULL,
    reg_end_date TIMESTAMP NOT NULL,
    result_announce_date DATE,
    max_capacity INT NOT NULL CHECK (max_capacity > 0),
    current_seats INT NOT NULL DEFAULT 0 CHECK (current_seats >= 0),
    status VARCHAR(15) NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED')),
    CONSTRAINT chk_exam_time CHECK (start_time < end_time),
    CONSTRAINT chk_reg_period CHECK (reg_start_date < reg_end_date),
    CONSTRAINT chk_exam_capacity CHECK (current_seats <= max_capacity)
);

-- 5. 시험 접수 내역 테이블 (동일 일시 중복 접수 DB 차원 차단)
-- start_time/end_time are the immutable booked-slot snapshot used by the GiST rule.
-- exam_date is derivable from start_time and is intentionally not duplicated here.
CREATE TABLE registrations (
    reg_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    exam_id INT NOT NULL REFERENCES exams(exam_id) ON DELETE RESTRICT,
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP NOT NULL,
    status VARCHAR(15) NOT NULL DEFAULT 'REGISTERED' CHECK (status IN ('REGISTERED', 'CANCELLED')),
    registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_reg_time CHECK (start_time < end_time),
    -- 동일 사용자가 'REGISTERED' 상태에서 시간이 겹치는 시험에 이중 접수하는 것을 DB 차원에서 원천 차단
    CONSTRAINT gist_registrations_schedule EXCLUDE USING gist (
        user_id WITH =,
        tsrange(start_time, end_time) WITH &&
    ) WHERE (status = 'REGISTERED')
);

-- 6. 시험 응시 기록 및 성적 테이블
CREATE TABLE exam_results (
    result_id SERIAL PRIMARY KEY,
    reg_id INT UNIQUE NOT NULL REFERENCES registrations(reg_id) ON DELETE CASCADE,
    score INT NOT NULL CHECK (score BETWEEN 0 AND 100),
    pass_status VARCHAR(10) NOT NULL CHECK (pass_status IN ('PASS', 'FAIL')),
    graded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 7. 최종 자격증 취득 현황 테이블 (중복 취득 방지)
CREATE TABLE user_certifications (
    user_cert_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    cert_id INT NOT NULL REFERENCES certifications(cert_id) ON DELETE CASCADE,
    result_id INT NOT NULL REFERENCES exam_results(result_id) ON DELETE RESTRICT,
    acquired_date DATE NOT NULL DEFAULT CURRENT_DATE,
    CONSTRAINT uq_user_cert UNIQUE (user_id, cert_id)
);

-- ==========================================
-- 인덱스 구성
-- ==========================================
CREATE INDEX idx_exams_cert_date ON exams(cert_id, exam_date, start_time)
    WHERE status = 'OPEN';
CREATE INDEX idx_registrations_user ON registrations(user_id, status);
CREATE INDEX idx_registrations_user_time ON registrations(user_id, start_time, end_time);
-- 취소된 신청 이력은 남기되 같은 시험의 활성 신청만 중복 방지
CREATE UNIQUE INDEX uq_user_exam_active ON registrations(user_id, exam_id)
    WHERE status = 'REGISTERED';
