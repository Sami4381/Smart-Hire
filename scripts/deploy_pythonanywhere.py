"""Deploy SmartHire to PythonAnywhere through its API (used by GitHub Actions).

Uploads the app files into the app folder on PythonAnywhere, then reloads the web
app. .env, the database and uploaded resumes live only on PythonAnywhere and are
never touched.

Only files changed since the last *successful* deploy are uploaded: after each deploy
the script writes the deployed commit id to .deployed_commit in the app folder, and
the next run diffs against it. If that file is missing, or the commit is unknown
(for example after a force-push), everything is uploaded. A failed deploy does not
update the marker, so the next run uploads its files again. The PythonAnywhere API
is rate limited, so uploads are paced and a "429 throttled" answer is waited out.

Environment variables:
  PA_USERNAME   PythonAnywhere user name (required)
  PA_API_TOKEN  API token from Account > API Token (required)
  PA_HOST       www.pythonanywhere.com (default) or eu.pythonanywhere.com
  PA_APP_DIR    default /home/<username>/smarthire
  PA_DOMAIN     default <username>.pythonanywhere.com
  FULL_DEPLOY=1 ignore the marker and upload everything
  DRY_RUN=1     list what would be uploaded without calling the API
"""

import os
import re
import subprocess
import sys
import time

SKIP_PREFIXES = (".github/", "tests/", "scripts/")
SKIP_FILES = {"pytest.ini", "document.md", ".gitignore"}
PAUSE_BETWEEN_CALLS = 1.6  # seconds; keeps a full upload under the API's per-minute limit
MAX_RETRIES = 6


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def deployable(path: str) -> bool:
    return bool(path) and not path.startswith(SKIP_PREFIXES) and path not in SKIP_FILES


MARKER = ".deployed_commit"


def files_to_upload(base: str) -> tuple[list[str], str]:
    if base and not os.getenv("FULL_DEPLOY") and git("cat-file", "-e", f"{base}^{{commit}}").returncode == 0:
        diff = git("diff", "--name-only", "--diff-filter=ACMR", base, "HEAD")
        if diff.returncode == 0:
            return [f for f in diff.stdout.splitlines() if deployable(f)], f"changed since {base[:7]}"
    tracked = git("ls-files").stdout.splitlines()
    return [f for f in tracked if deployable(f)], "full upload"


def requirements_changed(base: str) -> bool:
    if not base:
        return False
    result = git("diff", "--name-only", base, "HEAD")
    return result.returncode == 0 and "requirements.txt" in result.stdout.split()


def wait_seconds(resp) -> float:
    """How long PythonAnywhere asks us to wait after a 429."""
    header = resp.headers.get("Retry-After")
    if header and header.isdigit():
        return float(header) + 1
    match = re.search(r"available in (\d+) second", resp.text)
    return float(match.group(1)) + 1 if match else 30.0


def call(session, method: str, url: str, **kwargs):
    for attempt in range(MAX_RETRIES + 1):
        resp = session.request(method, url, timeout=120, **kwargs)
        if resp.status_code != 429 or attempt == MAX_RETRIES:
            time.sleep(PAUSE_BETWEEN_CALLS)
            return resp
        delay = wait_seconds(resp)
        print(f"  throttled by PythonAnywhere, waiting {delay:.0f}s")
        time.sleep(delay)
        if "files" in kwargs:  # rewind file objects before resending
            for handle in kwargs["files"].values():
                if hasattr(handle, "seek"):
                    handle.seek(0)
    return resp


def main() -> int:
    if os.getenv("DRY_RUN"):
        files, why = files_to_upload(os.getenv("DEPLOY_BASE", ""))
        print(f"{len(files)} file(s) to upload ({why})")
        print("\n".join(files))
        return 0

    import requests

    username = os.environ["PA_USERNAME"].strip()
    token = os.environ["PA_API_TOKEN"].strip()
    host = (os.getenv("PA_HOST") or "www.pythonanywhere.com").strip()
    app_dir = (os.getenv("PA_APP_DIR") or f"/home/{username}/smarthire").rstrip("/")
    domain = (os.getenv("PA_DOMAIN") or f"{username}.pythonanywhere.com").strip()
    api = f"https://{host}/api/v0/user/{username}"
    session = requests.Session()
    session.headers["Authorization"] = f"Token {token}"

    resp = call(session, "GET", f"{api}/files/path{app_dir}/{MARKER}")
    base = resp.text.strip() if resp.status_code == 200 else ""
    files, why = files_to_upload(base)
    print(f"{len(files)} file(s) to upload ({why})")

    for path in files:
        with open(path, "rb") as fh:
            resp = call(session, "POST", f"{api}/files/path{app_dir}/{path}", files={"content": fh})
        if resp.status_code not in (200, 201):
            print(f"Upload failed for {path}: {resp.status_code} {resp.text[:300]}", file=sys.stderr)
            return 1
        print(f"uploaded {path}")

    resp = call(session, "POST", f"{api}/webapps/{domain}/reload/")
    if resp.status_code != 200:
        print(f"Reload failed: {resp.status_code} {resp.text[:300]}", file=sys.stderr)
        return 1
    head = git("rev-parse", "HEAD").stdout.strip()
    resp = call(session, "POST", f"{api}/files/path{app_dir}/{MARKER}", files={"content": (MARKER, head.encode())})
    if resp.status_code not in (200, 201):
        print(f"::warning::Could not record the deployed commit ({resp.status_code}); next deploy uploads everything.")
    print(f"Deployed {len(files)} file(s) and reloaded https://{domain}")

    if requirements_changed(base):
        print("::warning::requirements.txt changed. Run 'pip install --no-cache-dir -r requirements.txt' "
              "in a PythonAnywhere Bash console (inside the virtualenv), then reload the web app.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
