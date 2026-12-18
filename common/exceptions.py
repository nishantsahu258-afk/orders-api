from rest_framework import status
from rest_framework.exceptions import APIException


class Conflict(APIException):
    """HTTP 409 for requests that conflict with the current state of a resource."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current state of the resource."
    default_code = "conflict"
