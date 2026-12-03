"""Gets a Playwright HTML report ready for a public web page (GitHub Pages).

    SCRUB_SECRET=<login name> python3 scripts/prepare_public_report.py playwright-report

In these apps the username is the whole login (no password), so it must not appear on a public page. Playwright writes it into
step names (e.g. 'Fill "<name>"'), even when every test passes. This script:

1. Refuses when the report has any screenshot, trace or other attachment. Those come from failed or retried
   tests, and a picture of the header can't be cleaned. The report is then only kept as a run artifact.
2. Replaces the username everywhere in the report's text with "test-user", and checks that none is left.

It writes publish=true or publish=false for the next workflow step (GITHUB_OUTPUT) and never fails the run.
"""

import base64
import io
import os
import pathlib
import re
import sys
import zipfile

REPLACEMENT = "test-user"


def say(publish: bool, why: str) -> None:
    print(("Publishing: " if publish else "Not publishing: ") + why)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"publish={'true' if publish else 'false'}\n")


def main() -> None:
    report = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "playwright-report")
    secret = os.environ.get("SCRUB_SECRET", "").strip()
    index = report / "index.html"
    if not secret:
        return say(False, "SCRUB_SECRET is empty, so the report can't be cleaned.")
    if not index.is_file():
        return say(False, f"{index} doesn't exist (the tests didn't run).")

    extra = [p for p in report.rglob("*") if p.is_file() and p != index]
    if extra:
        return say(False, f"the report has {len(extra)} attachment(s) (screenshots or traces from a failed or retried test).")

    pattern = re.compile(re.escape(secret), re.IGNORECASE)
    html = index.read_text(encoding="utf-8")
    match = re.search(r"data:application/zip;base64,([A-Za-z0-9+/=]+)", html)
    if not match:
        return say(False, "the report's data wasn't found; has the Playwright report format changed?")

    # The report's data is a zip file inside index.html. Clean every file in it.
    source = zipfile.ZipFile(io.BytesIO(base64.b64decode(match.group(1))))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            text = source.read(name).decode("utf-8")
            target.writestr(name, pattern.sub(REPLACEMENT, text))
    cleaned_data = base64.b64encode(buffer.getvalue()).decode("ascii")
    html = html[: match.start(1)] + cleaned_data + html[match.end(1) :]
    html = pattern.sub(REPLACEMENT, html)

    # Check the result the same way a reader would see it: unpack it again and search.
    check = zipfile.ZipFile(io.BytesIO(base64.b64decode(cleaned_data)))
    left = sum(len(pattern.findall(check.read(n).decode("utf-8"))) for n in check.namelist())
    if left or pattern.search(html):
        return say(False, "the username is still in the report after cleaning.")

    index.write_text(html, encoding="utf-8")
    say(True, "all tests passed on the first try, and the username was replaced.")


if __name__ == "__main__":
    main()
