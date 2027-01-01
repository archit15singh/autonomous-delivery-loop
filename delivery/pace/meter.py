"""Local read-only observation of this campaign including direct Codex children."""

import collections
import datetime as dt
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path as P

from delivery.campaign import active

from . import pace


def stage_times(state, start):
    totals = collections.Counter()
    path = state / "cleanup-receipts.log"
    if path.exists():
        with path.open() as lines:
            for line in lines:
                try:
                    row = json.loads(line)
                    end = dt.datetime.fromisoformat(row["at"])
                    seconds = float(row["elapsed_s"])
                    if 0 <= seconds <= (end - start).total_seconds():
                        totals[row["stage"]] += seconds
                except (ValueError, KeyError, TypeError):
                    continue
    return {k: round(v, 1) for k, v in totals.items()}


def measure(state, index):
    here = state / "pace"
    config = json.loads((here / "run.json").read_text())
    start = dt.datetime.fromisoformat(config["start"])
    end = dt.datetime.fromisoformat(
        json.loads((state / "focus.json").read_text())["review_at"]
    )
    t = dt.datetime.now(dt.UTC)
    db = sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)
    threads = []
    for owner in sorted(set(config.get("owners", [])) | {config["owner"]}):
        threads.extend(
            db.execute(
                """WITH RECURSIVE tree(id) AS (SELECT ? UNION SELECT child_thread_id FROM thread_spawn_edges JOIN tree ON parent_thread_id=tree.id) SELECT id,rollout_path FROM threads JOIN tree USING(id)""",
                (owner,),
            )
        )
    threads = list(dict.fromkeys(threads))
    requested = set(config.get("owners", [])) | {config["owner"]}
    owners = {k for k, _ in threads}
    supervisors = set(config.get("supervisors", [])) - owners
    for uid in sorted(supervisors):
        threads.extend(
            db.execute("SELECT id, rollout_path FROM threads WHERE id=?", (uid,))
        )
    db.close()
    roles = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0, 0]))
    launches = []
    usage = collections.defaultdict(lambda: [0, 0, 0])
    missing = list((requested | supervisors) - {k for k, _ in threads})
    for k, file in threads:
        p = P(file)
        if not p.exists():
            p = P(file + ".zst")
        if not p.exists():
            missing.append(k)
            continue
        proc = (
            subprocess.Popen(["zstd", "-dc", str(p)], stdout=subprocess.PIPE)
            if p.suffix == ".zst"
            else None
        )
        model = None
        prev = 0
        with proc.stdout if proc else p.open("rb") as stream:
            for line in stream:
                if b'"type":"turn_context"' in line[:160]:
                    model = json.loads(line)["payload"]["model"]
                if b'"type":"token_count"' not in line[:160]:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                info = d["payload"].get("info")
                if not info:
                    continue
                total = info["total_token_usage"]["total_tokens"]
                if total <= prev:
                    continue
                row = info["last_token_usage"]
                if total - prev != row["total_tokens"]:
                    missing.append(k)
                prev = total
                if not start <= dt.datetime.fromisoformat(d["timestamp"]) < end:
                    continue
                role = "supervision" if k in supervisors else "owner"
                bucket = usage[model]
                for i, key in enumerate(
                    ("input_tokens", "cached_input_tokens", "output_tokens")
                ):
                    bucket[i] += row[key]
                    roles[role][model][i] += row[key]
        if proc and proc.wait():
            missing.append(k)
    helpers = collections.Counter()
    for path in (state / "codex-usage").glob("*.json"):
        d = json.loads(path.read_text())
        if not start <= dt.datetime.fromisoformat(d["started"]) < end:
            continue
        launches.append(
            (
                dt.datetime.fromisoformat(d["started"]).timestamp(),
                d["task"],
                d.get("pace_job"),
            )
        )
        helpers[d["task"]] += 1
        if not d["complete"]:
            missing.append(path.name)
        if not d.get("observed"):
            missing.append(path.name)
            continue
        for i, key in enumerate(
            ("input_tokens", "cached_input_tokens", "output_tokens")
        ):
            usage[d["model"]][i] += d["observed"][key] or 0
            roles["helper"][d["model"]][i] += d["observed"][key] or 0
    rates = {
        "gpt-6.2-sol": (50, 2.5, 250),
        "gpt-6.3-astra": (200, 10, 1000),
        "gpt-6-luna": (2.5, 0.25, 12.5),
    }

    def cost(tokens, model):
        a, b, c = tokens
        x, y, z = rates[model]
        return ((a - b) * x + b * y + c * z) / 1e6

    actual = sum(cost(v, k) for k, v in usage.items())
    base = sum(cost(v, "gpt-6.3-astra") for v in usage.values())
    board = json.loads((state / "queue-live-board.json").read_text())
    rows = {r["url"].lower(): r for r in board if r.get("created_at")}
    opened = {
        u: dt.datetime.fromisoformat(r["created_at"])
        for u, r in rows.items()
        if start <= dt.datetime.fromisoformat(r["created_at"]) < end
    }
    merged = {
        u: dt.datetime.fromisoformat(r["merged_at"])
        for u, r in rows.items()
        if r.get("merge_commit")
        and r.get("merged_at")
        and start <= dt.datetime.fromisoformat(r["merged_at"]) < end
    }
    health = json.loads((state / "queue-scan-health.json").read_text())
    asof = min(
        (
            dt.datetime.fromisoformat(r["observed_at"])
            for r in board
            if r.get("observed_at") and r["state"] == "OPEN"
        ),
        default=dt.datetime.fromisoformat(health["at"]),
    )
    fresh = (
        asof >= start
        and health.get("phase") == "complete"
        and health.get("board") == "fresh"
        and health.get("exit") == 0
        and dt.datetime.fromisoformat(health["at"]) >= asof
    )
    mature = {u for u, v in opened.items() if (asof - v).total_seconds() >= 86400}
    result = {
        "observed": t.isoformat(),
        "start": start.isoformat(),
        "owner": config["owner"],
        "pass_seconds": stage_times(state, start),
        "sessions": len(threads),
        "tokens_input_cached_output": usage,
        "usage_gaps": sorted(set(missing)),
        "standard_credits_est": round(actual, 3),
        "billed_credits": None,
        "astra_same_tokens_est": round(base, 3),
        "estimated_savings_pct": round(100 * (1 - actual / base), 2) if base else None,
        "pr_evidence_at": asof.isoformat(),
        "pr_metrics": None
        if not fresh
        else {
            "new": len(opened),
            "merged_new": len(merged.keys() & opened.keys()),
            "inherited_merges": len(merged.keys() - opened.keys()),
            "merge_pct": round(
                100 * len(merged.keys() & opened.keys()) / len(opened), 2
            )
            if opened
            else None,
            "mature_24h": len(mature),
            "merged_24h": sum(
                u in merged and (merged[u] - opened[u]).total_seconds() <= 86400
                for u in mature
            ),
        },
    }
    result.update(
        helper_attempts=helpers,
        estimated_credits_saved=round(base - actual, 3),
        reference="Standard rates per million fresh/cached/output. Sol 50/2.5/250, Astra 200/10/1000, Luna 2.5/0.25/12.5. Excludes setup and external work.",
        board_fresh_at_read=fresh and (t - asof).total_seconds() < 3600,
    )
    if result["pr_metrics"] is not None:
        m = result["pr_metrics"]
        m.update(
            estimated_credits_per_opening=round(actual / len(opened), 2)
            if opened and not missing
            else None,
            merge_24h_pct=round(100 * m["merged_24h"] / len(mature), 2)
            if mature
            else None,
        )
    if missing:
        result["estimated_savings_pct"] = result["estimated_credits_saved"] = None
    result["credits_by_role_est"] = {
        r: round(sum(cost(v, k) for k, v in models.items()), 3)
        for r, models in roles.items()
    }
    result["accounting_version"] = 2
    result["worker_15m"] = pace.utilization(
        here / "jobs",
        pace.window_start(state, max(start.timestamp(), t.timestamp() - 900)),
        t.timestamp(),
        launches,
    )
    result["worker_measurement"] = (
        "Matched helper launch to output, excluding unmatched jobs. Active calls may lack receipts until completion."
    )
    repairs = {}
    invalid_receipts = 0
    for line in (here / "verified-repairs.jsonl").read_text().splitlines():
        try:
            r = json.loads(line)
            if not (
                r["proof"].strip()
                and re.fullmatch("[a-f0-9]{40}", r["head"])
                and re.fullmatch(
                    r"https://github[.]com/[^/]+/[^/]+/pull/[0-9]+", r["url"]
                )
            ):
                raise ValueError("Invalid receipt")
            if start <= dt.datetime.fromisoformat(r["verified"]) < min(end, t):
                repairs[r["url"].lower(), r["head"]] = r
        except (ValueError, TypeError, KeyError, AttributeError):
            invalid_receipts += 1
    result["invalid_repair_receipts"] = invalid_receipts
    result["verified_repairs"] = len(repairs)
    result["estimated_credits_per_verified_repair"] = (
        round(actual / len(repairs), 2)
        if repairs and not missing and not invalid_receipts
        else None
    )
    result["estimated_credits_per_accepted_new_pr"] = (
        round(actual / m["merged_new"], 2)
        if result["pr_metrics"]
        and m["merged_new"]
        and not missing
        and result["board_fresh_at_read"]
        else None
    )
    return result


def save(here, result):

    with (here / "history.jsonl").open("a") as stream:
        print(json.dumps(result), file=stream)
    dest = here / "metrics.json"
    with tempfile.NamedTemporaryFile(mode="w", dir=dest.parent, delete=False) as tmp:
        json.dump(result, tmp, indent=2)
    os.replace(tmp.name, dest)


if __name__ == "__main__":
    os.umask(0o077)
    state = active()
    result = measure(state, P.home() / ".codex/state_5.sqlite")
    if "--save" in sys.argv:
        save(state / "pace", result)
    print(json.dumps(result))
