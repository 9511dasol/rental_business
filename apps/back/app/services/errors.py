"""서비스 계층의 업무 규칙 위반.

서비스는 HTTP 를 모른다. 규칙을 어기면 아래 예외를 던지고, main.py 의 예외 처리기가
같은 모양의 응답({"detail": ...})으로 바꾼다. 상태 코드는 기존 HTTPException 과 같다.
"""

from __future__ import annotations


class ServiceError(Exception):
    """업무 규칙 위반. 하위 클래스가 상태 코드를 정한다."""

    status_code = 400

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(ServiceError):
    """없거나 다른 소유자의 것(둘을 구분하지 않는다)."""

    status_code = 404


class ConflictError(ServiceError):
    """지금 상태와 맞지 않는 요청(이미 취소됨, 이력이 있어 삭제 불가 등)."""

    status_code = 409


class InvalidError(ServiceError):
    """입력 자체가 규칙에 어긋난다(합친 값이 규칙을 깨는 경우 포함)."""

    status_code = 422
