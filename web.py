import calendar
import os
import secrets
from datetime import date, timedelta
from functools import wraps

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from psycopg import IntegrityError

from src.auth import authenticate_user, hash_password, register_user, update_user_profile
from src.cert import list_certifications
from src.db import get_connection
from src.exam import count_exams, create_exam, search_exams, update_exam_status
from src.exceptions import (
    AccessDeniedError,
    AuthError,
    OutOfCapacity,
    RegistrationError,
    TimeExclusionError,
)
from src.registration import cancel_registration, register_exam, set_registration_status
from src.grade import record_exam_result
from src.stats import get_user_statistics
from src.holidays import get_korean_public_holidays


app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.secret_key = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)


def db_connection():
    return get_connection(prompt_password=False)


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = session.get("user")
        if not user:
            flash("관리자 로그인이 필요합니다.", "error")
            return redirect(url_for("login"))
        if user.get("role") != "ADMIN":
            flash("관리자만 이용할 수 있습니다.", "error")
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapped


@app.get("/")
def index():
    today = date.today()
    year = request.args.get("year", today.year, type=int)
    month = request.args.get("month", today.month, type=int)
    try:
        month_start = date(year, month, 1)
    except ValueError:
        month_start = date(today.year, today.month, 1)
        year, month = month_start.year, month_start.month
    month_end = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    previous_month = month_start - timedelta(days=1)
    next_month = month_end
    with db_connection() as conn:
        certifications = list_certifications(conn)
        exams = search_exams(conn)
        with conn.cursor() as cur:
            cur.execute(
                """SELECT e.exam_id, e.cert_id, e.exam_date, e.result_announce_date,
                          e.start_time, e.status, c.title
                   FROM exams e JOIN certifications c ON c.cert_id = e.cert_id
                   WHERE (e.exam_date >= %s AND e.exam_date < %s)
                      OR (e.result_announce_date >= %s AND e.result_announce_date < %s)
                   ORDER BY e.exam_date, e.start_time;""",
                (month_start, month_end, month_start, month_end),
            )
            month_events = cur.fetchall()
    events_by_day = {}
    public_holidays = get_korean_public_holidays(year)
    for exam in month_events:
        exam_day = exam["exam_date"].isoformat()
        events_by_day.setdefault(exam_day, []).append({
            "kind": "시험", "title": exam["title"], "exam_id": exam["exam_id"], "cert_id": exam["cert_id"],
            "status": exam["status"],
        })
        if exam["result_announce_date"]:
            result_day = exam["result_announce_date"].isoformat()
            if month_start <= exam["result_announce_date"] < month_end:
                events_by_day.setdefault(result_day, []).append({
                    "kind": "결과 발표", "title": exam["title"], "exam_id": exam["exam_id"], "cert_id": exam["cert_id"],
                    "status": exam["status"],
                })
    month_calendar = []
    for week in calendar.Calendar(firstweekday=6).monthdatescalendar(year, month):
        month_calendar.append([
            {"date": day, "in_month": day.month == month,
             "events": events_by_day.get(day.isoformat(), []),
             "holiday": public_holidays.get(day),
             "is_sunday": day.weekday() == 6,
             "is_saturday": day.weekday() == 5}
            for day in week
        ])
    return render_template(
        "index.html", certifications=certifications, exams=exams,
        month_calendar=month_calendar, calendar_year=year, calendar_month=month,
        previous_year=previous_month.year, previous_month=previous_month.month,
        next_year=next_month.year, next_month=next_month.month,
    )


@app.get("/certifications/<int:cert_id>")
def certification_detail(cert_id):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM certifications WHERE cert_id = %s", (cert_id,))
            certification = cur.fetchone()
            if not certification:
                abort(404)
            cur.execute(
                """SELECT exam_id, exam_date, start_time, reg_start_date, reg_end_date,
                          result_announce_date, current_seats, max_capacity
                   FROM exams WHERE cert_id = %s AND status = 'OPEN'
                   ORDER BY exam_date, start_time;""",
                (cert_id,),
            )
            schedules = cur.fetchall()
    return render_template("certification.html", cert=certification, schedules=schedules)


@app.get("/certifications")
def certifications_page():
    query = request.args.get("q", "").strip()
    with db_connection() as conn:
        certifications = list_certifications(conn)
    if query:
        certifications = [c for c in certifications if query.lower() in (c["title"] + " " + c["code"] + " " + (c["description"] or "")).lower()]
    return render_template("certifications.html", certifications=certifications, query=query)


