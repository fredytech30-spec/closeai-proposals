from django.http import HttpResponse

ALLOWED_ORIGINS = {
    "http://localhost:4200",
    "http://127.0.0.1:4200",
}


class SimpleCorsMiddleware:
    """Minimal zero-dependency CORS middleware for local Angular dev & preflight."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "OPTIONS":
            response = HttpResponse(status=200)
        else:
            response = self.get_response(request)

        origin = request.headers.get("Origin", "")
        response["Access-Control-Allow-Origin"] = origin if origin in ALLOWED_ORIGINS else "*"
        response["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        response["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Requested-With"
        response["Access-Control-Max-Age"] = "86400"
        return response
