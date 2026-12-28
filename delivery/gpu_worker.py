"""Private Kaggle script template. The submitter appends one JSON-compatible job."""
import json
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree


def execute(job):
    result = {"job": job}
    log = Path("adl.log").resolve()

    def run(*args, cwd=None):
        with log.open("a") as stream:
            subprocess.run(args, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT, check=True)

    try:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            cutoff = datetime.fromisoformat(job["cutoff"])
            if (cutoff - datetime.now(timezone.utc)).total_seconds() <= job["seconds"]:
                raise RuntimeError("Insufficient campaign time after queueing")
            run("git", "init", "-q", tmp)
            run("git", "fetch", "--depth=1", "https://github.com/" + job["repo"] + ".git",
                job["revision"], cwd=repo)
            run("git", "checkout", "--detach", "FETCH_HEAD", cwd=repo)
            result["head"] = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
            if result["head"] != job["revision"]:
                raise RuntimeError("Unexpected revision")
            run(sys.executable, "-m", "pip", "install", "-q", "pytest", ".", cwd=repo)
            import torch

            result.update(torch=torch.__version__, cuda=torch.version.cuda,
                          devices=[torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])
            if not result["devices"] or not torch.version.cuda:
                raise RuntimeError("CUDA unavailable")
            torch.ones(1, device="cuda").sum().item()
            xml = Path("tests.xml").resolve()
            run(sys.executable, "-m", "pytest", "-v", "-rs", job["test"], "-k",
                job["select"], "--junitxml=" + str(xml), cwd=repo)
            cases = ElementTree.parse(xml).findall(".//testcase")
            result["cases"] = [case.attrib["name"] for case in cases]
            result["incomplete"] = [case.attrib["name"] for case in cases
                                    if any(case.find(tag) is not None for tag in ("failure", "error", "skipped"))]
            result["exit"] = 0
    except Exception as exc:
        result["exit"] = getattr(exc, "returncode", 1)
        with log.open("a") as stream:
            traceback.print_exc(file=stream)
    Path("adl.json").write_text(json.dumps(result))
