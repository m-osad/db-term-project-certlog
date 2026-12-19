from psycopg.errors import UniqueViolation

def create_certification(conn, code: str, title: str, description: str = "", issuer: str = "", pass_score: int = 60) -> int:
    """FUNC-03: 새로운 자격증 정보를 DB에 등록한다."""
    try:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO certifications (code, title, description, issuer, pass_score)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING cert_id;
                    """,
                    (code, title, description, issuer, pass_score)
                )
                return cur.fetchone()["cert_id"]
    except UniqueViolation as e:
        raise ValueError(f"이미 존재하는 자격증 코드입니다: {code}") from e

def list_certifications(conn, keyword: str = None) -> list[dict]:
    """자격증 목록 및 키워드 검색"""
    with conn.cursor() as cur:
        if keyword:
            cur.execute(
                "SELECT * FROM certifications WHERE title ILIKE %s OR code ILIKE %s ORDER BY cert_id;",
                (f"%{keyword}%", f"%{keyword}%")
            )
        else:
            cur.execute("SELECT * FROM certifications ORDER BY cert_id;")
        return cur.fetchall()