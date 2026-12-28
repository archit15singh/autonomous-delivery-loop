"""Package public merge evidence for an agent operating LinkedIn's native composer."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from .campaign import active, owner_guard
from .github import PR_URL, gh_json
from .upstream_next import read, write


def source(url):
    match = PR_URL.fullmatch(url)
    if not match:
        raise ValueError("Expected a canonical GitHub PR URL")
    repo, number = match.groups()
    pr = gh_json("api", f"repos/{repo}/pulls/{number}")
    if (pr["html_url"] != url or pr["base"]["repo"]["visibility"] != "public"
            or not pr["merged"] or not pr["merged_at"] or not pr["merge_commit_sha"]):
        raise ValueError("Need a verified public merge")
    return dict(url=url, title=pr["title"], author=pr["user"]["login"],
                head=pr["head"]["sha"], merge=pr["merge_commit_sha"], merged_at=pr["merged_at"])


def screenshots(url, comment):
    # Optional dependency. A fresh anonymous context keeps profile UI out of the crop.
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
        response = page.goto(url, wait_until="domcontentloaded")
        if not response.ok or page.url != url:
            raise ValueError("Cannot capture the public PR")
        targets = [".js-comment-body"]
        if comment:
            targets.append(f"#issuecomment-{comment}")
        images = []
        for selector in targets:
            block = page.locator(selector).first
            block.wait_for(timeout=10000)
            if block.bounding_box()["height"] > 1200:
                raise ValueError("Choose a shorter evidence excerpt")
            images.append(block.screenshot(animations="disabled"))
        return images


def package(folder, url, profile, comment=None):
    if not re.fullmatch(r"https://www\.linkedin\.com/in/[\w-]+/", profile, re.ASCII):
        raise ValueError("Expected a personal LinkedIn profile URL")
    evidence = source(url)
    images = screenshots(url, comment)
    folder.mkdir(parents=True, exist_ok=False)
    write(folder / "source.json", dict(evidence, profile=profile, audience="Anyone", comment=comment))
    (folder / "post.txt").touch()
    for index, data in enumerate(images, 1):
        (folder / f"{index}.png").write_bytes(data)
        (folder / f"{index}.alt.txt").touch()


def preview(folder):
    info = read(folder / "source.json", {})
    files = {}
    for i in range(1, 3 if info["comment"] else 2):
        image = folder / f"{i}.png"
        files[image.name] = dict(sha256=sha256(image.read_bytes()).hexdigest(),
                                 alt=image.with_suffix(".alt.txt").read_text().strip())
    post = (folder / "post.txt").read_text().strip()
    if not post or len(post) > 3000 or not all(item["alt"] for item in files.values()):
        raise ValueError("Supply post text and alt text for each screenshot")
    content = dict(source=info, post=post, images=files)
    return dict(content, fingerprint=sha256(json.dumps(content, sort_keys=True).encode()).hexdigest())


def reserve(folder, fingerprint, approval):
    item = preview(folder)
    info = item["source"]
    if item["fingerprint"] != fingerprint or not approval.strip():
        raise ValueError("Need approval for this exact package")
    evidence = source(info["url"])
    if any(info[k] != v for k, v in evidence.items()):
        raise ValueError("GitHub evidence changed")
    state = active()
    with owner_guard(state):
        focus = read(state / "focus.json", {})
        repo = PR_URL.fullmatch(info["url"]).group(1)
        if repo not in {row["repository"] for row in focus["repositories"]}:
            raise ValueError("Outside campaign scope")
        proposals = read(state / "proposals.json", {})
        if not any(row.get("pr") == info["url"] and row.get("state") == "published"
                   for row in proposals.values()):
            raise ValueError("No matching campaign contribution")
        path = state / "linkedin.json"
        ledger = read(path, {})
        if info["url"] in ledger or any(not record.get("permalink") for record in ledger.values()):
            raise ValueError("Check previous publication or reconcile pending intent")
        ledger[info["url"]] = dict(fingerprint=fingerprint, approval=approval, profile=info["profile"],
                                   folder=str(folder.resolve()), started=datetime.now(timezone.utc).isoformat())
        write(path, ledger)
    return item


def receipt(folder, permalink):
    if not re.fullmatch(r"https://www\.linkedin\.com/feed/update/urn:li:(activity|share|ugcPost):[0-9]+/?", permalink):
        raise ValueError("Expected a LinkedIn post permalink")
    item = preview(folder)
    state = active()
    with owner_guard(state, reconcile=True):
        path = state / "linkedin.json"
        ledger = read(path, {})
        entry = ledger.get(item["source"]["url"], {})
        if entry.get("fingerprint") != item["fingerprint"] or entry.get("permalink"):
            raise ValueError("No matching pending intent")
        entry.update(permalink=permalink, observed=datetime.now(timezone.utc).isoformat())
        write(path, ledger)
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    pack = commands.add_parser("package")
    pack.add_argument("url")
    pack.add_argument("profile")
    pack.add_argument("--comment", type=int)
    commands.add_parser("preview")
    intent = commands.add_parser("reserve")
    intent.add_argument("fingerprint")
    intent.add_argument("approval")
    commands.add_parser("receipt").add_argument("permalink")
    args = vars(parser.parse_args())
    operation = {"package": package, "preview": preview, "reserve": reserve, "receipt": receipt}
    result = operation[args.pop("action")](**args)
    if result:
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
