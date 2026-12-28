"""The zip a person without a terminal downloads."""

import io
import os
import shutil
import stat
import subprocess
import zipfile

import pytest

from splent_io.splent_feature_configurator import bundle

COMMANDS = [
    "splent product:deselect",
    "splent product:create shop --spl line --spl-doi 10.5281/zenodo.1",
    "splent product:select shop",
    "splent feature:install splent-io/splent_feature_auth --pinned --version v1.0.0",
    "splent product:resolve",
    "splent product:derive --dev",
]


def _open(commands=COMMANDS, language="en", name="shop"):
    return zipfile.ZipFile(io.BytesIO(bundle.build(name, commands, language)))


def _read(name, **kwargs):
    return _open(**kwargs).read(f"shop/{name}").decode()


def test_everything_is_in_one_folder_named_after_the_product():
    names = _open().namelist()
    assert {n.split("/")[0] for n in names} == {"shop"}
    for action in ("start", "stop", "create-account"):
        for system in ("cmd", "command", "sh"):
            assert f"shop/{action}.{system}" in names


def test_the_setup_runs_the_commands_of_the_page_and_builds_for_production():
    setup = _read("setup/setup.sh")
    for command in COMMANDS[:-1]:
        assert f"\n{command}\n" in setup
    assert "\nsplent product:build --no-image\n" in setup
    assert "product:derive" not in setup


def test_no_file_keeps_a_placeholder():
    for language in bundle.LANGUAGES:
        archive = _open(language=language)
        for name in archive.namelist():
            text = archive.read(name).decode()
            assert "__PRODUCT__" not in text, name
            assert "__COMMANDS__" not in text, name


def test_scripts_can_be_run_and_the_rest_cannot():
    for info in _open().infolist():
        runs = bool((info.external_attr >> 16) & stat.S_IXUSR)
        assert runs is info.filename.endswith((".sh", ".command")), info.filename


def test_each_system_gets_its_line_endings():
    archive = _open()
    for name in archive.namelist():
        data = archive.read(name)
        if name.endswith((".cmd", ".txt")):
            assert data.count(b"\n") == data.count(b"\r\n"), name
        else:
            assert b"\r" not in data, name


def test_the_instructions_come_in_the_language_of_the_page():
    assert "shop/README.txt" in _open().namelist()
    assert "INSTALA DOCKER" in _read("LEEME.txt", language="es")
    assert "shop/README.txt" in _open(language="fr").namelist()


def test_the_same_product_gives_the_same_zip():
    assert bundle.build("shop", COMMANDS) == bundle.build("shop", COMMANDS)


def test_no_password_travels_in_the_zip():
    # They are made up on the person's computer, never here.
    assert "secrets.token_hex" in _read("setup/setup.sh")
    assert ".env" not in " ".join(_open().namelist())


@pytest.mark.parametrize("name", ["Shop", "a b", "../x", "", "a;b"])
def test_a_name_that_is_not_a_product_is_refused(name):
    with pytest.raises(ValueError):
        bundle.build(name, COMMANDS)


def test_nothing_in_a_command_is_read_as_shell():
    bad = [*COMMANDS[:-1], "splent x $(touch /tmp/hacked);rm", COMMANDS[-1]]
    assert "'$(touch' '/tmp/hacked);rm'" in _read("setup/setup.sh", commands=bad)


def test_commands_that_do_not_derive_are_refused():
    with pytest.raises(ValueError):
        bundle.recipe(["splent product:resolve"])


@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
def test_every_script_is_valid_shell(tmp_path):
    _open().extractall(tmp_path)
    for path in (tmp_path / "shop").rglob("*"):
        if path.suffix in (".sh", ".command"):
            done = subprocess.run(["bash", "-n", str(path)], capture_output=True)
            assert done.returncode == 0, (path, done.stderr)


EXAMPLE = """# required: docker compose up refuses to start until this is set. A long random string will do: openssl rand -hex 32
SECRET_KEY=
SITE_NAME="A shop"
# required: docker compose up refuses to start until this is set.
SOMEONES_API_KEY=
# GUNICORN_WORKERS=4
"""