@app.get("/support")
def support_page():
    return render_template("support.html")


@app.get("/certifications/<int:cert_id>/past-questions")
def past_questions(cert_id):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT cert_id, title, code FROM certifications WHERE cert_id=%s", (cert_id,))
            cert = cur.fetchone()
    if not cert:
        abort(404)
    return render_template("past_questions.html", cert=cert)


@app.get("/certificates")
def certificates_page():
    user = session.get("user")
    if not user:
        flash("수료증을 보려면 로그인해 주세요.", "error")
        return redirect(url_for("login"))
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT c.title, uc.acquired_date, er.score, c.issuer
                FROM user_certifications uc JOIN certifications c ON c.cert_id=uc.cert_id
                JOIN exam_results er ON er.result_id=uc.result_id
                WHERE uc.user_id=%s ORDER BY uc.acquired_date DESC""", (user["user_id"],))
            certificates = cur.fetchall()
    return render_template("certificates.html", certificates=certificates)


@app.route("/register", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 8:
            flash("이름과 이메일을 입력하고 비밀번호는 8자 이상으로 설정해 주세요.", "error")
            return render_template("signup.html")
        try:
            with db_connection() as conn:
                role = "ADMIN" if email == os.getenv("ADMIN_EMAIL", "").strip().lower() else "USER"
                user_id = register_user(conn, email, hash_password(password), name, role)
            session["user"] = {"user_id": user_id, "name": name, "email": email, "role": role}
            flash("회원가입이 완료됐어요.", "success")
            return redirect(url_for("index"))
        except ValueError as exc:
            flash(str(exc), "error")
    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        try:
            with db_connection() as conn:
                user = authenticate_user(conn, email, password)
            session.clear()
            session["user"] = {
                "user_id": user["user_id"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"],
            }
            return redirect(url_for("index"))
        except AuthError as exc:
            flash(str(exc), "error")
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.get("/exams")
def exams_page():
    cert_id = request.args.get("cert_id", type=int)
    start_date = request.args.get("start_date") or None
    sort = request.args.get("sort", "date_asc")
    page = max(1, request.args.get("page", 1, type=int))
    with db_connection() as conn:
        certifications = list_certifications(conn)
        total = count_exams(conn, cert_id, start_date)
        exams = search_exams(conn, cert_id, start_date, sort=sort, page=page)
    return render_template(
        "exams.html",
        certifications=certifications,
        exams=exams,
        selected_cert_id=cert_id,
        start_date=start_date or "",
        sort=sort,
        page=page,
        pages=max(1, (total + 9) // 10),
        total=total,
    )


@app.post("/exams/<int:exam_id>/register")
def exam_signup(exam_id):
    user = session.get("user")
    if not user:
        flash("시험 접수 전에 로그인해 주세요.", "error")
        return redirect(url_for("login"))
    try:
        with db_connection() as conn:
            reg_id = register_exam(conn, user["user_id"], exam_id)
        flash(f"접수가 완료됐어요. 접수 번호: REG-2026-{reg_id:04d}", "success")
    except (OutOfCapacity, TimeExclusionError, AccessDeniedError, RegistrationError, ValueError) as exc:
        flash(str(exc), "error")
    return redirect(url_for("exams_page"))


@app.get("/my")
def my_page():
    user = session.get("user")
    if not user:
        flash("내 정보를 보려면 로그인해 주세요.", "error")
        return redirect(url_for("login"))
    with db_connection() as conn:
        stats = get_user_statistics(conn, user["user_id"])
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.reg_id, r.status, r.start_time::date AS exam_date, r.start_time, r.end_time,
                       c.title, v.name AS venue_name, er.score, er.pass_status
                FROM registrations r
                JOIN exams e ON e.exam_id = r.exam_id
                JOIN certifications c ON c.cert_id = e.cert_id
                JOIN exam_venues v ON v.venue_id = e.venue_id
                LEFT JOIN exam_results er ON er.reg_id = r.reg_id
                WHERE r.user_id = %s
                ORDER BY r.start_time DESC;
                """,
                (user["user_id"],),
            )
            registrations = cur.fetchall()
    return render_template("my.html", stats=stats, registrations=registrations)


