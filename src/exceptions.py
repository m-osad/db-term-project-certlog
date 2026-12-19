class CertLogError(Exception):
    """CertLog 시스템 기본 예외 클래스"""
    pass

class AuthError(CertLogError):
    """로그인 인증 실패 예외"""
    pass

class OutOfCapacity(CertLogError):
    """시험 접수 정원 초과 예외 (SC-02)"""
    pass

class TimeExclusionError(CertLogError):
    """동일 일시 중복 시험 접수 예외 (SC-03)"""
    pass

class AccessDeniedError(CertLogError):
    """접수 마감 또는 접수 기간 외 신청 차단 예외 (SC-10)"""
    pass

class RegistrationError(CertLogError):
    """접수 취소 불가 및 상태 불일치 예외 (SC-04)"""
    pass