def _settings(tmp_path, times=1):
    """Run the part of setup.sh that writes .env, as the container does."""
    setup = _read("setup/setup.sh")
    code = setup.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    example, target = tmp_path / ".env.example", tmp_path / ".env"
    example.write_text(EXAMPLE)
    for _ in range(times):
        done = subprocess.run(
            [shutil.which("python3"), "-", str(example), str(target)],
            input=code,
            capture_output=True,
            text=True,
            check=True,
        )
    values = dict(
        line.split("=", 1)
        for line in target.read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    return done.stdout.split(), values, target


def test_passwords_are_made_up_and_a_key_of_someone_else_is_asked_for(tmp_path):
    missing, values, target = _settings(tmp_path)
    assert missing == ["SOMEONES_API_KEY"]
    assert len(values["SECRET_KEY"]) == 64
    assert values["SITE_NAME"] == '"A shop"'
    # A computer somebody is using, not a server: few processes.
    assert values["GUNICORN_WORKERS"] == "2"
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_starting_again_keeps_the_passwords_and_what_the_person_wrote(tmp_path):
    _, first, target = _settings(tmp_path)
    target.write_text(
        target.read_text()
        .replace("SOMEONES_API_KEY=", "SOMEONES_API_KEY=mine")
        .replace("GUNICORN_WORKERS=2", "GUNICORN_WORKERS=5")
        + "SPLENT_WEB_PORT=8080\n"
    )
    missing, second, _ = _settings(tmp_path)
    assert missing == []
    assert second["SECRET_KEY"] == first["SECRET_KEY"]
    assert second["SOMEONES_API_KEY"] == "mine"
    assert second["SPLENT_WEB_PORT"] == "8080"
    assert second["GUNICORN_WORKERS"] == "5"


def test_a_run_of_start_goes_through_its_steps(tmp_path):
    """start.sh with a docker that only writes down what it was asked."""
    if os.name != "posix":
        pytest.skip("needs a POSIX shell")
    _open().extractall(tmp_path)
    (tmp_path / "shop/product/deploy").mkdir(parents=True)
    tools = tmp_path / "bin"
    tools.mkdir()
    docker = tools / "docker"
    docker.write_text(
        '#!/bin/sh\necho "$@" >> "$ASKED"\n'
        '[ "$1 $2" = "compose port" ] && echo 127.0.0.1:5123\n'
        '[ "$1" = run ] && exit ${SETUP_CODE:-0}\n'
        '[ "$1 $2" = "compose $FAILS" ] && exit 1\n'
        '[ "$1" = "$FAILS" ] && exit 1\nexit 0\n'
    )
    docker.chmod(0o755)

    def start(**env):
        asked = tmp_path / "asked"
        asked.write_text("")
        done = subprocess.run(
            ["sh", str(tmp_path / "shop/start.sh")],
            capture_output=True,
            text=True,
            env={
                "PATH": f"{tools}:{os.environ['PATH']}",
                "ASKED": str(asked),
                "SPLENT_NO_BROWSER": "1",
                "FAILS": "-",
                **env,
            },
        )
        steps = [" ".join(x.split()[:2]) for x in asked.read_text().splitlines()]
        return done.returncode, done.stdout, steps

    code, said, steps = start()
    assert code == 0
    assert "http://localhost:5123" in said
    assert steps[2:] == ["compose build", "compose up", "compose port"]

    assert start(FAILS="info")[1].count("Docker is not running") == 1
    # A setting to fill in: setup said which, so nothing else is tried.
    assert start(SETUP_CODE="3")[0] == 3
    assert start(SETUP_CODE="3")[2] == ["info", "run --rm"]
    assert "could not be built" in start(SETUP_CODE="1")[1]
    code, said, steps = start(FAILS="up")
    assert code == 1
    # What to do is the last thing said, not lost above the logs.
    assert "SPLENT_WEB_PORT=8080" in said.splitlines()[-2]
    assert steps[-1] == "compose logs"
