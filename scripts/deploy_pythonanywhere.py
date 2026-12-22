"""Deploy SmartHire to PythonAnywhere through its API (used by GitHub Actions).

Uploads every file tracked by Git (except tests and CI files) into the app folder
on PythonAnywhere, then reloads the web app. .env, the database and uploaded
resumes live only on PythonAnywhere and are never touched.

Environment variables:
  PA_USERNAME   PythonAnywhere user name (required)
  PA_API_TOKEN  API token from Account > API Token (required)
  PA_HOST       www.pythonanywhere.com (default) or eu.pythonanywhere.com
  PA_APP_DIR    default /home/<username>/smarthire
  PA_DOMAIN     default <username>.pythonanywhere.com
  DRY_RUN=1     list what would be uploaded without calling the API
"""

import os
import subprocess
import sys

SKIP_PREFIXES = (".github/", "tests/", "scripts/")
SKIP_FILES = {"pytest.ini", "document.md", ".gitignore"}


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout
    return [f for f in out.splitlines()
            if f and not f.startswith(SKIP_PREFIXES) and f not in SKIP_FILES]


def requirements_changed() -> bool:
    result = subprocess.run(["git", "diff", "--name-only", "HEAD~1", "HEAD"], capture_output=True, text=True)
    return result.returncode == 0 and "requirements.txt" in result.stdout.split()


def main() -> int:
    files = tracked_files()
    if os.getenv("DRY_RUN"):
        print("\n".join(files))
        print(f"{len(files)} file(s) would be uploaded")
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

    for path in files:
        with open(path, "rb") as fh:
            resp = session.post(f"{api}/files/path{app_dir}/{path}", files={"content": fh}, timeout=60)
        if resp.status_code not in (200, 201):
            print(f"Upload failed for {path}: {resp.status_code} {resp.text[:300]}", file=sys.stderr)
            return 1
        print(f"uploaded {path}")

    resp = session.post(f"{api}/webapps/{domain}/reload/", timeout=120)
    if resp.status_code != 200:
        print(f"Reload failed: {resp.status_code} {resp.text[:300]}", file=sys.stderr)
        return 1
    print(f"Deployed {len(files)} file(s) and reloaded https://{domain}")

    if requirements_changed():
        print("::warning::requirements.txt changed. Run 'pip install -r requirements.txt' in a "
              "PythonAnywhere Bash console (inside the virtualenv), then reload the web app.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
