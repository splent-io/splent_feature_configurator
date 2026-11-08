"""
Functional tests for splent_feature_configurator.

Functional tests use Flask's test client to exercise full HTTP
request/response cycles (GET, POST, redirects, rendered HTML).
The ConfiguratorService is patched in the service locator with a fake
that serves a fixture index, so no marketplace/network is needed.
"""

import pytest

from splent_io.splent_feature_configurator.services import ConfiguratorService
from splent_framework.services.service_locator import (
    get_service_class,
    register_service,
)


def _feature(package, presence="optional", group=None, group_kind=None):
    return {
        "org": "splent-io",
        "package": package,
        "presence": presence,
        "group": group,
        "group_kind": group_kind,
    }


DEMO_UVL = """features
    demo_spl
        mandatory
            base {org 'splent-io', package 'splent_feature_base'}
            skin
                alternative
                    skin_a {org 'splent-io', package 'splent_feature_skin_a'}
                    skin_b {org 'splent-io', package 'splent_feature_skin_b'}
        optional
            blog {org 'splent-io', package 'splent_feature_blog'}
constraints
    blog => base
"""

FAKE_INDEX = {
    "schema": 1,
    # blog is deliberately absent: model features missing from the published
    # index render marked as "external" in the configurator.
    "features": [{"short": "base"}, {"short": "skin_a"}, {"short": "skin_b"}],
    "spls": [
        {
            "name": "demo_spl",
            "description": "Demo product line",
            "model": {
                "features": {
                    "base": _feature("splent_feature_base", presence="mandatory"),
                    "skin_a": _feature(
                        "splent_feature_skin_a",
                        presence="mandatory",
                        group="skin",
                        group_kind="alternative",
                    ),
                    "skin_b": _feature(
                        "splent_feature_skin_b",
                        presence="mandatory",
                        group="skin",
                        group_kind="alternative",
                    ),
                    "blog": _feature("splent_feature_blog"),
                },
                "alternative_groups": [
                    {
                        "owner": "skin",
                        "kind": "alternative",
                        "members": ["skin_a", "skin_b"],
                    },
                ],
                "constraints": [["blog", "base"]],
                "uvl": DEMO_UVL,
            },
        },
        {"name": "empty_spl", "description": "No model yet", "model": None},
    ],
}


class FakeConfiguratorService(ConfiguratorService):
    """Same validation logic, fixture index instead of marketplace/network."""

    def get_index(self):
        return FAKE_INDEX


@pytest.fixture()
def configurator_client(test_client):
    app = test_client.application
    original = get_service_class(app, "ConfiguratorService")
    register_service(app, "ConfiguratorService", FakeConfiguratorService)
    yield test_client
    register_service(app, "ConfiguratorService", original)


# ── GET /configurator ─────────────────────────────────────────────────


def test_index_lists_spls(configurator_client):
    response = configurator_client.get("/configurator")
    assert response.status_code == 200
    assert b"demo_spl" in response.data
    assert b"empty_spl" in response.data


# ── GET /configurator/<spl> ───────────────────────────────────────────


def test_configure_renders_feature_tree(configurator_client):
    response = configurator_client.get("/configurator/demo_spl")
    assert response.status_code == 200
    assert b"base" in response.data
    assert b"skin_a" in response.data
    assert b"skin_b" in response.data
    assert b"blog" in response.data
    # alternative group members render as radios, optionals as checkboxes
    assert b'type="radio"' in response.data
    assert b'type="checkbox"' in response.data


def test_configure_marks_unpublished_features_as_external(configurator_client):
    response = configurator_client.get("/configurator/demo_spl")
    assert response.status_code == 200
    html = response.data.decode("utf-8")
    # blog is in the SPL model but not in the index features: tagged external.
    assert "cfg-option__ext" in html
    blog_card = html.split('id="cfg-f-blog"')[1].split("</label>")[0]
    assert "external" in blog_card
    base_card = html.split('id="cfg-f-base"')[1].split("</label>")[0]
    assert "cfg-option__ext" not in base_card


def test_the_required_by_note_sits_inside_its_card(configurator_client):
    html = configurator_client.get("/configurator/demo_spl").data.decode("utf-8")
    blog_card = html.split('id="cfg-f-blog"')[1].split("</label>")[0]
    box = blog_card.split('class="cfg-option__box"')[1]

    # The page writes why a feature is in or out into this note.
    assert 'class="cfg-option__note"' in box
    # The label itself no longer carries the note, which the skin drew as a
    # strip outside the card.
    assert "data-auto-label" not in html


def test_the_product_name_field_has_a_place_for_its_notice(configurator_client):
    html = configurator_client.get("/configurator/demo_spl").data.decode("utf-8")

    assert 'id="cfg-product-name-notice"' in html
    assert "cfg-product-name-help cfg-product-name-notice" in html


def test_configure_unknown_spl_is_404(configurator_client):
    assert configurator_client.get("/configurator/ghost_spl").status_code == 404


def test_configure_spl_without_model_is_404(configurator_client):
    assert configurator_client.get("/configurator/empty_spl").status_code == 404


# ── POST /configurator/<spl>/validate ─────────────────────────────────


