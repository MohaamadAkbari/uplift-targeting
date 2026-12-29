"""Build the image and use it as a stranger would: `make image-smoke`. Needs Docker, but no real data and no real model.

1. On a fresh clone, `docker compose up` starts the API, and the batch job says what is missing.
2. The API gives the same answers as the code outside the container.
3. On invented customers, the batch job writes the same list as the code outside the container.
4. The image holds no data and no model, and doesn't run as root.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from conftest import make_buying_campaign
from fastapi.testclient import TestClient

from uplift_targeting.config import load_economics
from uplift_targeting.features.build import FEATURES
from uplift_targeting.serve.api import create_app
from uplift_targeting.serve.campaign import CAMPAIGNS, RUN, TARGETING_LIST, run_campaign
from uplift_targeting.serve.final_model import MANIFEST, MODEL, fit_final, save_final_model

ROOT = Path(__file__).resolve().parents[1]
LIMIT_MB = 1_000
# The files in the image, counted from inside. Docker's own number depends on its version: newer ones add the compressed
# download to the unpacked files, so the same image can look a third larger
SIZE = """
import os
sizes = {}
for folder, folders, files in os.walk("/"):
    if folder == "/":
        folders[:] = [name for name in folders if name not in ("proc", "sys", "dev")]
    for name in files:
        found = os.lstat(os.path.join(folder, name))
        sizes[found.st_dev, found.st_ino] = found.st_blocks * 512
print(sum(sizes.values()))
"""


def run(*command, env=None, check=True):
    done = subprocess.run(command, cwd=ROOT, env={**os.environ, **(env or {})}, capture_output=True, text=True)
    if check and done.returncode != 0:
        sys.exit(f"{' '.join(command)}\n{done.stdout}\n{done.stderr}")
    return done


def get(path):
    # No proxy: the API is on this computer
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:8000{path}", timeout=5) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as refusal:
        return refusal.code, json.loads(refusal.read())


def wait_for_the_api():
    for _ in range(60):
        try:
            return get("/health")
        except OSError:
            time.sleep(1)
    sys.exit("the API didn't answer within a minute\n" + run("docker", "compose", "logs", "api").stdout)


def check_fresh_clone(folder, env):
    empty = {name: str(folder / name.lower()) for name in ("DATA_DIR", "MODELS_DIR", "OUTPUTS_DIR")}
    for path in empty.values():
        Path(path).mkdir()
    env = {**env, **empty}
    # Built here and not beforehand, because that is what a fresh clone does
    run("docker", "compose", "up", "-d", "--build", env=env)
    assert wait_for_the_api()[0] == 200
    batch = run("docker", "compose", "ps", "-aq", "batch", env=env).stdout.strip()
    assert run("docker", "wait", batch).stdout.strip() == "1"
    said = run("docker", "logs", batch)
    assert "make final-model" in said.stderr and "make data" in said.stderr, said.stderr
    assert "Traceback" not in said.stderr, said.stderr
    assert get("/health")[0] == 200  # still running
    print("1. Fresh clone: the API runs, and the batch job says what is missing")


def check_api():
    here = TestClient(create_app(ROOT))
    for query in (
        "budget=0.05",
        "budget=0.4&discount=0.1",
        "budget=0.6&discount=0",
        "budget=0.3&dicsount=0",
        "budget=nan",
    ):
        expected = here.get(f"/what-if?{query}")
        assert get(f"/what-if?{query}") == (expected.status_code, expected.json()), query
    print("2. The API gives the same answers inside the container and outside")


def check_batch(folder, env, commit):
    outside = folder / "outside"
    learner, econ = fit_final(make_buying_campaign(8_000), load_economics()), load_economics()
    save_final_model(learner, econ, outside / MODEL, outside / MANIFEST, commit="invented")
    customers = make_buying_campaign(5_000, seed=5)[list(FEATURES)]
    customers.insert(0, "customer_id", [f"c{i:05d}" for i in range(len(customers))])
    data, outputs = folder / "customers", folder / "written"
    data.mkdir()
    outputs.mkdir()
    customers.to_csv(data / "customers.csv", index=False)
    (outside / "reports").mkdir()
    (outside / "reports" / "evaluation.json").write_bytes((ROOT / "reports" / "evaluation.json").read_bytes())
    expected = run_campaign(outside, customers, "smoke")

    env = {**env, "DATA_DIR": str(data), "MODELS_DIR": str(outside / MODEL.parent), "OUTPUTS_DIR": str(outputs)}
    manifest = f"{outside / MANIFEST}:/app/{MANIFEST}:ro"
    job = ("python", "scripts/campaign.py", "smoke", "--customers", "data/customers.csv")
    for _ in range(2):  # the second time, it finds its own campaign and changes nothing
        run("docker", "compose", "run", "--rm", "-v", manifest, "batch", *job, env=env)
    written = outputs / CAMPAIGNS.name / "smoke"
    assert (written / TARGETING_LIST).read_bytes() == (expected / TARGETING_LIST).read_bytes()
    ran = json.loads((written / RUN).read_text())
    assert ran["commit"] == commit
    assert ran["counts"]["emailed"] > 0
    print(f"3. The batch job's list is identical inside and outside: {ran['counts']['emailed']:,} customers")


def check_contents():
    look = "import os; print(os.getuid()); print([p for d in ('data', 'models', 'outputs') for p in os.listdir(d)])"
    inside = run("docker", "run", "--rm", "uplift-targeting", "python", "-c", look).stdout.split("\n")
    assert inside[0] != "0" and inside[1] == "[]", inside
    size = int(run("docker", "run", "--rm", "--user", "0", "uplift-targeting", "python", "-c", SIZE).stdout) / 1e6
    assert 100 < size < LIMIT_MB, f"the image holds {size:,.0f} MB of files, and the limit is {LIMIT_MB:,} MB"
    print(f"4. The image runs as user {inside[0]}, holds no data and no model, and has {size:,.0f} MB of files")


def main():
    commit = run("git", "rev-parse", "HEAD").stdout.strip()
    env = {"COMMIT": commit, "RUN_AS": f"{os.getuid()}:{os.getgid()}"}
    # Its own project name, so that it never touches containers the owner is using
    os.environ["COMPOSE_PROJECT_NAME"] = "uplift-smoke"
    # Under the repository: Docker Desktop on a Mac shares the home folder, but not every temporary folder
    (ROOT / "outputs").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "outputs", prefix="smoke-") as name:
        folder = Path(name)
        try:
            check_fresh_clone(folder, env)
            check_api()
            check_batch(folder, env, commit)
            check_contents()
        finally:
            run("docker", "compose", "down", "--timeout", "2", env=env, check=False)
    print("The image works")


if __name__ == "__main__":
    main()
