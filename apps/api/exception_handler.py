from rest_framework.views import exception_handler as drf_exception_handler
from rest_framework.exceptions import ValidationError


def custom_exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return response
    error_code = getattr(exc, "default_code", "api_error")
    if isinstance(response.data, dict) and "detail" in response.data:
        message = str(response.data["detail"])
        details = {}
    else:
        message = "Request could not be processed."
        details = response.data
    response.data = {
        "error": {
            "code": error_code,
            "message": message,
            "details": details,
        }
    }
    return response