@app.post("/registrations/<int:reg_id>/cancel")
def cancel_exam(reg_id):
    user = session.get("user")
    if not user:
        flash("접수를 취소하려면 로그인해 주세요.", "error")
        return redirect(url_for("login"))
    try:
        with db_connection() as conn:
            cancel_registration(conn, user["user_id"], reg_id)
        flash("시험 접수를 취소했어요.", "success")
    except RegistrationError as exc:
        flash(str(exc), "error")
    return redirect(url_for("my_page"))


@app.post("/registrations/<int:reg_id>/result")
def save_result(reg_id):
    user = session.get("user")
    if not user:
        flash("성적을 입력하려면 로그인해 주세요.", "error")
        return redirect(url_for("login"))
    try:
        score = int(request.form.get("score", ""))
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM registrations WHERE reg_id = %s AND user_id = %s;",
                    (reg_id, user["user_id"]),
                )
                if cur.fetchone() is None:
                    raise ValueError("본인의 접수 내역만 성적을 입력할 수 있습니다.")
            result = record_exam_result(conn, reg_id, score)
        if result["pass_status"] == "PASS":
            flash("합격 성적을 저장했고 취득 현황을 갱신했습니다.", "success")
        else:
            flash("불합격 성적을 저장했습니다.", "success")
    except (ValueError, RegistrationError) as exc:
        flash(str(exc), "error")
    return redirect(url_for("my_page"))


