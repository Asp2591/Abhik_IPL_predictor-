from prometheus_client import Counter, Histogram

REQUESTS = Counter("ipl_http_requests", "HTTP requests", ["route", "status"])
LATENCY = Histogram("ipl_http_duration_seconds", "HTTP request duration", ["route"])
PREVIEWS = Counter("ipl_previews", "Preview explanation sources", ["source"])
GEMINI = Counter("ipl_gemini_requests", "Gemini call outcomes", ["feature", "outcome"])