def test_validate_valid_selection_returns_commands(configurator_client):
    response = configurator_client.post(
        "/configurator/demo_spl/validate",
        json={"selected": ["skin_a", "blog"], "product_name": "My Demo"},
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["selection_valid"] is True
    assert data["violations"] == []
    assert "base" in data["auto_added"]
    # The recipe starts detached, since product:create refuses to run with a
    # product selected, and every install says how (no version known: editable).
    assert data["commands"][0] == "splent product:deselect"
    assert data["commands"][1] == "splent product:create my_demo --spl demo_spl"
    assert data["commands"][-1] == "splent product:derive --dev"
    assert (
        "splent feature:install splent-io/splent_feature_blog --editable"
        in data["commands"]
    )


def test_validate_says_which_name_the_commands_use(configurator_client):
    response = configurator_client.post(
        "/configurator/demo_spl/validate",
        json={"selected": ["skin_a"], "product_name": "Bad Name!"},
    )
    data = response.get_json()

    assert data["product_name"] == "bad_name"
    assert data["product_name_changed"] is True
    assert data["product_name_message"] == (
        "Product names take lowercase letters, digits and underscores, "
        "so the commands use bad_name."
    )
    assert "splent product:create bad_name --spl demo_spl" in data["commands"]


def test_validate_says_nothing_for_a_valid_name(configurator_client):
    response = configurator_client.post(
        "/configurator/demo_spl/validate",
        json={"selected": ["skin_a"], "product_name": "my_shop"},
    )
    data = response.get_json()

    assert data["product_name_changed"] is False
    assert data["product_name_message"] is None


def test_validate_group_conflict_reports_violation(configurator_client):
    response = configurator_client.post(
        "/configurator/demo_spl/validate",
        json={"selected": ["skin_a", "skin_b"], "product_name": "demo"},
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["selection_valid"] is False
    assert data["commands"] == []
    assert data["violations"]
    violation = data["violations"][0]
    assert violation["code"] == "conflict"
    assert set(violation["features"]) == {"skin_a", "skin_b"}
    assert "cannot go together" in violation["message"]


def test_validate_unknown_spl_is_404(configurator_client):
    response = configurator_client.post(
        "/configurator/ghost_spl/validate", json={"selected": []}
    )
    assert response.status_code == 404


# ── POST /validate with malformed payloads (public endpoint: 400, never 500) ──


def test_validate_non_list_selected_is_400(configurator_client):
    response = configurator_client.post(
        "/configurator/demo_spl/validate", json={"selected": 5}
    )
    assert response.status_code == 400
    assert response.get_json()["error"]


def test_validate_non_string_selected_items_is_400(configurator_client):
    response = configurator_client.post(
        "/configurator/demo_spl/validate", json={"selected": [{"a": 1}]}
    )
    assert response.status_code == 400
    assert response.get_json()["error"]


def test_validate_non_dict_body_is_400(configurator_client):
    response = configurator_client.post("/configurator/demo_spl/validate", json=[1, 2])
    assert response.status_code == 400
    assert response.get_json()["error"]


def test_validate_missing_body_is_400(configurator_client):
    response = configurator_client.post(
        "/configurator/demo_spl/validate",
        data="not json",
        content_type="text/plain",
    )
    assert response.status_code == 400
    assert response.get_json()["error"]


def test_validate_non_string_product_name_is_400(configurator_client):
    response = configurator_client.post(
        "/configurator/demo_spl/validate",
        json={"selected": ["skin_a"], "product_name": 123},
    )
    assert response.status_code == 400
    assert response.get_json()["error"]


def test_validate_works_with_csrf_protection_on(configurator_client):
    """The page posts JSON without a CSRF token, as the browser does."""
    app = configurator_client.application
    previous = app.config.get("WTF_CSRF_ENABLED")
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        response = configurator_client.post(
            "/configurator/demo_spl/validate",
            json={"selected": ["skin_a", "blog"], "product_name": "My Demo"},
        )
    finally:
        app.config["WTF_CSRF_ENABLED"] = previous
    assert response.status_code == 200
    assert response.get_json()["selection_valid"] is True


# ── Titles and the breadcrumb ─────────────────────────────────────────


def _title_and_trail(page):
    import re

    title = re.search(r"<title>(.*?)</title>", page, re.S).group(1).strip()
    site = re.search(r'<meta property="og:site_name" content="([^"]*)"', page).group(1)
    match = re.search(r'<ol class="breadcrumb-trail">(.*?)</ol>', page, re.S)
    items = re.findall(r"<li[^>]*>(.*?)</li>", match.group(1), re.S) if match else []
    trail = [" ".join(re.sub(r"<[^>]+>", " ", i).split()) for i in items]
    return title, site, trail


def test_the_index_is_titled_page_then_site(configurator_client):
    page = configurator_client.get("/configurator").get_data(as_text=True)
    title, site, _ = _title_and_trail(page)

    assert title == f"Configurator · {site}"


def test_a_line_page_is_titled_once_and_its_trail_says_configurator_once(
    configurator_client,
):
    page = configurator_client.get("/configurator/demo_spl").get_data(as_text=True)
    title, site, trail = _title_and_trail(page)

    assert title == f"Configure demo_spl · {site}"
    if trail:  # the admin may have turned the trail off
        assert trail[1:] == ["Configurator", "Configure demo_spl"]
