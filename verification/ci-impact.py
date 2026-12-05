"""Choose the full hosted matrix unless every change is known to be isolated."""

import re
import subprocess
import sys


ISOLATED = re.compile(
    r"(?:"
    r"delivery/upstream_(?:actions|ci|cutoff|events|holds|learning|loop|merge|next|outreach|queue|receipts|reviewers)\.py"
    r"|tests/test_(?:upstream_[a-z_]+|console_data|console_learning)\.py"
    r"|delivery/console(?:_[a-z_]+)?\.py|delivery/console_assets/(?:app\.js|index\.html|style\.css)"
    r"|docs/[^/]+\.md|README\.md|scripts/monitor-upstream-queue\.sh"
    r")"
)


def needs_full_suite(paths):
    return not paths or any(not ISOLATED.fullmatch(path) for path in paths)


def main(base, head):
    try:
        diff = subprocess.check_output(
            ["git", "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}", "--"],
            timeout=30,
        )
    except (subprocess.SubprocessError, OSError):
        return True
    paths = diff.decode("utf-8", errors="surrogateescape").removesuffix("\0").split("\0")
    return needs_full_suite(paths)


if __name__ == "__main__":
    print("full=" + str(main(*sys.argv[1:])).lower())
