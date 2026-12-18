from rest_framework import status
from rest_framework.exceptions import APIException, ErrorDetail


class Conflict(APIException):
    """HTTP 409 with a machine-readable ``code`` alongside the human-readable detail.

    Any extra keyword arguments are included in the response body to give
    clients context (for example the current status of an order).
    """

    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current state of the resource."
    default_code = "conflict"

    def __init__(self, detail=None, code=None, **context):
        code = code or self.default_code
        message = detail or self.default_detail
        body = {"detail": ErrorDetail(message, code=code), "code": code, **context}
        super().__init__(detail=body, code=code)
