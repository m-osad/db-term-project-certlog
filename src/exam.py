from datetime import datetime

def search_exams(conn, cert_id: int = None, start_date: str = None, *,
                 sort: str = "date_asc", page: int = 1, page_size: int = 10) -> list[dict]:
    """FUNC-04: 자격증 ID 및 일자에 따른 시험 일정 및 잔여 정원 목록을 조회한다."""
    # 조건이 없는 경우까지 OR로 묶으면 선택도 추정과 인덱스 탐색이 불리해질 수
    # 있으므로, 전달된 필터만 WHERE 절에 추가한다.
    filters = ["e.status = 'OPEN'"]
    params = []
    if cert_id is not None:
        filters.append("e.cert_id = %s")
        params.append(cert_id)
    if start_date:
        filters.append("e.exam_date >= %s::date")
        params.append(start_date)

    order_by = {
        "date_asc": "e.exam_date ASC, e.start_time ASC, e.exam_id ASC",
        "date_desc": "e.exam_date DESC, e.start_time DESC, e.exam_id DESC",
        "title": "c.title ASC, e.exam_date ASC, e.exam_id ASC",
        "seats": "(e.max_capacity - e.current_seats) DESC, e.exam_date ASC, e.exam_id ASC",
    }.get(sort, "e.exam_date ASC, e.start_time ASC, e.exam_id ASC")
    page = max(1, int(page))
    page_size = min(50, max(1, int(page_size)))
    params.extend([page_size, (page - 1) * page_size])
    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT e.exam_id, c.title, e.exam_date, e.start_time, e.end_time,
                   e.reg_start_date, e.reg_end_date, e.result_announce_date,
                   e.current_seats, e.max_capacity, e.status, v.name AS venue_name,
                   v.address AS venue_address, v.capacity AS venue_capacity
            FROM exams e
            JOIN certifications c ON e.cert_id = c.cert_id
            JOIN exam_venues v ON e.venue_id = v.venue_id
            WHERE {' AND '.join(filters)}
            ORDER BY {order_by}
            LIMIT %s OFFSET %s;
            """,
            params,
        )
        return cur.fetchall()


def count_exams(conn, cert_id: int = None, start_date: str = None) -> int:
    filters = ["e.status = 'OPEN'"]
    params = []
    if cert_id is not None:
        filters.append("e.cert_id = %s")
        params.append(cert_id)
    if start_date:
        filters.append("e.exam_date >= %s::date")
        params.append(start_date)
    with conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS total FROM exams e WHERE {' AND '.join(filters)}", params)
        return cur.fetchone()["total"]

def create_exam(conn, cert_id: int, venue_id: int, exam_date: str, start_time: str, end_time: str,
                reg_start_date: str, reg_end_date: str, max_capacity: int,
                result_announce_date: str = None) -> int:
    """SC-07: 관리자의 신규 시험 일정 등록"""
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO exams (cert_id, venue_id, exam_date, start_time, end_time,
                                   reg_start_date, reg_end_date, result_announce_date, max_capacity, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'OPEN')
                RETURNING exam_id;
                """,
                (cert_id, venue_id, exam_date, start_time, end_time,
                 reg_start_date, reg_end_date, result_announce_date, max_capacity)
            )
            return cur.fetchone()["exam_id"]

def update_exam_status(conn, exam_id: int, status: str) -> bool:
    """FEAT-09 / SC-10: 관리자가 시험 접수 상태를 OPEN/CLOSED로 변경"""
    if status not in ("OPEN", "CLOSED"):
        raise ValueError("상태는 'OPEN' 또는 'CLOSED'만 가능합니다.")
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE exams SET status = %s WHERE exam_id = %s RETURNING exam_id;",
                (status, exam_id)
            )
            return cur.fetchone() is not None
