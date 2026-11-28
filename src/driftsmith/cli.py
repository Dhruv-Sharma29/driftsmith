"""driftsmith CLI (imperative shell). Exit codes: 0 ok/no drift · 1 drift, refused or
mismatch · 2 usage or API error (AGENTS.md; CI depends on them)."""

import argparse
import json
import os
import re
import shlex
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path

from . import __version__, config, plan as planmod, render
from .client import ApiError, Client
from .diff import ASPECTS, diff, has_drift
from .model import Snapshot, flag_from_states, variant_labels
from .writers import merge, pick_writer

STATE_DIR = Path(".driftsmith")


class Refused(Exception):
    """Apply stopped on purpose before writing (exit 1)."""


# --- environment / API helpers -----------------------------------------------------------

def load_dotenv(path=Path(".env")) -> None:
    """Fill FLAGSMITH_* from ./.env if not already set. Never prints values.
    Accepts `export KEY=value` and quoted values, as most .env files use them."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        k, sep, v = line.strip().removeprefix("export ").partition("=")
        k, v = k.strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if sep and k.startswith("FLAGSMITH_") and k not in os.environ:
            os.environ[k] = v


def make_client(read_only: bool) -> Client:
    url, key = os.environ.get("FLAGSMITH_API_URL"), os.environ.get("FLAGSMITH_API_KEY")
    if not url or not key:
        raise ValueError("set FLAGSMITH_API_URL and FLAGSMITH_API_KEY (or put them in ./.env)")
    return Client(url, key, read_only=read_only)


def find_project(api, name: str | None) -> dict:
    projects = api.get_all("/api/v1/projects/")
    if name is None:
        if len(projects) == 1:
            return projects[0]
        raise ValueError(f"--project is required; available: {sorted(p['name'] for p in projects)}")
    hits = [p for p in projects if p["name"] == name]
    if len(hits) != 1:
        raise ValueError(f"project {name!r} not found (or ambiguous); available: {sorted(p['name'] for p in projects)}")
    return hits[0]


def find_env(api, project: dict, name: str) -> dict:
    envs = api.get_all(f"/api/v1/environments/?project={project['id']}")
    hits = [e for e in envs if e["name"] == name]
    if not hits:
        raise ValueError(f"environment {name!r} not in project {project['name']!r}; available: {sorted(e['name'] for e in envs)}")
    return hits[0]


def fetch(api, project: dict, env: dict) -> tuple[Snapshot, dict]:
    doc = api.get(f"/api/v1/environments/{env['api_key']}/document/")
    needs_cr = env.get("minimum_change_request_approvals") is not None \
        or project.get("minimum_change_request_approvals") is not None
    return Snapshot.from_document(doc, v2_versioning=bool(env.get("use_v2_feature_versioning")),
                                  requires_change_requests=needs_cr), doc


def live_flags(api, env: dict, flags) -> dict:
    """Re-read flags from endpoints that bypass the environment-document cache (02-flagsmith-api Q10)."""
    out = {}
    for f in flags:
        q = f"environment={env['id']}&feature={f.feature_id}"
        states = api.get_all(f"/api/v1/features/featurestates/?{q}")
        has_overrides = any(s.get("feature_segment") and s.get("identity") is None for s in states)
        segments = api.get_all(f"/api/v1/features/feature-segments/?{q}") if has_overrides else []
        out[f.feature_name] = flag_from_states(f.feature_id, f.feature_name, states, segments)
    return out


def load_ignore(path: str | None):
    if path is None:
        path = ".driftsmith.toml" if Path(".driftsmith.toml").is_file() else None
    if path is None:
        return None
    return config.matcher(config.parse(Path(path).read_text()))


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- commands ----------------------------------------------------------------------------

def cmd_diff(args, api, out) -> int:
    project = find_project(api, args.project)
    src, sdoc = fetch(api, project, find_env(api, project, args.source))
    tgt, tdoc = fetch(api, project, find_env(api, project, args.target))
    changes = diff(src, tgt, args.aspects, load_ignore(args.config))
    labels = variant_labels(sdoc) | variant_labels(tdoc)
    if args.format == "json":
        print(render.to_json(changes), file=out)
    elif args.format == "md":
        print(render.markdown(changes, args.source, args.target, args.show_ignored, labels, args.redact_values),
              file=out)
    else:
        print(render.table(changes, args.show_ignored, labels, args.redact_values), file=out)
    return 1 if has_drift(changes) else 0


def cmd_plan(args, api, out) -> int:
    project = find_project(api, args.project)
    if args.from_snapshot:
        if len(args.envs) != 1:
            raise ValueError("with --from-snapshot give only the TARGET environment")
        backup = json.loads(Path(args.from_snapshot).read_text())
        src = Snapshot.from_document(backup["document"])
        target_name = args.envs[0]
    else:
        if len(args.envs) != 2:
            raise ValueError("usage: driftsmith plan SOURCE TARGET -o plan.json")
        src, _ = fetch(api, project, find_env(api, project, args.envs[0]))
        target_name = args.envs[1]
    tgt, tdoc = fetch(api, project, find_env(api, project, target_name))
    changes = diff(src, tgt, args.aspects, load_ignore(args.config))
    if args.from_snapshot:
        changes = rollback_scope(backup, src, tgt, changes)
    for c in changes:
        if c.aspect == "feature" and not c.ignored:
            print(f"warning: {c.feature!r} exists in only one environment; not promotable", file=sys.stderr)
    labels = variant_labels(tdoc)
    if args.interactive:
        if not sys.stdin.isatty():
            raise ValueError("--interactive needs a terminal")
        only = set(args.feature) if args.feature else None
        groups = promotable_groups(changes, only)
        keep = choose(groups, input, out, labels)
        if keep is None:
            print("cancelled; no plan written", file=out)
            return 1
        changes = [c for c in changes if (c.feature, c.aspect) in keep]
    p = planmod.build(src, tgt, changes, now(), set(args.feature) if args.feature else None)
    Path(args.output).write_text(planmod.to_json(p) + "\n")
    planned = {(f.feature_name, a) for f in p.features for a in f.aspects}
    print(render.table([c for c in changes if (c.feature, c.aspect) in planned], labels=labels), file=out)
    print(f"\nplan: {len(p.features)} feature(s) -> {args.output}  (review it, then: driftsmith apply {args.output})", file=out)
    return 0


def rollback_scope(backup: dict, src: Snapshot, tgt: Snapshot, changes: list) -> list:
    """Changes a rollback may make: only to the environment the backup came from, and only the
    features and aspects that apply wrote, so later edits by others to anything else survive."""
    if src.environment_key != tgt.environment_key:
        raise ValueError(f"this backup is of environment {src.environment_name!r}, not {tgt.environment_name!r}; "
                         "a rollback only restores the environment it was taken from")
    planned = backup.get("planned")
    if planned is None:
        print("warning: this backup doesn't record what its apply wrote (older driftsmith); the rollback plan "
              "covers every difference, so review it", file=sys.stderr)
        return changes
    return [c for c in changes if c.aspect in planned.get(c.feature, ())]


# --- plan --interactive: per-aspect selection (#542: "perhaps a list of checkboxes" for value,
# enabled state, mv rules, segment overrides) --------------------------------------------

def promotable_groups(changes, only=None) -> list[tuple[str, str, list]]:
    """One row per (feature, aspect) that a plan could include, in diff order."""
    groups: dict[tuple[str, str], list] = {}
    for c in changes:
        if not c.ignored and c.aspect in ASPECTS and (only is None or c.feature in only):
            groups.setdefault((c.feature, c.aspect), []).append(c)
    return [(f, a, cs) for (f, a), cs in groups.items()]


def _summary(changes, labels) -> str:
    parts = []
    for c in changes:
        if c.aspect != "segment_overrides":
            parts.append(f"{render.fmt(c.before, labels)} -> {render.fmt(c.after, labels)}")
        elif c.kind == "reordered":
            parts.append(f"order {render.fmt(c.before)} -> {render.fmt(c.after)}")
        else:
            parts.append(f"{c.kind} {c.segment}")
    return "; ".join(parts)


def choose(groups, ask, out, labels=None) -> set[tuple[str, str]] | None:
    """Checkbox loop. Everything starts selected. Returns kept (feature, aspect) pairs, or
    None if the user quits. `ask` is `input` in real use; tests pass a scripted one."""
    selected = set(range(len(groups)))
    if not groups:
        print("No promotable differences.", file=out)
        return set()
    width = max(len(f) for f, _, _ in groups)
    while True:
        print(file=out)
        for i, (feature, aspect, cs) in enumerate(groups):
            mark = "x" if i in selected else " "
            print(f" {i + 1:>2} [{mark}] {feature:<{width}}  {aspect:<17}  {_summary(cs, labels)}", file=out)
        print(f"\n{len(selected)} of {len(groups)} selected.", file=out)
        try:
            answer = ask("Toggle numbers (e.g. 2 4), a = all, n = none, Enter = write plan, q = quit: ").strip().lower()
        except (EOFError, KeyboardInterrupt):  # Ctrl-D / Ctrl-C cancel, never crash
            print(file=out)
            return None
        if answer == "":
            return {(f, a) for i, (f, a, _) in enumerate(groups) if i in selected}
        if answer == "q":
            return None
        if answer in ("a", "n"):
            selected = set(range(len(groups))) if answer == "a" else set()
            continue
        try:
            picks = {int(x) for x in answer.replace(",", " ").split()}
        except ValueError:
            print(f"Didn't understand {answer!r}.", file=out)
            continue
        if bad := sorted(x for x in picks if not 1 <= x <= len(groups)):
            print(f"No row {', '.join(map(str, bad))}.", file=out)
            continue
        selected ^= {x - 1 for x in picks}


def _filename(name: str) -> str:
    # Environment names are free text ("prod/eu", ".."); a backup must stay inside backups/.
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "environment"


def run_apply(p: planmod.Plan, api, writer_api, confirm, out, state_dir: Path = STATE_DIR) -> int:
    """The apply pipeline (01-architecture §3). `api` reads; `writer_api` is the only writer."""
    env = api.get(f"/api/v1/environments/{p.target_key}/")
    if env["name"] != p.target_env:  # the confirmation asks for p.target_env, so it must be the real name
        raise Refused(f"the plan names target {p.target_env!r}, but its environment key belongs to "
                      f"{env['name']!r}. Nothing was written.")
    project = next((pr for pr in api.get_all("/api/v1/projects/") if pr["id"] == env["project"]), None)
    if project is None:
        raise ValueError(f"the project of {p.target_env!r} is not visible to this API key")

    def checked_read(live: bool):
        before, doc = fetch(api, project, env)
        if planmod.is_stale(p, before):                               # I3
            raise Refused(f"target {p.target_env!r} changed since this plan was made. "
                          "Nothing was written. Re-run `driftsmith plan` and review again.")
        if before.requires_change_requests:                           # I4
            raise Refused(f"{p.target_env!r} requires change-request approvals; driftsmith won't bypass "
                          "them. Nothing was written.")
        # I8: the document may be a cached copy, which would let the stale check above pass on old
        # data and put old data in the backup. Right before writing, the planned features must
        # match an uncached read.
        planned = [before.flags[f.feature_name] for f in p.features] if live else []
        if off := sorted(n for n, f in live_flags(api, env, planned).items() if f != before.flags[n]):
            raise Refused(f"Flagsmith's environment document for {p.target_env!r} doesn't match its live "
                          f"feature states ({', '.join(off)}). The server is probably caching the document "
                          "(CACHE_ENVIRONMENT_DOCUMENT_SECONDS > 0 or CACHE_ENVIRONMENT_DOCUMENT_MODE=PERSISTENT) "
                          "or reading a lagging replica, so driftsmith can't prove the target is unchanged. "
                          "Nothing was written. Wait for the cache to refresh, then re-run `driftsmith plan`.")
        return before, doc

    def snap(flags):
        return Snapshot(env["project"], p.target_key, p.target_env, flags)

    before, doc = checked_read(live=False)                            # refuse before asking
    if not p.features:
        print("plan is empty; nothing to do", file=out)
        return 0
    labels = variant_labels(doc)
    # What will really be written, computed from `desired` (not from the plan's `changes`, which
    # are only for review and could have been edited), against the target as it is now.
    expected = {f.feature_name: merge(before.flags[f.feature_name], f.desired, f.aspects) for f in p.features}
    pending = diff(snap(expected), snap({n: before.flags[n] for n in expected}))
    print(f"Changes to {p.target_env!r} (target now -> after apply):\n{render.table(pending, labels=labels)}\n",
          file=out)
    if not confirm(p):
        raise Refused("not confirmed. Nothing was written.")
    before, doc = checked_read(live=True)  # again: the target may have changed while the prompt was open

    ts = now().replace(":", "")
    stem = f"{_filename(p.target_env)}-{ts}"
    backup = state_dir / "backups" / f"{stem}.json"                   # I5
    n = 1
    while backup.exists():  # two applies in the same second keep both backups
        backup, n = backup.with_name(f"{stem}-{n}.json"), n + 1
    backup.parent.mkdir(parents=True, exist_ok=True)
    # `planned` lets a rollback restore exactly what this apply wrote, and nothing else.
    backup.write_text(json.dumps({"taken_at": ts, "environment": p.target_env, "document": doc,
                                  "planned": {f.feature_name: list(f.aspects) for f in p.features}}, indent=1))
    print(f"backup: {backup}", file=out)

    writer = pick_writer(writer_api, env["id"], p.target_key, before.v2_versioning)
    status = {f.feature_name: "not attempted" for f in p.features}
    error = None
    for f in p.features:                                              # I2: only planned features
        try:
            writer.apply(before.flags[f.feature_name], f.desired, f.aspects)
            status[f.feature_name] = "applied"
        # Any failure after the backup, Ctrl-C included, still gets verify + audit + rollback hint.
        except (Exception, KeyboardInterrupt) as e:
            status[f.feature_name] = "failed"
            error = ("interrupted (Ctrl-C)" if isinstance(e, KeyboardInterrupt)
                     else str(e) if isinstance(e, ApiError) else f"{type(e).__name__}: {e}")
        print(f"  {status[f.feature_name]:14} {f.feature_name}  ({', '.join(f.aspects)})", file=out, flush=True)
        if error:
            break
    for f in p.features:
        if status[f.feature_name] == "not attempted":
            print(f"  {'not attempted':14} {f.feature_name}  ({', '.join(f.aspects)})", file=out)

    # I6: verify by re-reading. The document is one request; where it disagrees with the plan,
    # ask the uncached endpoints (I8), since a cached copy still shows the old state of writes that landed.
    names = [f.feature_name for f in p.features if status[f.feature_name] == "applied"]
    expected = {f.feature_name: merge(before.flags[f.feature_name], f.desired, f.aspects) for f in p.features}
    doc_after, _ = fetch(api, project, env)
    differs = lambda actual: {c.feature for c in diff(snap({n: expected[n] for n in actual}), snap(actual))}
    unsure = differs({n: doc_after.flags[n] for n in names})
    after = {n: doc_after.flags[n] for n in names} | live_flags(api, env, [before.flags[n] for n in sorted(unsure)])
    remaining = diff(snap({n: expected[n] for n in names}), snap(after))
    lagging = sorted(unsure - {c.feature for c in remaining})

    verified = error is None and not remaining
    result = "VERIFIED" if verified else ("FAILED" if error else "MISMATCH")
    with (state_dir / "audit.jsonl").open("a") as log:
        log.write(json.dumps({"at": now(), "source": p.source_env, "target": p.target_env,
                              "fingerprint": p.target_fingerprint, "result": result, "backup": str(backup),
                              "features": [{"name": f.feature_name, "aspects": list(f.aspects),
                                            "status": status[f.feature_name]} for f in p.features]}) + "\n")

    if error:
        print(f"error: {error}", file=out)
    if remaining:
        print("target does not match the plan after writing:\n" + render.table(remaining, labels=labels), file=out)
    if lagging:
        print(f"note: the environment document still shows the old state of {len(lagging)} feature(s). This "
              "server caches it; SDKs in local-evaluation mode get the change when the cache refreshes.", file=out)
    restore = shlex.join(["driftsmith", "plan", "--from-snapshot", str(backup), p.target_env,
                          "--project", project["name"], "-o", "rollback.json"])
    print(f"{result}: {p.target_env} " + ("now matches the plan (0 drift on planned features)" if verified
          else f"- restore with: {restore}"), file=out)
    return 0 if verified else 1


def cmd_apply(args, api, out) -> int:
    p = planmod.from_json(Path(args.plan).read_text())

    def confirm(p) -> bool:
        if args.yes:
            return True
        if not sys.stdin.isatty():
            raise Refused("refusing to apply without a terminal; pass --yes in automation")
        print(f"Apply {len(p.features)} feature(s) from {p.source_env!r} to {p.target_env!r}.", file=out)
        try:
            return input(f"Type the target environment name ({p.target_env}) to confirm: ").strip() == p.target_env
        except (EOFError, KeyboardInterrupt):  # Ctrl-D / Ctrl-C = not confirmed
            return False

    return run_apply(p, api, make_client(read_only=False), confirm, out)


# --- entry point -------------------------------------------------------------------------

def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="driftsmith", description="Find drift between Flagsmith environments; promote it with a reviewed plan.")
    ap.add_argument("--version", action="version", version=f"driftsmith {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--project", help="project name (optional if the key sees one project)")
        p.add_argument("--config", help="ignore rules (default: ./.driftsmith.toml if present)")
        p.add_argument("--aspects", type=lambda s: tuple(s.split(",")), default=ASPECTS,
                       help=f"comma-separated subset of {','.join(ASPECTS)}")

    d = sub.add_parser("diff", help="show drift; exit 1 if any")
    d.add_argument("source"); d.add_argument("target")
    d.add_argument("--format", choices=("table", "md", "json"), default="table")
    d.add_argument("--show-ignored", action="store_true")
    d.add_argument("--redact-values", action="store_true",
                   help="hide flag values in table/md output (e.g. a PR comment on a public repo); "
                        "on/off, weights and order still show")
    common(d)

    pl = sub.add_parser("plan", help="write a reviewable plan file")
    pl.add_argument("envs", nargs="+", metavar="ENV", help="SOURCE TARGET, or just TARGET with --from-snapshot")
    pl.add_argument("-o", "--output", default="plan.json")
    pl.add_argument("--feature", action="append", help="limit to this feature (repeatable)")
    pl.add_argument("--from-snapshot", help="use a backup file as the source (rollback)")
    pl.add_argument("-i", "--interactive", action="store_true",
                    help="choose which features and aspects to promote from a checkbox list")
    common(pl)

    a = sub.add_parser("apply", help="apply a reviewed plan")
    a.add_argument("plan")
    a.add_argument("--yes", action="store_true", help="skip the interactive confirmation")
    return ap


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    load_dotenv()
    try:
        bad = set(getattr(args, "aspects", ())) - set(ASPECTS)
        if bad:
            raise ValueError(f"unknown aspects {sorted(bad)}; valid: {','.join(ASPECTS)}")
        api = make_client(read_only=True)                             # I1: reads can't write
        return {"diff": cmd_diff, "plan": cmd_plan, "apply": cmd_apply}[args.cmd](args, api, sys.stdout)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 1
    except (ApiError, ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except Exception:  # a crash must not exit 1, which CI reads as "drift found"
        traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main())
