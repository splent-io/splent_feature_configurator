"""The product name the commands use, and telling the user when it differs.

The rehearsal of the marketplace typed 'Bad Name!' into the configurator. The
page still said 'Valid selection' and the commands quietly became
'product:create bad_name', with nothing on screen saying why. The name is
also handed to splent product:create, which refuses anything that is not a
lowercase Python identifier, a keyword or the name of a SPLENT repository, so
a rewritten name has to be one the CLI accepts.
"""

import keyword
import re

import pytest
from flask import Flask
from flask_babel import Babel

from splent_io.splent_feature_configurator import routes
from splent_io.splent_feature_configurator.services import ConfiguratorService

from .test_services import INDEX

# What splent product:create accepts (splent_cli product_create.py and
# utils/template_drift.py).
CLI_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")
CLI_RESERVED = {"splent_framework", "splent_cli", "splent_docs"}
CLI_RESERVED_PREFIXES = ("splent_feature_", "splent_spl_")


def _accepted_by_the_cli(name):
    return (
        bool(CLI_NAME.fullmatch(name))
        and not keyword.iskeyword(name)
        and name not in CLI_RESERVED
        and not name.startswith(CLI_RESERVED_PREFIXES)
    )


@pytest.fixture()
def service(monkeypatch):
    svc = ConfiguratorService()
    monkeypatch.setattr(svc, "get_index", lambda: INDEX)
    return svc


@pytest.mark.parametrize(
    "typed",
    [
        "Bad Name!",
        "2shop",
        "  42  ",
        "class",
        "import",
        "splent_feature_blog",
        "splent_spl_cms",
        "splent_cli",
        "Ñandú",
        "",
    ],
)
def test_every_rewritten_name_is_one_product_create_accepts(typed):
    assert _accepted_by_the_cli(ConfiguratorService.normalize_product_name(typed))


def test_a_name_starting_with_a_digit_keeps_its_digits():
    assert ConfiguratorService.normalize_product_name("2shop") == "app_2shop"


def test_a_keyword_gets_a_suffix():
    assert ConfiguratorService.normalize_product_name("class") == "class_app"


def test_a_repository_name_gets_a_prefix():
    assert (
        ConfiguratorService.normalize_product_name("splent_feature_blog")
        == "my_splent_feature_blog"
    )


def test_a_valid_name_is_left_alone():
    assert ConfiguratorService.normalize_product_name("my_shop_2") == "my_shop_2"


def test_validate_reports_the_name_the_commands_use(service):
    result = service.validate("demo_spl", ["skin_a"], "Bad Name!")

    assert result["product_name"] == "bad_name"
    assert result["product_name_changed"] is True
    assert "splent product:create bad_name --spl demo_spl" in result["commands"]


def test_validate_says_nothing_changed_for_a_valid_name(service):
    result = service.validate("demo_spl", ["skin_a"], "my_shop")

    assert result["product_name"] == "my_shop"
    assert result["product_name_changed"] is False


def test_an_empty_name_falls_back_and_says_so(service):
    result = service.validate("demo_spl", ["skin_a"], "   ")

    assert result["product_name"] == "my_app"
    assert result["product_name_changed"] is True


def test_the_name_is_reported_on_an_invalid_selection_too(service):
    result = service.validate("demo_spl", ["skin_a", "skin_b"], "Bad Name!")

    assert result["commands"] == []
    assert result["product_name"] == "bad_name"
    assert result["product_name_changed"] is True


# ── The message the page shows ─────────────────────────────────────────


@pytest.fixture()
def request_context():
    app = Flask(__name__)
    Babel(app)
    with app.test_request_context():
        yield


def test_a_rewritten_name_comes_with_a_message(request_context):
    message = routes._product_name_message(
        {"product_name": "bad_name", "product_name_changed": True}, "Bad Name!"
    )

    assert message == (
        "Product names take lowercase letters, digits and underscores, "
        "so the commands use bad_name."
    )
    assert "—" not in message


def test_an_empty_name_comes_with_its_own_message(request_context):
    message = routes._product_name_message(
        {"product_name": "my_app", "product_name_changed": True}, "  "
    )

    assert message == "Without a product name, the commands use my_app."


def test_surrounding_spaces_are_not_a_change(service):
    assert (
        service.validate("demo_spl", ["skin_a"], " my_shop ")["product_name_changed"]
        is False
    )


def test_an_unchanged_name_comes_with_no_message(request_context):
    assert (
        routes._product_name_message(
            {"product_name": "my_shop", "product_name_changed": False}
        )
        is None
    )
