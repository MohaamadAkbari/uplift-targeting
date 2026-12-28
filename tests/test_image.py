"""The container's files, checked without Docker. `make image-smoke` checks the image itself."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = (ROOT / "Dockerfile").read_text()
IGNORE = (ROOT / ".dockerignore").read_text().split("\n")
COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
PINS = dict(re.findall(r"^([a-z0-9-]+)==([^\s;]+)", (ROOT / "requirements-serve.txt").read_text(), re.M))


def test_the_image_has_the_libraries_that_made_the_model():
    versions = yaml.safe_load((ROOT / "configs" / "final_model.yaml").read_text())["versions"]
    del versions["python"]  # the image runs 3.13: `make image-smoke` and the owner's run compare the lists
    assert {name: PINS.get(name) for name in versions} == versions


def test_the_image_has_no_training_or_test_library():
    assert not {"econml", "pytest", "jupyter", "ruff", "httpx"} & set(PINS)


def test_the_base_image_is_pinned_by_digest():
    assert re.search(r"^FROM python:3\.13-slim@sha256:[0-9a-f]{64}$", DOCKERFILE, re.M)


def test_it_doesnt_run_as_root():
    users = re.findall(r"^USER (\S+)", DOCKERFILE, re.M)
    assert users and users[-1] not in ("root", "0")


def test_files_that_only_the_owner_can_read_still_work_in_the_image():
    """COPY keeps each file's permissions, and git doesn't record them, so a private file on one computer would stop
    the image there and nowhere else. The permissions are opened after the last COPY and before the user changes."""
    opened = DOCKERFILE.index("chmod -R a+rX /app")
    assert DOCKERFILE.rindex("\nCOPY ") < opened < DOCKERFILE.index("\nUSER ")


def test_only_listed_files_can_enter_the_image():
    assert IGNORE[0] == "*"
    allowed = {line[1:] for line in IGNORE if line.startswith("!")}
    assert not {name for name in allowed if name.split("/")[0] in ("data", "models", "outputs", ".git", "docs")}
    copied = {name for line in re.findall(r"^COPY (.+)$", DOCKERFILE, re.M) for name in line.split()[:-1]}
    assert copied == allowed
    assert all((ROOT / name).exists() for name in copied)


def test_the_api_is_only_open_on_this_computer():
    assert COMPOSE["services"]["api"]["ports"] == ["127.0.0.1:8000:8000"]
    assert "volumes" not in COMPOSE["services"]["api"]  # it needs no model and no customer data


def test_the_batch_job_can_only_write_its_outputs():
    writable = [volume for volume in COMPOSE["services"]["batch"]["volumes"] if not volume.endswith(":ro")]
    assert len(writable) == 1 and writable[0].endswith(":/app/outputs")
    assert "depends_on" not in COMPOSE["services"]["api"]  # so it runs whatever the batch job does
