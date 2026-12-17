"""Integration Builder prototype. Run: python app.py, then open http://127.0.0.1:5000"""
import os
import uuid
from collections import defaultdict
from time import time
from urllib.parse import urlparse


def load_dotenv_file():
    """Load simple KEY=value pairs from .env without overwriting real env vars."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


load_dotenv_file()

from flask import Flask, Response, abort, render_template, request

import generator
import providers
import safety
import sandbox

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2_000_000
BUILDS = {}  # kept in memory only; fine for a prototype
HERE = os.path.dirname(os.path.abspath(__file__))

AI_RATE_LIMIT = int(os.environ.get("AI_RATE_LIMIT", "5"))
AI_RATE_WINDOW = int(os.environ.get("AI_RATE_WINDOW", "3600"))
AI_REQUESTS = defaultdict(list)


def client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() or request.remote_addr or "unknown"


def allow_ai_request():
    now = time()
    bucket = AI_REQUESTS[client_ip()]
    bucket[:] = [t for t in bucket if now - t < AI_RATE_WINDOW]
    if len(bucket) >= AI_RATE_LIMIT:
        return False
    bucket.append(now)
    return True


@app.before_request
def same_site_only():
    # stop other websites from driving this local app
    host = request.host.split(":")[0]
    public_demo = os.environ.get("PUBLIC_DEMO") == "1"
    if host not in ("127.0.0.1", "localhost") and not public_demo:
        abort(403)
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and urlparse(origin).netloc != request.host:
        abort(403)


def check_and_test(code, provider_name):
    provider = providers.get_provider(provider_name)
    problems = safety.check(code, provider["allowed_hosts"])
    if problems:  # unsafe code is never run
        return problems, [], "", False
    results, logs = sandbox.test(code, provider_name)
    return [], results, logs, all(ok for _, ok in results)


def build(docs_url, docs_text, ask, demo, provider_name=providers.DEFAULT_PROVIDER):
    provider = providers.get_provider(provider_name)
    if demo:
        sample_path = os.path.join(HERE, provider["sample"])
        with open(sample_path, encoding="utf-8") as f:
            code = f.read()
        problems, results, logs, passed = check_and_test(code, provider_name)
        return code, problems, results, logs, passed, 1
    docs = docs_text.strip() or generator.fetch_docs(docs_url)
    feedback = ""
    problems, results, logs, passed = [], [], "", False
    code = ""
    for attempt in (1, 2, 3):  # let the model fix its own mistakes, twice at most
        code = generator.generate(docs, ask, feedback)
        problems, results, logs, passed = check_and_test(code, provider_name)
        if passed:
            break
        feedback = "\n".join(problems + [n for n, ok in results if not ok]) + "\n" + logs[-1500:]
    return code, problems, results, logs, passed, attempt


@app.route("/", methods=["GET", "POST"])
def home():
    provider_name = request.form.get("provider") or providers.DEFAULT_PROVIDER
    provider = providers.get_provider(provider_name)
    ctx = {
        "model": generator.MODEL,
        "has_key": bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")),
        "has_access_code": bool(os.environ.get("AI_ACCESS_CODE")),
        "ai_rate_limit": AI_RATE_LIMIT,
        "providers": providers.PROVIDERS,
        "provider_name": provider_name,
        "provider": provider,
    }
    if request.method == "POST":
        try:
            demo = request.form.get("mode") == "demo"
            access_code = os.environ.get("AI_ACCESS_CODE")
            if not demo:
                if access_code and request.form.get("ai_access_code", "") != access_code:
                    raise ValueError("AI access code is incorrect")
                if not allow_ai_request():
                    raise ValueError(f"Live AI is rate limited: {AI_RATE_LIMIT} requests per hour per IP")
            code, problems, results, logs, passed, attempts = build(
                request.form.get("docs_url", ""), request.form.get("docs_text", ""),
                request.form.get("ask", ""), demo,
                provider_name)
            build_id = uuid.uuid4().hex
            BUILDS[build_id] = {"code": code, "passed": passed}
            ctx.update(code=code, problems=problems, results=results, logs=logs,
                       passed=passed, attempts=attempts, build_id=build_id,
                       demo=demo)
        except (ValueError, OSError) as e:
            ctx["error"] = str(e)
    return render_template("index.html", **ctx)


@app.post("/download")
def download():
    item = BUILDS.get(request.form.get("build_id", ""))
    if not item or not item["passed"] or not request.form.get("reviewed"):
        abort(403, "Pass the sandbox tests and confirm your review first")
    return Response(item["code"], mimetype="text/x-python",
                    headers={"Content-Disposition": "attachment; filename=connector.py"})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
