from datetime import datetime
from psycopg.errors import ExclusionViolation, UniqueViolation
from src.exceptions import OutOfCapacity, TimeExclusionError, AccessDeniedError, RegistrationError
from src.db import retry_transaction_conflicts

@retry_transaction_conflicts()
def register_exam(conn, user_id: int, exam_id: int) -> int:
    """
    FUNC-05: 시험 선착순 접수.
    - SELECT ... FOR UPDATE 로 행 잠금하여 동시 요청 시 정원 초과 방지 (SC-02)
    - EXCLUDE USING gist 제약조건 위반 시 TimeExclusionError 발생 후 롤백 (SC-03)
    """
    try:
        with conn.transaction():
            with conn.cursor() as cur:
                # QRY-05: 시험 정원 비관적 행 잠금 조회
                cur.execute(
                    """
                    SELECT start_time, end_time, reg_start_date, reg_end_date,
                           current_seats, max_capacity, status
                    FROM exams
                    WHERE exam_id = %s
                    FOR UPDATE;
                    """,
                    (exam_id,)
                )
                exam = cur.fetchone()
                if not exam:
                    raise RegistrationError(f"존재하지 않는 시험 ID입니다: {exam_id}")

                # SC-10: 접수 마감 상태 및 접수 기간 검증
                now = datetime.now()
                if exam["status"] != "OPEN" or not (exam["reg_start_date"] <= now <= exam["reg_end_date"]):
                    raise AccessDeniedError("해당 시험은 원서 접수가 마감되었거나 접수 기간이 아닙니다.")

                # SC-02: 잔여 정원 검증
                if exam["current_seats"] >= exam["max_capacity"]:
                    raise OutOfCapacity(
                        f"선택하신 시험의 정원({exam['current_seats']}/{exam['max_capacity']})이 모두 찼습니다."
                    )

                # QRY-06: 시험 접수 내역 추가 (GiST 제약조건이 시간대 중복을 DB 차원에서 자동 검증)
                cur.execute(
                    """
                    INSERT INTO registrations (user_id, exam_id, start_time, end_time, status)
                    VALUES (%s, %s, %s, %s, 'REGISTERED')
                    RETURNING reg_id;
                    """,
                    (user_id, exam_id, exam["start_time"], exam["end_time"])
                )
                reg_id = cur.fetchone()["reg_id"]

                # QRY-07: 시험 현재 접수 인원 1 증가
                cur.execute(
                    "UPDATE exams SET current_seats = current_seats + 1 WHERE exam_id = %s;",
                    (exam_id,)
                )
                return reg_id

    except ExclusionViolation as e:
        raise TimeExclusionError(
            f"해당 일시({exam['start_time']}~{exam['end_time']})에 이미 접수된 다른 시험이 존재합니다."
        ) from e
    except UniqueViolation as e:
        raise RegistrationError("이미 해당 시험에 접수되어 있습니다.") from e


@retry_transaction_conflicts()
def cancel_registration(conn, user_id: int, reg_id: int) -> bool:
    """
    FUNC-06: 접수된 시험을 취소(CANCELLED)하고 시험 정원을 1 환원한다. (SC-04)
    """
    with conn.transaction():
        with conn.cursor() as cur:
            # QRY-08: 접수 상태 변경
            cur.execute(
                """
                UPDATE registrations
                SET status = 'CANCELLED'
                WHERE reg_id = %s AND user_id = %s AND status = 'REGISTERED'
                RETURNING exam_id;
                """,
                (reg_id, user_id)
            )
            row = cur.fetchone()
            if not row:
                raise RegistrationError("취소할 수 있는 유효한 접수 내역을 찾을 수 없습니다.")

            exam_id = row["exam_id"]

            # QRY-09: exams 행 잠금 후 정원 1 환원
            cur.execute("SELECT exam_id FROM exams WHERE exam_id = %s FOR UPDATE;", (exam_id,))
            cur.execute(
                """
                UPDATE exams
                SET current_seats = current_seats - 1
                WHERE exam_id = %s AND current_seats > 0;
                """,
                (exam_id,)
            )
            return True


@retry_transaction_conflicts()
def set_registration_status(conn, reg_id: int, status: str) -> bool:
    """Admin-only status change, keeping the exam's seat count consistent."""
    if status not in ("REGISTERED", "CANCELLED"):
        raise ValueError("접수 상태는 REGISTERED 또는 CANCELLED만 가능합니다.")
    try:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT r.user_id, r.status, e.exam_id, e.exam_date, e.start_time,
                              e.end_time, e.reg_start_date, e.reg_end_date, e.status AS exam_status,
                              e.current_seats, e.max_capacity
                       FROM registrations r JOIN exams e ON e.exam_id = r.exam_id
                       WHERE r.reg_id = %s
                       FOR UPDATE OF r, e;""",
                    (reg_id,),
                )
                item = cur.fetchone()
                if not item:
                    raise RegistrationError("접수 내역을 찾을 수 없습니다.")
                if item["status"] == status:
                    return True

                if status == "CANCELLED":
                    cur.execute(
                        "UPDATE registrations SET status='CANCELLED' WHERE reg_id=%s;",
                        (reg_id,),
                    )
                    cur.execute(
                        "UPDATE exams SET current_seats=current_seats-1 WHERE exam_id=%s AND current_seats>0;",
                        (item["exam_id"],),
                    )
                    if cur.rowcount != 1:
                        raise RegistrationError("시험 잔여 좌석 수를 맞출 수 없어 변경을 취소했습니다.")
                    return True

                now = datetime.now()
                if item["exam_status"] != "OPEN" or not (item["reg_start_date"] <= now <= item["reg_end_date"]):
                    raise AccessDeniedError("시험이 마감됐거나 접수 기간이 아닙니다.")
                if item["current_seats"] >= item["max_capacity"]:
                    raise OutOfCapacity(
                        f"선택하신 시험의 정원({item['current_seats']}/{item['max_capacity']})이 모두 찼습니다."
                    )
                cur.execute(
                    """UPDATE registrations SET status='REGISTERED', start_time=%s, end_time=%s
                       WHERE reg_id=%s;""",
                    (item["start_time"], item["end_time"], reg_id),
                )
                cur.execute(
                    "UPDATE exams SET current_seats=current_seats+1 WHERE exam_id=%s;",
                    (item["exam_id"],),
                )
                return True
    except ExclusionViolation as exc:
        raise TimeExclusionError("해당 사용자는 같은 시간대의 다른 시험에 이미 접수되어 있습니다.") from exc