@app.route("/profile", methods=["GET", "POST"])
def profile():
    user = session.get("user")
    if not user:
        return redirect(url_for("login"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or (password and len(password) < 8):
            flash("이름과 이메일을 입력하고 새 비밀번호는 8자 이상으로 설정해 주세요.", "error")
            return render_template("profile.html", user=user)
        try:
            with db_connection() as conn:
                updated = update_user_profile(
                    conn, user["user_id"], email, name,
                    hash_password(password) if password else None,
                )
            session["user"].update(dict(updated))
            flash("회원 정보가 변경됐습니다.", "success")
            return redirect(url_for("profile"))
        except ValueError as exc:
            flash(str(exc), "error")
    return render_template("profile.html", user=user)


@app.get("/admin")
@admin_required
def admin_page():
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM certifications ORDER BY cert_id;")
            certifications = cur.fetchall()
            cur.execute("SELECT * FROM exam_venues ORDER BY venue_id;")
            venues = cur.fetchall()
            cur.execute("""SELECT v.venue_id, v.name, v.address, v.capacity,
                       COALESCE(SUM(e.current_seats), 0) AS applicants,
                       COUNT(e.exam_id) AS scheduled_exams
                       FROM exam_venues v LEFT JOIN exams e ON e.venue_id=v.venue_id
                       GROUP BY v.venue_id ORDER BY v.name""")
            venue_stats = cur.fetchall()
            cur.execute(
                """SELECT e.*, c.title, v.name AS venue_name
                   FROM exams e JOIN certifications c ON c.cert_id = e.cert_id
                   JOIN exam_venues v ON v.venue_id = e.venue_id
                   ORDER BY e.exam_date DESC, e.start_time DESC;"""
            )
            exams = cur.fetchall()
            cur.execute(
                """SELECT r.reg_id, r.status, r.registered_at, u.email, u.name,
                          c.title, e.exam_date, r.start_time, r.end_time
                   FROM registrations r JOIN users u ON u.user_id = r.user_id
                   JOIN exams e ON e.exam_id = r.exam_id
                   JOIN certifications c ON c.cert_id = e.cert_id
                   ORDER BY r.registered_at DESC;"""
            )
            registrations = cur.fetchall()
    return render_template(
        "admin.html", certifications=certifications, venues=venues, venue_stats=venue_stats,
        exams=exams, registrations=registrations,
    )


@app.post("/admin/certifications")
@admin_required
def admin_certifications():
    action = request.form.get("action")
    try:
        with db_connection() as conn:
            with conn.cursor() as cur:
                if action == "delete":
                    cur.execute("DELETE FROM certifications WHERE cert_id = %s;", (int(request.form["cert_id"]),))
                elif action == "update":
                    cur.execute(
                        """UPDATE certifications SET code=%s, title=%s, description=%s, exam_guide=%s,
                           issuer=%s, pass_score=%s WHERE cert_id=%s;""",
                        (request.form["code"].strip(), request.form["title"].strip(),
                         request.form.get("description", "").strip(), request.form.get("exam_guide", "").strip(),
                         request.form.get("issuer", "").strip(),
                         int(request.form["pass_score"]), int(request.form["cert_id"])),
                    )
                else:
                    cur.execute(
                        """INSERT INTO certifications(code,title,description,exam_guide,issuer,pass_score)
                           VALUES (%s,%s,%s,%s,%s,%s);""",
                        (request.form["code"].strip(), request.form["title"].strip(),
                         request.form.get("description", "").strip(), request.form.get("exam_guide", "").strip(),
                         request.form.get("issuer", "").strip(),
                         int(request.form.get("pass_score", 60))),
                    )
        flash("자격증 정보를 처리했습니다.", "success")
    except (ValueError, IntegrityError) as exc:
        flash(f"자격증 변경 실패: {exc}", "error")
    return redirect(url_for("admin_page"))


@app.post("/admin/venues")
@admin_required
def admin_venues():
    action = request.form.get("action")
    try:
        with db_connection() as conn:
            with conn.cursor() as cur:
                if action == "delete":
                    cur.execute("DELETE FROM exam_venues WHERE venue_id=%s;", (int(request.form["venue_id"]),))
                elif action == "update":
                    cur.execute(
                        """UPDATE exam_venues SET name=%s,address=%s,capacity=%s
                           WHERE venue_id=%s;""",
                        (request.form["name"].strip(), request.form["address"].strip(),
                         int(request.form["capacity"]), int(request.form["venue_id"])),
                    )
                else:
                    cur.execute(
                        "INSERT INTO exam_venues(name,address,capacity) VALUES (%s,%s,%s);",
                        (request.form["name"].strip(), request.form["address"].strip(),
                         int(request.form["capacity"])),
                    )
        flash("시험장 정보를 처리했습니다.", "success")
    except (ValueError, IntegrityError) as exc:
        flash(f"시험장 변경 실패: {exc}", "error")
    return redirect(url_for("admin_page"))


@app.post("/admin/exams")
@admin_required
def admin_exams():
    action = request.form.get("action")
    try:
        with db_connection() as conn:
            if action == "status":
                if not update_exam_status(conn, int(request.form["exam_id"]), request.form["status"]):
                    raise ValueError("시험 일정을 찾을 수 없습니다.")
            elif action == "delete":
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM exams WHERE exam_id=%s;", (int(request.form["exam_id"]),))
            elif action == "update":
                with conn.cursor() as cur:
                    cur.execute(
                        """UPDATE exams SET cert_id=%s, venue_id=%s, exam_date=%s,
                           start_time=%s, end_time=%s, reg_start_date=%s, reg_end_date=%s,
                           result_announce_date=%s, max_capacity=%s, status=%s WHERE exam_id=%s;""",
                        (int(request.form["cert_id"]), int(request.form["venue_id"]),
                         request.form["exam_date"], request.form["start_time"].replace("T", " "),
                         request.form["end_time"].replace("T", " "),
                         request.form["reg_start_date"].replace("T", " "),
                         request.form["reg_end_date"].replace("T", " "),
                         request.form.get("result_announce_date") or None,
                         int(request.form["max_capacity"]), request.form["status"],
                         int(request.form["exam_id"])),
                    )
            else:
                start_time = request.form["start_time"].replace("T", " ")
                end_time = request.form["end_time"].replace("T", " ")
                create_exam(
                    conn, int(request.form["cert_id"]), int(request.form["venue_id"]),
                    request.form["exam_date"], start_time, end_time,
                    request.form["reg_start_date"].replace("T", " "),
                    request.form["reg_end_date"].replace("T", " "),
                    int(request.form["max_capacity"]),
                    request.form.get("result_announce_date") or None,
                )
        flash("시험 일정을 처리했습니다.", "success")
    except (ValueError, IntegrityError) as exc:
        flash(f"시험 일정 변경 실패: {exc}", "error")
    return redirect(url_for("admin_page"))


@app.post("/admin/registrations/<int:reg_id>/status")
@admin_required
def admin_registration_status(reg_id):
    try:
        with db_connection() as conn:
            set_registration_status(conn, reg_id, request.form.get("status", ""))
        flash("접수 상태를 변경했습니다.", "success")
    except (ValueError, IntegrityError, AccessDeniedError, OutOfCapacity,
            RegistrationError, TimeExclusionError) as exc:
        flash(f"접수 상태 변경 실패: {exc}", "error")
    return redirect(url_for("admin_page"))


if __name__ == "__main__":
    port = int(os.getenv("WEB_PORT", "60888"))
    app.run(host="127.0.0.1", port=port, debug=False)
