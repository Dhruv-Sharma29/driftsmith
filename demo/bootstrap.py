"""Bootstrap a fresh local Flagsmith: admin user, org, project, 3 envs, org API key.

Writes FLAGSMITH_API_URL / FLAGSMITH_API_KEY (+ local admin login) to ../.env.
Local demo instance only. Run: python demo/bootstrap.py
"""

import json
import secrets
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "http://localhost:8000"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
ENVS = ["dev", "staging", "production"]


def call(method, path, body=None, token=None):
    req = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **({"Authorization": token} if token else {})},
    )
    try:
        with urllib.request.urlopen(req) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path} -> {e.code}: {e.read().decode()[:500]}")


def main():
    if ENV_FILE.exists():
        sys.exit(f"{ENV_FILE} exists; delete it to re-bootstrap.")

    email, password = "admin@driftsmith.test", secrets.token_urlsafe(18)
    call("POST", "/api/v1/auth/users/", {
        "email": email, "password": password, "re_password": password,
        "first_name": "Demo", "last_name": "Admin",
    })
    token = "Token " + call("POST", "/api/v1/auth/login/", {"email": email, "password": password})["key"]

    org = call("POST", "/api/v1/organisations/", {"name": "Demo"}, token)
    project = call("POST", "/api/v1/projects/", {"name": "Shop", "organisation": org["id"]}, token)
    for name in ENVS:
        call("POST", "/api/v1/environments/", {"name": name, "project": project["id"]}, token)
    key = call("POST", f"/api/v1/organisations/{org['id']}/master-api-keys/",
               {"name": "driftsmith", "is_admin": True}, token)["key"]

    ENV_FILE.write_text(
        f"FLAGSMITH_API_URL={API}\nFLAGSMITH_API_KEY={key}\n"
        f"# local demo admin (dashboard login)\nDEMO_ADMIN_EMAIL={email}\nDEMO_ADMIN_PASSWORD={password}\n"
    )
    ENV_FILE.chmod(0o600)
    print(f"org={org['id']} project={project['id']} envs={ENVS} -> wrote {ENV_FILE.name}")


if __name__ == "__main__":
    main()
