"""Create the docs/09-demo.md drift scenario in a NEW organisation on the local instance.

Self-hosted free plan allows 1 project per org (MAX_PROJECTS_IN_FREE_PLAN), so each run
makes a fresh org + project "Shop", mints an org API key for it and points .env at it.
Nothing is deleted; the previous key is kept in .env as PREVIOUS_FLAGSMITH_API_KEY.
Needs ../.env from demo/bootstrap.py. Run: python demo/seed.py
Every endpoint and payload here is verified in docs/02-flagsmith-api.md.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def load_env():
    lines = ENV_FILE.read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))


class Api:
    def __init__(self, url, auth=None):
        self.url, self.auth = url, auth

    def __call__(self, method, path, body=None):
        req = urllib.request.Request(
            self.url + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", **({"Authorization": self.auth} if self.auth else {})},
        )
        try:
            with urllib.request.urlopen(req) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            sys.exit(f"{method} {path} -> {e.code}: {e.read().decode()[:400]}")


def typed(v):
    if isinstance(v, bool):
        return {"type": "bool", "boolean_value": v}
    if isinstance(v, int):
        return {"type": "int", "integer_value": v}
    return {"type": "unicode", "string_value": v}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="Shop")
    args = ap.parse_args()
    env = load_env()
    # Org API keys can't create projects (403), so setup runs as the local demo admin.
    api = Api(env["FLAGSMITH_API_URL"])
    login = api("POST", "/api/v1/auth/login/",
                {"email": env["DEMO_ADMIN_EMAIL"], "password": env["DEMO_ADMIN_PASSWORD"]})
    api.auth = "Token " + login["key"]

    taken = {o["name"] for o in api("GET", "/api/v1/organisations/")["results"]}
    org_name = next(n for i in range(1, 1000) if (n := f"Driftsmith Demo {i}") not in taken)
    org_id = api("POST", "/api/v1/organisations/", {"name": org_name})["id"]
    pid = api("POST", "/api/v1/projects/", {"name": args.project, "organisation": org_id})["id"]
    envs = {n: api("POST", "/api/v1/environments/", {"name": n, "project": pid})
            for n in ("dev", "staging", "production")}

    seg = {n: api("POST", f"/api/v1/projects/{pid}/segments/", {
        "name": n, "project": pid,
        "rules": [{"type": "ALL", "conditions": [], "rules": [
            {"type": "ANY", "rules": [], "conditions": [{"property": prop, "operator": "EQUAL", "value": val}]}]}],
    })["id"] for n, prop, val in (("vip_users", "plan", "vip"), ("beta_testers", "beta", "true"))}

    def feature(name, value, enabled, mv=None):
        body = {"name": name, "initial_value": value, "default_enabled": enabled}
        if mv:
            body |= {"type": "MULTIVARIATE", "multivariate_options": [
                {"type": "unicode", "string_value": v, "default_percentage_allocation": pct} for v, pct in mv]}
        return api("POST", f"/api/v1/projects/{pid}/features/", body)

    feats = {
        "new_checkout": feature("new_checkout", None, False),
        "checkout_button_text": feature("checkout_button_text", "Buy", True),
        "pricing_page": feature("pricing_page", "control", True, [("variant_a", 50), ("variant_b", 50)]),
        "free_shipping": feature("free_shipping", None, False),
        "banner": feature("banner", "default", True),
        "api_base_url": feature("api_base_url", "https://api.shop.test", True),
    }

    def set_default(env_name, fname, **changes):
        e, f = envs[env_name], feats[fname]
        fs = api("GET", f"/api/v1/environments/{e['api_key']}/featurestates/?feature={f['id']}")["results"][0]
        body = {"feature": f["id"], "environment": e["id"], "enabled": fs["enabled"],
                "feature_state_value": fs["feature_state_value"],
                "multivariate_feature_state_values": fs["multivariate_feature_state_values"]}
        weights = changes.pop("weights", None)
        if weights:  # {option_value: pct}; full PUT, since PATCH drops weights (02-flagsmith-api Q1)
            opt = {o["id"]: o["string_value"] for o in f["multivariate_options"]}
            for m in body["multivariate_feature_state_values"]:
                m["percentage_allocation"] = weights[opt[m["multivariate_feature_option"]]]
        body |= changes
        api("PUT", f"/api/v1/environments/{e['api_key']}/featurestates/{fs['id']}/", body)

    def override(env_name, fname, segment, priority, enabled, value, weights=None):
        body = {"feature_segment": {"segment": seg[segment], "priority": priority},
                "enabled": enabled, "feature_state_value": typed(value)}
        if weights:  # {option_value: pct}, a multivariate split for this segment only
            opt = {o["string_value"]: o["id"] for o in feats[fname]["multivariate_options"]}
            body["multivariate_feature_state_values"] = [
                {"multivariate_feature_option": opt[v], "percentage_allocation": pct} for v, pct in weights.items()]
        api("POST", f"/api/v1/environments/{envs[env_name]['api_key']}/features/{feats[fname]['id']}/create-segment-override/",
            body)

    # staging: the tested, ready-to-ship state
    set_default("staging", "new_checkout", enabled=True)
    set_default("staging", "checkout_button_text", feature_state_value="Pay now")
    set_default("staging", "api_base_url", feature_state_value="https://staging.api.shop.test")
    override("staging", "free_shipping", "vip_users", 0, True, "free")
    override("staging", "banner", "beta_testers", 0, True, "beta banner")
    override("staging", "banner", "vip_users", 1, True, "vip banner")
    override("staging", "pricing_page", "vip_users", 0, True, "control", {"variant_a": 30, "variant_b": 70})

    # production: drifted
    set_default("production", "pricing_page", weights={"variant_a": 90, "variant_b": 10})
    override("production", "banner", "vip_users", 0, True, "vip banner")
    override("production", "banner", "beta_testers", 1, True, "beta banner")
    override("production", "pricing_page", "vip_users", 0, True, "control", {"variant_a": 50, "variant_b": 50})

    key = api("POST", f"/api/v1/organisations/{org_id}/master-api-keys/",
              {"name": "driftsmith", "is_admin": True})["key"]
    lines = [ln for ln in ENV_FILE.read_text().splitlines() if not ln.startswith("PREVIOUS_FLAGSMITH_API_KEY=")]
    lines = [f"PREVIOUS_{ln}" if ln.startswith("FLAGSMITH_API_KEY=") else ln for ln in lines]
    ENV_FILE.write_text("\n".join([*lines, f"FLAGSMITH_API_KEY={key}"]) + "\n")

    print(f"seeded org {org_name!r} / project {args.project!r}; .env now points at it.")
    print("staging vs production should show:")
    for line in ("new_checkout: enabled", "checkout_button_text: value", "pricing_page: variants",
                 "pricing_page: override weights (vip_users)",
                 "free_shipping: override added (vip_users)", "banner: overrides reordered",
                 "api_base_url: value (intended, ignore via .driftsmith.toml)"):
        print("  -", line)


if __name__ == "__main__":
    main()
