"""Provision disposable Lima guests for exact-revision project checks."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
from tempfile import TemporaryFile
from uuid import uuid4

from .revisions import FULL_REVISION, checkout, git
from .run_state import record


DEFAULT_TEMPLATE = Path(__file__).resolve().parents[1] / "verification/test-realm.yaml"
GUEST_REPO = "/tmp/adl-source"
BOOTSTRAP = """
set -eu
git init -q "$1"
cd "$1"
printf '%s\n' "$2" > .git/shallow
git index-pack --stdin >/dev/null
git -c advice.detachedHead=false checkout -q --detach "$2"
test "$(git rev-parse HEAD)" = "$2"
"""
ERRORS = (OSError, ValueError, subprocess.SubprocessError)


class Workspace:
    def __init__(self, folder=None, prefix=()):
        self.folder = folder
        self.prefix = prefix

    def git(self, *args, payload=None):
        return subprocess.run(
            [*self.prefix, "git", *args], cwd=self.folder, input=payload if payload is not None else b"",
            capture_output=True, check=True, timeout=120,
        ).stdout


class Host:
    def __init__(self):
        self.platform = platform.platform()

    @contextmanager
    def checkout(self, repo, folder, revision, label):
        with checkout(repo, folder, revision):
            yield Workspace(folder)


def check_config(config, architecture):
    ssh = config["ssh"]
    if (not config["plain"] or any(config.get(key) for key in (
            "mounts", "portForwards", "networks", "additionalDisks", "env", "hostSocket", "guestSocket"))
            or any(ssh.get(key) for key in ("forwardAgent", "forwardX11", "loadDotSSHPubKeys"))
            or config.get("propagateProxyEnv") or config.get("networkOpts", {}).get("hostLoopback")):
        raise ValueError("test realm requires plain mode without host integration")
    images = [image for image in config["images"] if image["arch"] == architecture]
    if (not images or any(not re.fullmatch(r"sha(256:[0-9a-f]{64}|512:[0-9a-f]{128})",
                                          image.get("digest", "")) for image in images)):
        raise ValueError("test realm images must be pinned by digest")
    return images


class LimaRealm:
    def __init__(self, output, template=DEFAULT_TEMPLATE):
        executable = shutil.which("limactl")
        if executable is None:
            raise ValueError("test realm needs limactl on the host")
        self.executable = executable
        self.template = template.resolve(strict=True)
        self.path = output / "realm.json"
        self.evidence = {
            "backend": "lima",
            "template_sha256": sha256(self.template.read_bytes()).hexdigest(),
            "lima_version": self.command("--version"),
            "guests": {},
        }

    def command(self, *args, timeout=60, **kwargs):
        return subprocess.check_output(
            [self.executable, *args], timeout=timeout, **kwargs,
        ).decode().strip()

    def prefix(self, name, directory):
        return (self.executable, "shell", "--preserve-env=false", "--tty=false",
                "--workdir", directory, name, "--")

    @contextmanager
    def checkout(self, repo, folder, revision, label):
        if not FULL_REVISION.fullmatch(revision):
            raise ValueError("test realm needs a full Git SHA")
        name = "adl-realm-" + uuid4().hex[:12]
        guest = {"instance": name, "revision": revision, "cleanup": "pending"}
        self.evidence["guests"][label] = guest
        record(self.path, self.evidence)
        log_path = self.path.parent / f"{label}-vm.log"
        try:
            if sha256(self.template.read_bytes()).hexdigest() != self.evidence["template_sha256"]:
                raise ValueError("test realm template changed during replay")
            with log_path.open("wb") as log:
                subprocess.run(
                    [self.executable, "create", "--tty=false", f"--name={name}", str(self.template)],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    timeout=600, check=True,
                )
                instance = json.loads(self.command("list", name, "--json"))
                guest["images"] = check_config(instance["config"], instance["arch"])
                subprocess.run(
                    [self.executable, "start", "--tty=false", name], stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT, timeout=600, check=True,
                )
            shell = self.prefix(name, "/tmp")
            guest["platform"] = subprocess.check_output(
                [*shell, "uname", "-smr"], timeout=30, text=True,
            ).strip()
            guest["git"] = subprocess.check_output(
                [*shell, "git", "--version"], timeout=30, text=True,
            ).strip()
            # Include the one commit and its tree, without history, refs, hooks or config.
            objects = git("rev-list", "--objects", "--no-object-names", "--no-walk", revision, cwd=repo)
            with TemporaryFile() as pack:
                subprocess.run(["git", "pack-objects", "--stdout"], cwd=repo, input=objects,
                               stdout=pack, timeout=180, check=True)
                pack.seek(0)
                subprocess.run([*shell, "sh", "-ec", BOOTSTRAP, "sh", GUEST_REPO, revision],
                               stdin=pack, timeout=180, check=True)
            yield Workspace(prefix=self.prefix(name, GUEST_REPO))
        except ERRORS as exc:
            guest["error"] = type(exc).__name__
            raise
        finally:
            try:
                with log_path.open("ab") as log:
                    self.command("delete", "--force", name, stderr=log)
                    if name in self.command("list", "--format", "{{.Name}}", stderr=log).splitlines():
                        raise ValueError("test realm VM still exists")
                guest["cleanup"] = "confirmed"
            except ERRORS as exc:
                guest["cleanup"] = "unconfirmed"
                guest["cleanup_error"] = type(exc).__name__
            record(self.path, self.evidence)

    @property
    def platform(self):
        return self.evidence["guests"]["candidate"]["platform"]

    @property
    def verified(self):
        guests = list(self.evidence["guests"].values())
        return bool(guests) and all(
            guest["cleanup"] == "confirmed" and "error" not in guest
            and all(guest[key] == guests[0][key] for key in ("images", "platform", "git"))
            for guest in guests
        )


def environment(output, template):
    return Host() if template is None else LimaRealm(output, template)
