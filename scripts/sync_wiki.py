#!/usr/bin/env python3
"""Build the GitHub wiki from the slice pull requests.

    python scripts/sync_wiki.py --out /path/to/LLM-eval.wiki      # write pages into a wiki checkout
    python scripts/sync_wiki.py --out /tmp/preview --repo owner/name

For every pull request whose branch starts with `slice/`, it takes the slice's page from
`docs/wiki/` on that branch (so slices still in review are covered), adds the
"## Verification" comment posted on the PR, and writes one wiki page per slice. Home gets
a status table: slice, PR, merged or in review, and the verification verdict.

Needs the GitHub CLI (`gh`) logged in, or GH_TOKEN set (as in GitHub Actions).
Writes files only; committing and pushing the wiki is left to the caller.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from criteria import HYPOTHESES  # noqa: E402

HYPOTHESES_NOTE = ("These put into words the bars committed in criteria.py before any run. "
                   "The wording was added after the pilot; no bar changed.")

SLICE_PAGE = re.compile(r"^Slice-(\d+)-[\w-]+\.md$")
# Matches both "**Verdict:** PASS. ..." and "**Verdict: PASS** (...)".
VERDICT = re.compile(r"\*\*Verdict:\s*(?:\*\*\s*)?([^.(\n*]+)")


def parse_verdict(check: str | None) -> str:
    """Short verdict from a verification comment; never fails on an unexpected format."""
    if not check:
        return "Not verified yet"
    m = VERDICT.search(check)
    return m.group(1).strip().rstrip(",;:") if m and m.group(1).strip() else "See report"


def gh_api(path: str, paginate: bool = False):
    cmd = ["gh", "api", path]
    if paginate:
        cmd.append("--paginate")
    for attempt in range(3):  # the API sometimes fails once under load; don't fail the whole sync
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
            break
        except subprocess.CalledProcessError as e:
            if attempt == 2 or "404" in (e.stderr or ""):
                raise
            time.sleep(3 * (attempt + 1))
    if paginate:
        # --paginate concatenates JSON arrays as `[...][...]`.
        out = "[" + out.strip()[1:-1].replace("][", ",") + "]" if out.strip() else "[]"
    return json.loads(out)


def slice_prs(repo: str) -> list[dict]:
    prs = gh_api(f"repos/{repo}/pulls?state=all&per_page=100", paginate=True)
    prs = [p for p in prs if p["head"]["ref"].startswith("slice/")]
    # Latest PR per branch wins (a branch can be re-opened as a new PR).
    by_branch: dict[str, dict] = {}
    for p in sorted(prs, key=lambda p: p["number"]):
        by_branch[p["head"]["ref"]] = p
    return sorted(by_branch.values(), key=lambda p: p["number"])


def slice_page(repo: str, pr: dict) -> tuple[str, str] | None:
    """(page name, markdown) for this slice, read from docs/wiki on the PR's head commit."""
    ref = pr["head"]["sha"] if pr["state"] == "open" else pr.get("merge_commit_sha") or pr["head"]["sha"]
    number = pr["head"]["ref"].split("/", 1)[1].split("-", 1)[0]
    try:
        listing = gh_api(f"repos/{repo}/contents/docs/wiki?ref={ref}")
    except subprocess.CalledProcessError:
        return None
    for entry in listing:
        m = SLICE_PAGE.match(entry["name"])
        if m and m.group(1) == number:
            blob = gh_api(f"repos/{repo}/contents/docs/wiki/{entry['name']}?ref={ref}")
            return entry["name"][:-3], base64.b64decode(blob["content"]).decode("utf-8")
    return None


def verification(repo: str, pr: dict) -> list[str]:
    """All verification comments on the PR, oldest first."""
    comments = gh_api(f"repos/{repo}/issues/{pr['number']}/comments?per_page=100", paginate=True)
    return [c["body"] for c in comments if c["body"].lstrip().startswith("## Verification")]


def latest_verdict(checks: list[str]) -> str:
    """Verdict from the newest comment that states one (a follow-up update may not)."""
    for check in reversed(checks):
        if VERDICT.search(check):
            return parse_verdict(check)
    return parse_verdict(checks[-1] if checks else None)


def status(pr: dict) -> str:
    if pr.get("merged_at"):
        return f"Merged {pr['merged_at'][:10]}"
    return "In review" if pr["state"] == "open" else "Closed without merging"


def strip_footer(text: str) -> str:
    return re.sub(r"\n+🤖 Generated with \[Claude Code\]\([^)]*\)\s*$", "", text.rstrip())


def build(repo: str) -> dict[str, str]:
    """Return {page name: markdown} for Home and every slice page."""
    pages: dict[str, str] = {}
    rows = []
    for pr in slice_prs(repo):
        found = slice_page(repo, pr)
        if not found:
            continue
        name, doc = found
        checks = verification(repo, pr)
        check = checks[-1] if checks else None
        verdict = latest_verdict(checks)
        title = doc.splitlines()[0].lstrip("# ").strip()
        header = (f"> **Status:** {status(pr)} · **PR:** [#{pr['number']}]({pr['html_url']}) "
                  f"· **Verification:** {verdict}\n")
        body = doc.split("\n", 1)[1] if "\n" in doc else ""
        page = f"# {title}\n\n{header}{body.rstrip()}\n"
        if check:
            page += "\n\n" + strip_footer(check).replace("## Verification", "## Verification report", 1) + "\n"
        pages[name] = page
        rows.append((int(name.split("-")[1]), name, title, pr, verdict))

    merged = sum(1 for r in rows if r[3].get("merged_at"))
    lines = [
        "# LLM-eval",
        "",
        "Can a cheaper model, or a stricter prompt, replace gpt-oss-120b for a Q&A assistant? "
        "And can an LLM judge replace manual review? The project is being rebuilt to answer those "
        "questions one slice per pull request. Each slice page has what changed, its acceptance "
        "criteria and the independent verification report.",
        "",
        "The two hypotheses being tested:",
        "",
        HYPOTHESES[0],
        "",
        HYPOTHESES[1],
        "",
        HYPOTHESES_NOTE,
        "",
        f"**Progress:** {merged} of {len(rows)} slices merged.",
        "",
        "| Slice | Status | PR | Verification |",
        "| --- | --- | --- | --- |",
    ]
    for _, name, title, pr, verdict in sorted(rows):
        label = title.replace("|", "/")
        lines.append(f"| [{label}]({name}) | {status(pr)} | [#{pr['number']}]({pr['html_url']}) | {verdict} |")
    lines += ["", "This wiki is generated by `scripts/sync_wiki.py` from the slice PRs; edits made here "
              "are overwritten on the next sync."]
    pages["Home"] = "\n".join(lines) + "\n"
    return pages


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--repo", default="gshresta-codes/LLM-eval")
    p.add_argument("--out", required=True, help="Folder to write pages into (a wiki checkout)")
    args = p.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pages = build(args.repo)
    for name, text in pages.items():
        (out / f"{name}.md").write_text(text, encoding="utf-8")
    print(f"Wrote {len(pages)} pages to {out}: {', '.join(sorted(pages))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
