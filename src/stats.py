def get_user_statistics(conn, user_id: int) -> dict:
    """FUNC-08: 회원의 응시 횟수, 합격률, 평균 점수, 취득/준비 중 자격증 통계를 집계한다."""
    with conn.cursor() as cur:
        # QRY-13: 사용자별 성적 통계 집계 (idx_registrations_user 인덱스 활용)
        cur.execute(
            """
            SELECT COUNT(*) AS total_apps,
                   COALESCE(SUM(CASE WHEN er.pass_status = 'PASS' THEN 1 ELSE 0 END), 0) AS pass_count,
                   COALESCE(ROUND(AVG(er.score), 2), 0) AS avg_score
            FROM registrations r
            JOIN exam_results er ON r.reg_id = er.reg_id
            WHERE r.user_id = %s;
            """,
            (user_id,)
        )
        summary = cur.fetchone()

        total_apps = summary["total_apps"]
        pass_count = summary["pass_count"]
        pass_rate = round((pass_count / total_apps) * 100, 1) if total_apps > 0 else 0.0

        # QRY-14: 자격증 취득 현황 목록 조회
        cur.execute(
            """
            SELECT c.title, uc.acquired_date, er.score
            FROM user_certifications uc
            JOIN certifications c ON uc.cert_id = c.cert_id
            JOIN exam_results er ON uc.result_id = er.result_id
            WHERE uc.user_id = %s
            ORDER BY uc.acquired_date;
            """,
            (user_id,)
        )
        acquired_certs = cur.fetchall()

        cur.execute(
            """
            SELECT e.exam_date, er.graded_at, er.score, er.pass_status, c.title
            FROM registrations r
            JOIN exams e ON e.exam_id = r.exam_id
            JOIN certifications c ON c.cert_id = e.cert_id
            JOIN exam_results er ON er.reg_id = r.reg_id
            WHERE r.user_id = %s
            ORDER BY er.graded_at, er.result_id;
            """,
            (user_id,),
        )
        score_history = [
            {
                "exam_date": row["exam_date"].isoformat(),
                "graded_at": row["graded_at"].isoformat(),
                "score": row["score"],
                "pass_status": row["pass_status"],
                "title": row["title"],
            }
            for row in cur.fetchall()
        ]

        # 준비 중인 자격증 (접수는 했으나 아직 미취득한 자격증)
        cur.execute(
            """
            SELECT DISTINCT c.title
            FROM registrations r
            JOIN exams e ON r.exam_id = e.exam_id
            JOIN certifications c ON e.cert_id = c.cert_id
            WHERE r.user_id = %s
              AND r.status = 'REGISTERED'
              AND e.cert_id NOT IN (
                  SELECT cert_id FROM user_certifications WHERE user_id = %s
              );
            """,
            (user_id, user_id)
        )
        preparing_certs = [row["title"] for row in cur.fetchall()]

        return {
            "total_apps": total_apps,
            "pass_count": pass_count,
            "pass_rate": pass_rate,
            "avg_score": float(summary["avg_score"]),
            "acquired_certs": acquired_certs,
            "preparing_certs": preparing_certs,
            "score_history": score_history,
        }
