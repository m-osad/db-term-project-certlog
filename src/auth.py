import hashlib
import hmac
import secrets
from psycopg.errors import UniqueViolation
from src.exceptions import AuthError

def hash_password(raw_password: str) -> str:
    """Store a salted, deliberately slow PBKDF2 hash."""
    iterations = 600_000
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", raw_password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def _verify_password(raw_password: str, stored: str) -> tuple[bool, bool]:
    """Return (matches, needs_rehash); accept legacy SHA-256 seed hashes once."""
    if stored.startswith("pbkdf2_sha256$"):
        try:
            _, rounds, salt_hex, digest_hex = stored.split("$", 3)
            digest = hashlib.pbkdf2_hmac("sha256", raw_password.encode("utf-8"),
                                         bytes.fromhex(salt_hex), int(rounds))
            return hmac.compare_digest(digest.hex(), digest_hex), False
        except (ValueError, TypeError):
            return False, False
    legacy = hashlib.sha256(raw_password.encode("utf-8")).hexdigest()
    return hmac.compare_digest(legacy, stored), True

def register_user(conn, email: str, password_hash: str, name: str, role: str = 'USER') -> int:
    """FUNC-01: 신규 회원을 등록하고 생성된 user_id를 반환한다."""
    try:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (email, password_hash, name, role)
                    VALUES (%s, %s, %s, %s)
                    RETURNING user_id;
                    """,
                    (email, password_hash, name, role)
                )
                row = cur.fetchone()
                return row["user_id"]
    except UniqueViolation as e:
        raise ValueError(f"이미 등록된 이메일입니다: {email}") from e

def authenticate_user(conn, email: str, raw_password: str) -> dict:
    """FUNC-02: 이메일과 비밀번호를 검증하여 사용자 정보를 반환한다."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT user_id, email, password_hash, name, role
            FROM users
            WHERE email = %s;
            """,
            (email,)
        )
        user = cur.fetchone()
        if not user:
            raise AuthError("이메일 또는 비밀번호가 올바르지 않습니다.")
        valid, needs_rehash = _verify_password(raw_password, user["password_hash"])
        if not valid:
            raise AuthError("이메일 또는 비밀번호가 올바르지 않습니다.")
        if needs_rehash:
            cur.execute("UPDATE users SET password_hash = %s WHERE user_id = %s",
                        (hash_password(raw_password), user["user_id"]))
        return user


def update_user_profile(conn, user_id: int, email: str, name: str, password_hash: str = None) -> dict:
    """Update the signed-in user's profile, optionally replacing the password."""
    try:
        with conn.transaction():
            with conn.cursor() as cur:
                if password_hash:
                    cur.execute(
                        """UPDATE users SET email = %s, name = %s, password_hash = %s
                           WHERE user_id = %s RETURNING user_id, email, name, role;""",
                        (email, name, password_hash, user_id),
                    )
                else:
                    cur.execute(
                        """UPDATE users SET email = %s, name = %s
                           WHERE user_id = %s RETURNING user_id, email, name, role;""",
                        (email, name, user_id),
                    )
                row = cur.fetchone()
                if row is None:
                    raise AuthError("회원 정보를 찾을 수 없습니다.")
                return row
    except UniqueViolation as exc:
        raise ValueError(f"이미 등록된 이메일입니다: {email}") from exc
