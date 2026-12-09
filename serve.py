"""Run the app behind a local HTTPS reverse proxy such as Caddy."""
import os
from urllib.parse import urlparse

from waitress import serve

from app import app


def main():
    admin_pin = os.environ.get("ADMIN_PIN", "")
    secret_key = os.environ.get("SECRET_KEY", "")
    public_base_url = os.environ.get("PUBLIC_BASE_URL", "")
    parsed_url = urlparse(public_base_url)

    problems = []
    if len(admin_pin) < 12 or admin_pin == "1234":
        problems.append("ADMIN_PIN must be a private value with at least 12 characters")
    if len(secret_key) < 32 or secret_key == "change-this-secret-before-publishing":
        problems.append("SECRET_KEY must be a private random value with at least 32 characters")
    if parsed_url.scheme != "https" or not parsed_url.netloc:
        problems.append("PUBLIC_BASE_URL must be https://mahmoud-almorsi.duckdns.org")
    if os.environ.get("TRUST_PROXY") != "1":
        problems.append("Set TRUST_PROXY=1 when running behind Caddy")

    if problems:
        raise SystemExit("Production settings are incomplete:\n- " + "\n- ".join(problems))

    port = int(os.environ.get("APP_PORT", "5000"))
    print(f"Serving privately on 127.0.0.1:{port}; public URL: {public_base_url}")
    serve(app, host="127.0.0.1", port=port, threads=8)


if __name__ == "__main__":
    main()
