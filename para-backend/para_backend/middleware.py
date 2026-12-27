from django.http import JsonResponse


class HealthCheckMiddleware:
    """
    Lightweight liveness endpoint for Docker / reverse-proxy health checks.

    Placed before SecurityMiddleware and CommonMiddleware so container probes
    hitting ``http://127.0.0.1:8000/health/`` succeed regardless of
    ``ALLOWED_HOSTS`` or ``SECURE_SSL_REDIRECT``.
    """

    HEALTH_PATHS = ("/health", "/health/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info in self.HEALTH_PATHS and request.method in ("GET", "HEAD"):
            return JsonResponse({"status": "ok"})
        return self.get_response(request)


class DisablePatchMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "PATCH":
            return JsonResponse(
                {"detail": 'Method "PATCH" not allowed.'},
                status=405,
                headers={"Allow": "GET, POST, PUT, DELETE, HEAD, OPTIONS"},
            )
        return self.get_response(request)
