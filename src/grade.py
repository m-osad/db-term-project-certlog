from src.db import retry_transaction_conflicts


@retry_transaction_conflicts()
def record_exam_result(conn, reg_id: int, score: int, fault_inject: bool = False) -> dict:
    """
    FUNC-07: 시험 성적을 입력하고 합격 기준(pass_score) 이상이면
    user_certifications 취득 현황을 단일 트랜잭션 내에서 원자적으로 등록한다.
    - fault_inject=True 시 중간 강제 예외를 발생시켜 전체 ROLLBACK을 검증한다 (SC-06).
    """
    if not (0 <= score <= 100):
        raise ValueError("점수는 0점에서 100점 사이여야 합니다.")

    with conn.transaction():
        with conn.cursor() as cur:
            # QRY-11 (확장): 접수 정보와 자격증의 pass_score 조회
            cur.execute(
                """
                SELECT r.user_id, r.status, e.cert_id, c.title, c.pass_score
                FROM registrations r
                JOIN exams e ON r.exam_id = e.exam_id
                JOIN certifications c ON e.cert_id = c.cert_id
                WHERE r.reg_id = %s;
                """,
                (reg_id,)
            )
            info = cur.fetchone()
            if not info:
                raise ValueError(f"존재하지 않는 접수 번호입니다: {reg_id}")
            if info["status"] != "REGISTERED":
                raise ValueError("취소된 시험 접수 건에는 성적을 등록할 수 없습니다.")

            # QRY-10: 자격증별 pass_score와 동적 비교하여 성적 저장
            cur.execute(
                """
                INSERT INTO exam_results (reg_id, score, pass_status)
                VALUES (%s, %s, CASE WHEN %s >= %s THEN 'PASS' ELSE 'FAIL' END)
                ON CONFLICT (reg_id) DO UPDATE
                    SET score = EXCLUDED.score,
                        pass_status = EXCLUDED.pass_status,
                        graded_at = CURRENT_TIMESTAMP
                RETURNING result_id, pass_status;
                """,
                (reg_id, score, score, info["pass_score"])
            )
            res = cur.fetchone()
            result_id = res["result_id"]
            pass_status = res["pass_status"]

            # SC-06 / TEST-04: 성적 저장 직후 장애 주입 시 앞선 INSERT까지 원자적 ROLLBACK
            if fault_inject:
                raise RuntimeError("System Error: 자격증 취득 반영 중 DB 연결 끊김 발생.")

            newly_acquired = False
            # QRY-12: 합격(PASS) 시 취득 자격증 자동 등록 (중복 취득 시 기존 최초 취득일 유지 - SC-08)
            if pass_status == "PASS":
                cur.execute(
                    """
                    INSERT INTO user_certifications (user_id, cert_id, result_id, acquired_date)
                    VALUES (%s, %s, %s, CURRENT_DATE)
                    ON CONFLICT (user_id, cert_id) DO NOTHING
                    RETURNING user_cert_id;
                    """,
                    (info["user_id"], info["cert_id"], result_id)
                )
                newly_acquired = cur.fetchone() is not None
            else:
                # A corrected result can remove only the acquisition supported by
                # this result; an earlier passing result for the same cert remains.
                cur.execute(
                    "DELETE FROM user_certifications WHERE result_id = %s RETURNING user_id, cert_id;",
                    (result_id,),
                )
                acquisition = cur.fetchone()
                if acquisition:
                    cur.execute(
                        """SELECT er.result_id, er.graded_at::date AS acquired_date
                           FROM exam_results er
                           JOIN registrations r ON r.reg_id = er.reg_id
                           JOIN exams e ON e.exam_id = r.exam_id
                           WHERE r.user_id = %s AND e.cert_id = %s
                             AND er.pass_status = 'PASS'
                           ORDER BY er.graded_at, er.result_id
                           LIMIT 1;""",
                        (acquisition["user_id"], acquisition["cert_id"]),
                    )
                    other_pass = cur.fetchone()
                    if other_pass:
                        cur.execute(
                            """INSERT INTO user_certifications
                               (user_id, cert_id, result_id, acquired_date)
                               VALUES (%s, %s, %s, %s);""",
                            (acquisition["user_id"], acquisition["cert_id"],
                             other_pass["result_id"], other_pass["acquired_date"]),
                        )

            return {
                "result_id": result_id,
                "score": score,
                "pass_status": pass_status,
                "cert_title": info["title"],
                "newly_acquired": newly_acquired
            }
