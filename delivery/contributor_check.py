"""Inspect outgoing Git metadata locally without printing contributor addresses."""
import argparse
from pathlib import Path
import subprocess


def inspect_commits(repo, base, *, candidate="HEAD", require_signature=False, dco=False, public_email=False):
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=repo, text=True, stderr=subprocess.DEVNULL
        ).rstrip("\n")

    base = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}")
    head = git("rev-parse", "--verify", "--end-of-options", candidate + "^{commit}")
    # A stale or incomplete range can hide commits. Require the actual fork point.
    git("merge-base", "--is-ancestor", base, head)
    commits = git("rev-list", f"{base}..{head}").splitlines()
    if not commits:
        raise ValueError("empty outgoing range")
    expected = [git("var", f"GIT_{role}_IDENT").rsplit(" ", 2)[0]
                for role in ("AUTHOR", "COMMITTER")]
    errors = []
    for sha in commits:
        def report(reason):
            errors.append(f"{sha[:12]} {reason}")

        author, committer = git("show", "-s", "--format=%an <%ae>%n%cn <%ce>", sha).splitlines()
        if [author, committer] != expected:
            report("identity differs from the active Git identity, review authorship")
        for role, identity in (("author", author), ("committer", committer)):
            email = identity.rsplit("<", 1)[-1].removesuffix(">").lower()
            if "@" not in email or email.endswith((".local", "@localhost")):
                report(f"invalid or local {role} address")
            if public_email and email.endswith("@users.noreply.github.com"):
                report(f"GitHub noreply {role} address")
        if require_signature and git("show", "-s", "--format=%G?", sha) != "G":
            report("missing or untrusted signature")
        if dco:
            trailers = git("show", "-s", "--format=%(trailers:key=Signed-off-by,valueonly)", sha)
            if author not in trailers.splitlines():
                report("missing matching author sign-off")
    return head, len(commits), errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("base", help="verified PR fork point (exclusive)")
    parser.add_argument("--require-signature", action="store_true")
    parser.add_argument("--public-email", action="store_true", help="reject GitHub noreply addresses")
    parser.add_argument("--dco", action="store_true")
    args = parser.parse_args()
    try:
        head, count, errors = inspect_commits(**vars(args))
    except (ValueError, OSError, subprocess.CalledProcessError):
        parser.error("cannot verify outgoing range, identity or metadata, check checkout and history")
    print(f"{head} checked {count} outgoing commit(s)")
    for error in errors:
        print(error)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
