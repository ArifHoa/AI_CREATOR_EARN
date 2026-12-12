from django.http import HttpResponse
from django.shortcuts import redirect, render


def bad_request(request, exception=None):
    return render(
        request,
        "errors/400.html",
        {"error_message": "The request could not be understood."},
        status=400,
    )


def permission_denied(request, exception=None):
    return render(
        request,
        "errors/403.html",
        {"error_message": "You do not have permission to open this page."},
        status=403,
    )


def page_not_found(request, exception=None):
    return render(
        request,
        "errors/404.html",
        {"error_message": "The page may have moved or the address may be incorrect."},
        status=404,
    )


def server_error(request):
    return HttpResponse(
        render(
            request,
            "errors/500.html",
            {"error_message": "Something unexpected happened on our side."},
            status=500,
        ).content,
        status=500,
        content_type="text/html",
    )


def debug_safe_not_found(request, unused_path=None, exception=None):
    return page_not_found(request, exception)
