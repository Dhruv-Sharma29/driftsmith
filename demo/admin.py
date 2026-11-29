"""Demo-only admin actions that driftsmith deliberately doesn't offer, used by evidence.sh.

  python demo/admin.py set-value ENV FEATURE VALUE   # simulate a dashboard edit (v1 env)
  python demo/admin.py get-value ENV FEATURE         # read it back, bypassing the document cache
  python demo/admin.py enable-v2 ENV                 # switch an environment to v2 versioning
  python demo/admin.py versions ENV                  # versions per feature (v2 env)

Uses FLAGSMITH_API_URL / FLAGSMITH_API_KEY from ../.env. Payloads: docs/02-flagsmith-api.md.
"""

import sys
import time

from seed import Api, load_env


def main(cmd, env_name, *rest):
    env = load_env()
    api = Api(env["FLAGSMITH_API_URL"], "Api-Key " + env["FLAGSMITH_API_KEY"])
    [project] = api("GET", "/api/v1/projects/")  # an org key sees its own org's single project
    envs = {e["name"]: e for e in api("GET", f"/api/v1/environments/?project={project['id']}")["results"]}
    e = envs[env_name]
    features = {f["name"]: f for f in api("GET", f"/api/v1/projects/{project['id']}/features/")["results"]}

    if cmd == "set-value":
        fname, value = rest
        fs = api("GET", f"/api/v1/environments/{e['api_key']}/featurestates/?feature={features[fname]['id']}")["results"][0]
        api("PUT", f"/api/v1/environments/{e['api_key']}/featurestates/{fs['id']}/", {
            "feature": fs["feature"], "environment": e["id"], "enabled": fs["enabled"],
            "feature_state_value": value,
            "multivariate_feature_state_values": fs["multivariate_feature_state_values"]})
        print(f"{env_name}: {fname} = {value!r}")
    elif cmd == "get-value":
        [fname] = rest
        fs = api("GET", f"/api/v1/environments/{e['api_key']}/featurestates/?feature={features[fname]['id']}")["results"][0]
        print(f"{env_name}: {fname} = {fs['feature_state_value']!r} (live)")
    elif cmd == "enable-v2":
        api("POST", f"/api/v1/environments/{e['api_key']}/enable-v2-versioning/")
        for _ in range(30):  # async (202); usually done in ~4 s
            if api("GET", f"/api/v1/environments/{e['api_key']}/")["use_v2_feature_versioning"]:
                print(f"{env_name}: v2 feature versioning on")
                return
            time.sleep(1)
        sys.exit(f"{env_name}: v2 versioning not enabled after 30 s")
    elif cmd == "versions":
        for name, f in sorted(features.items()):
            n = len(api("GET", f"/api/v1/environments/{e['id']}/features/{f['id']}/versions/")["results"])
            print(f"{env_name}: {name:22} {n} version(s)")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:]) if len(sys.argv) >= 3 else sys.exit(__doc__)
