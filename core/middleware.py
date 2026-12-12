class SecurityHeadersMiddleware:
    """Strict CSP: all scripts and styles are served from our own origin (no inline code)."""

    CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
           "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        resp = self.get_response(request)
        resp.setdefault("Content-Security-Policy", self.CSP)
        resp.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        resp.setdefault("X-Frame-Options", "DENY")
        resp.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        resp.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        resp.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        if request.path.startswith(("/api/", "/workspace")):
            resp["Cache-Control"] = "no-store"
        return resp
