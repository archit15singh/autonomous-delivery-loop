"""Agent-independent read-only verifier and a reproducible delivery example."""
import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from .verify import Contract, verify


BEFORE = "0ff0e7502c141115c459841feed4e9dd31959c24"
REPAIRED = "a17cb88b91ae0d54bd16d0c6a24cad87a22b34a3"


def write(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def code(value, limit=250):
    return "<code>" + escape(str(value)[:limit].replace("\r", " ").replace("\n", " ")).replace("|", "&#124;") + "</code>"


def render(receipts):
    lines = ["# Verification report", "", "| Evidence | Revision | Result |",
             "| --- | --- | --- |"]
    for name, receipt in receipts.items():
        lines.append(f"| {code(name)} | {code(receipt['revision'])} | "
                     f"{code(receipt['verdict'])} / {code(receipt['reason'])} |")
    for name, receipt in receipts.items():
        ci = receipt.get("ci")
        artifact = ci.get("artifact_sha256", "unavailable") if isinstance(ci, dict) else "unavailable"
        lines.extend(("", f"## {code(name)}", "", f"Contract {code(receipt['contract_sha256'])}",
                      f"Artifact {code(artifact)}", ""))
        for probe in receipt["probes"]:
            expect = json.dumps(probe["expect"], sort_keys=True)
            seen = json.dumps(probe["observed"], sort_keys=True)
            lines.append(f"- {code(probe['path'])} {'passed' if probe['passed'] else 'failed'}. "
                         f"Expected {code(expect)}. Observed {code(seen)}.")
    lines.extend(("", "The operator controls review, merge and deployment.", ""))
    return "\n".join(lines)


def origin(value):
    parsed = urlsplit(value)
    if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ("", "/") or parsed.scheme not in {"http", "https"}
            or (parsed.scheme == "http" and parsed.hostname not in {"::1", "127.0.0.1", "localhost"})):
        raise ValueError("select an approved HTTPS origin or a loopback HTTP origin")
    return value.rstrip("/")


def check_runtime(args):
    ci = json.loads(args.ci.read_bytes())
    if (not isinstance(ci, dict) or not re.fullmatch(r"[a-f0-9]{40}", args.revision)
            or not re.fullmatch(r"[a-f0-9]{64}", str(ci.get("artifact_sha256", "")))):
        raise ValueError("verify requires an exact revision and a trusted artifact digest")
    contract = Contract.read(args.contract)
    if ci.get("contract_sha256") != contract.digest:
        raise ValueError("CI must bind this exact reviewed contract")
    impact = json.loads(args.impact.read_bytes()) if args.impact else None
    return verify(contract, origin(args.origin), args.revision, args.deployment, ci, impact_evidence=impact)


def demo(repo, directory):
    # Imports repository-oriented code only for the checkout demo.
    from .revisions import checkout, git
    from .stage import stage

    contract_path = repo / "contracts/named-greeting.json"
    contract = Contract.read(contract_path)
    if contract.digest != "7c3d280dc2b1e85176cf863c7a728a4a78f8ffa8c827b805a81df0dd1c5a402e":
        raise ValueError("the reviewed named-greeting demo contract changed")
    directory.mkdir(parents=True)
    reports = {}
    with TemporaryDirectory(prefix="adl-proof-") as folder:
        root = Path(folder)
        for index, (label, revision, expected) in enumerate(
                (("before", BEFORE, "failed"), ("repaired", REPAIRED, "verified"))):
            with checkout(repo, root / label, revision) as source:
                suite = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
                                       cwd=source, capture_output=True, text=True, timeout=40)
                log = suite.stdout + suite.stderr
                (directory / (label + "-ordinary-tests.log")).write_text(log)
                if suite.returncode or not re.search(r"Ran [1-9][0-9]* tests?", log):
                    raise ValueError(f"ordinary tests did not pass for the {label} snapshot")
            deployment = f"proof-demo-{label}"
            archive = directory / (label + ".tar")
            archive.write_bytes(git("archive", revision, "pilot/", cwd=repo))
            ci_path = directory / (label + "-build.json")
            write(ci_path, {"revision": revision, "deployment": deployment, "status": "passed",
                            "contract_sha256": contract.digest,
                            "artifact_sha256": sha256(archive.read_bytes()).hexdigest()})
            observation = stage(contract_path, archive, ci_path, revision, deployment, repairs_used=index, quiet=True)
            if observation["verdict"] != expected or (label == "before" and observation["reason"] != "probe_failed"):
                raise ValueError(f"demo observed an unexpected verdict: {observation['reason']}")
            reports[label] = observation
            write(directory / (label + ".json"), observation)
    (directory / "report.md").write_text(render(reports))
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    verifier = actions.add_parser("verify")
    verifier.add_argument("--origin", required=True)
    verifier.add_argument("--revision", required=True)
    verifier.add_argument("--deployment", required=True)
    for field in ("contract", "ci", "output"):
        verifier.add_argument("--" + field, type=Path, required=True)
    verifier.add_argument("--impact", type=Path)
    view = actions.add_parser("report")
    view.add_argument("receipt", type=Path)
    example = actions.add_parser("demo")
    example.add_argument("--repo", type=Path, default=Path("."))
    example.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "demo":
            reports = demo(args.repo.resolve(), args.state.resolve())
        elif args.action == "report":
            reports = {args.receipt.stem: json.loads(args.receipt.read_bytes())}
        else:
            report = check_runtime(args)
            write(args.output, report)
            reports = {"verification": report}
        print(render(reports))
        return int(args.action == "verify" and report["verdict"] != "verified")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
