import argparse
import sys
from datetime import datetime, timedelta
from src.db import get_connection
from src.exceptions import OutOfCapacity, TimeExclusionError, AccessDeniedError, RegistrationError
from src.cert import create_certification, list_certifications
from src.exam import search_exams, create_exam, update_exam_status
from src.registration import register_exam, cancel_registration
from src.grade import record_exam_result
from src.stats import get_user_statistics

def parse_user_id(val: str) -> int:
    """'1' 또는 'user01' 형태 입력을 정수형 user_id로 변환"""
    if val.isdigit():
        return int(val)
    if val.startswith("user") and val[4:].isdigit():
        return int(val[4:])
    raise ValueError(f"유효하지 않은 사용자 ID 형식입니다: {val}")

def parse_reg_id(val: str) -> int:
    """'102' 또는 'REG-2026-0102' 형태 입력을 정수형 reg_id로 변환"""
    if val.isdigit():
        return int(val)
    if "-" in val:
        last_part = val.split("-")[-1]
        if last_part.isdigit():
            return int(last_part)
    raise ValueError(f"유효하지 않은 접수 번호 형식입니다: {val}")

def main():
    parser = argparse.ArgumentParser(description="CertLog - 자격증 시험 일정 및 성적 관리 시스템")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. 시험 검색 (search-exams)
    p_search = subparsers.add_parser("search-exams")
    p_search.add_argument("--cert-id", type=int, default=None)
    p_search.add_argument("--start-date", type=str, default=None)

    # 1-1. 자격증 검색 (search-certifications)
    p_certs = subparsers.add_parser("search-certifications")
    p_certs.add_argument("--keyword", type=str, default=None)

    # 2. 시험 접수 (register-exam)
    p_reg = subparsers.add_parser("register-exam")
    p_reg.add_argument("--user-id", required=True)
    p_reg.add_argument("--exam-id", type=int, required=True)

    # 3. 접수 취소 (cancel-exam)
    p_cancel = subparsers.add_parser("cancel-exam")
    p_cancel.add_argument("--user-id", required=True)
    p_cancel.add_argument("--reg-id", required=True)

    # 4. 성적 입력 (record-result)
    p_grade = subparsers.add_parser("record-result")
    p_grade.add_argument("--reg-id", required=True)
    p_grade.add_argument("--score", type=int, required=True)

    # 5. 성적 입력 장애 롤백 테스트 (record-result-fault-inject)
    p_fault = subparsers.add_parser("record-result-fault-inject")
    p_fault.add_argument("--reg-id", required=True)
    p_fault.add_argument("--score", type=int, required=True)

    # 6. 관리자: 자격증 등록 (add-certification)
    p_add_cert = subparsers.add_parser("add-certification")
    p_add_cert.add_argument("--code", required=True)
    p_add_cert.add_argument("--title", required=True)
    p_add_cert.add_argument("--issuer", default="한국산업인력공단")
    p_add_cert.add_argument("--pass-score", type=int, default=60)

    # 7. 관리자: 시험 일정 등록 (add-exam)
    p_add_exam = subparsers.add_parser("add-exam")
    p_add_exam.add_argument("--cert-id", type=int, required=True)
    p_add_exam.add_argument("--venue-id", type=int, default=1)
    p_add_exam.add_argument("--date", required=True, help="YYYY-MM-DD")
    p_add_exam.add_argument("--time", required=True, help="HH:MM-HH:MM")
    p_add_exam.add_argument("--reg-start", help="원서 접수 시작 일시 (생략하면 시험 30일 전)")
    p_add_exam.add_argument("--reg-end", help="원서 접수 종료 일시 (생략하면 시험 시작 시각)")
    p_add_exam.add_argument("--max-capacity", type=int, required=True)

    p_status = subparsers.add_parser("set-exam-status")
    p_status.add_argument("--exam-id", type=int, required=True)
    p_status.add_argument("--status", choices=("OPEN", "CLOSED"), required=True)

    # 8. 성적 통계 조회 (get-stats)
    p_stats = subparsers.add_parser("get-stats")
    p_stats.add_argument("--user-id", required=True)

    args = parser.parse_args()

    try:
        with get_connection() as conn:
            if args.command == "search-exams":
                exams = search_exams(conn, args.cert_id, args.start_date)
                for e in exams:
                    print(f"[Exam ID: {e['exam_id']}] {e['title']} | 일시: {e['start_time']}~{e['end_time']} | 정원: {e['current_seats']}/{e['max_capacity']}")

            elif args.command == "search-certifications":
                certifications = list_certifications(conn, args.keyword)
                for cert in certifications:
                    print(f"[Cert ID: {cert['cert_id']}] {cert['title']} ({cert['code']}) | 합격 기준: {cert['pass_score']}점 | 발급기관: {cert['issuer'] or '미등록'}")

            elif args.command == "register-exam":
                uid = parse_user_id(args.user_id)
                reg_id = register_exam(conn, uid, args.exam_id)
                print(f"[SUCCESS] 시험 접수가 완료되었습니다. (접수 번호: REG-2026-{reg_id:04d})")

            elif args.command == "cancel-exam":
                uid = parse_user_id(args.user_id)
                rid = parse_reg_id(args.reg_id)
                cancel_registration(conn, uid, rid)
                print("[SUCCESS] 시험 접수가 성공적으로 취소되었습니다. 잔여 정원이 1명 늘어났습니다.")

            elif args.command == "record-result":
                rid = parse_reg_id(args.reg_id)
                res = record_exam_result(conn, rid, args.score, fault_inject=False)
                if res["pass_status"] == "PASS":
                    if res["newly_acquired"]:
                        print(f"[SUCCESS] 성적 처리 완료: {res['score']}점 (합격). '{res['cert_title']}' 자격증 취득 현황에 반영되었습니다.")
                    else:
                        print(f"[INFO] 응시 성적({res['score']}점)이 저장되었습니다. 이미 취득한 자격증이면 최초 취득일이 유지됩니다.")
                else:
                    print(f"[INFO] 성적 처리 완료: {res['score']}점 (불합격). 취득 자격증 목록에는 반영되지 않습니다.")

            elif args.command == "record-result-fault-inject":
                rid = parse_reg_id(args.reg_id)
                record_exam_result(conn, rid, args.score, fault_inject=True)

            elif args.command == "add-certification":
                cert_id = create_certification(conn, args.code, args.title, "", args.issuer, args.pass_score)
                print(f"[SUCCESS] 자격증이 신규 등록되었습니다. (Cert ID: {cert_id})")

            elif args.command == "add-exam":
                start_hm, end_hm = args.time.split("-")
                start_ts = f"{args.date} {start_hm}:00"
                end_ts = f"{args.date} {end_hm}:00"
                exam_start = datetime.fromisoformat(start_ts)
                reg_start = args.reg_start or (exam_start - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
                reg_end = args.reg_end or exam_start.strftime("%Y-%m-%d %H:%M:%S")
                exam_id = create_exam(
                    conn, args.cert_id, args.venue_id, args.date,
                    start_ts, end_ts, reg_start, reg_end,
                    args.max_capacity
                )
                print(f"[SUCCESS] 시험 일정이 성공적으로 등록되었습니다. (Exam ID: {exam_id})")

            elif args.command == "set-exam-status":
                if update_exam_status(conn, args.exam_id, args.status):
                    print(f"[SUCCESS] 시험 {args.exam_id} 접수 상태를 {args.status}로 변경했습니다.")
                else:
                    raise ValueError(f"존재하지 않는 시험 ID입니다: {args.exam_id}")

            elif args.command == "get-stats":
                uid = parse_user_id(args.user_id)
                stats = get_user_statistics(conn, uid)
                acq_names = ", ".join([c["title"] for c in stats["acquired_certs"]]) or "없음"
                prep_names = ", ".join(stats["preparing_certs"]) or "없음"
                print(f"=== [{args.user_id} 님의 자격증 성적 통계] ===")
                print(f"- 총 응시 횟수: {stats['total_apps']}회")
                print(f"- 취득 자격증: {len(stats['acquired_certs'])}건 ({acq_names})")
                print(f"- 합격률: {stats['pass_rate']}% / 평균 점수: {stats['avg_score']}점")
                print(f"- 준비 중인 자격증: {len(stats['preparing_certs'])}건 ({prep_names})")

    except OutOfCapacity as e:
        print(f"[ERROR] Transaction Aborted: {e}", file=sys.stderr)
        sys.exit(1)
    except TimeExclusionError as e:
        print(f"[ERROR] Constraint Violation: {e}", file=sys.stderr)
        sys.exit(1)
    except AccessDeniedError as e:
        print(f"[ERROR] Access Denied: {e}", file=sys.stderr)
        sys.exit(1)
    except RuntimeError as e:
        print(f"[CRITICAL] {e}", file=sys.stderr)
        print("[ROLLBACK] 모든 작업이 취소되었습니다. 성적 저장 이전 상태로 복구됩니다.", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
