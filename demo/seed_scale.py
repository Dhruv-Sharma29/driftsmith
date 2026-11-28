"""Scale scenario: N features, every one drifted (enabled and value), in a NEW organisation.

Like seed.py: makes a fresh org + project "Scale" with staging and production, mints an org
API key and points ../.env at it (the previous key is kept as PREVIOUS_FLAGSMITH_API_KEY).
Needs ../.env from demo/bootstrap.py. Run: python demo/seed_scale.py 300
"""

import sys
import time

from seed import ENV_FILE, Api, load_env


def main(n: int) -> None:
    env = load_env()
    api = Api(env["FLAGSMITH_API_URL"])
    api.auth = "Token " + api("POST", "/api/v1/auth/login/", {
        "email": env["DEMO_ADMIN_EMAIL"], "password": env["DEMO_ADMIN_PASSWORD"]})["key"]
    taken = {o["name"] for o in api("GET", "/api/v1/organisations/")["results"]}
    org_name = next(name for i in range(1, 1000) if (name := f"Driftsmith Scale {i}") not in taken)
    org_id = api("POST", "/api/v1/organisations/", {"name": org_name})["id"]
    pid = api("POST", "/api/v1/projects/", {"name": "Scale", "organisation": org_id})["id"]
    staging, _ = (api("POST", "/api/v1/environments/", {"name": name, "project": pid})
                  for name in ("staging", "production"))

    started = time.time()
    for i in range(n):
        f = api("POST", f"/api/v1/projects/{pid}/features/",
                {"name": f"flag_{i:04}", "initial_value": "prod", "default_enabled": False})
        fs = api("GET", f"/api/v1/environments/{staging['api_key']}/featurestates/?feature={f['id']}")["results"][0]
        api("PUT", f"/api/v1/environments/{staging['api_key']}/featurestates/{fs['id']}/", {
            "feature": f["id"], "environment": staging["id"], "enabled": True,
            "feature_state_value": "staging", "multivariate_feature_state_values": []})

    key = api("POST", f"/api/v1/organisations/{org_id}/master-api-keys/",
              {"name": "driftsmith", "is_admin": True})["key"]
    lines = [ln for ln in ENV_FILE.read_text().splitlines() if not ln.startswith("PREVIOUS_FLAGSMITH_API_KEY=")]
    lines = [f"PREVIOUS_{ln}" if ln.startswith("FLAGSMITH_API_KEY=") else ln for ln in lines]
    ENV_FILE.write_text("\n".join([*lines, f"FLAGSMITH_API_KEY={key}"]) + "\n")
    print(f"seeded {org_name!r} / project 'Scale': {n} drifted features in {time.time() - started:.0f} s; "
          ".env now points at it.")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 300)
