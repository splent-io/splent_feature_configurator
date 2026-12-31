"""What each option card says, and the status bar a phone keeps in sight.

Every option shows what the feature does, the version a product would get and
a link to its page in the marketplace, all from the index, and degrades to the
bare name and package for a feature the index does not publish. The package is
drawn as two boxes, org and name, so a narrow card wraps after the slash
instead of at the hyphen of "splent-io".
"""

import pytest
from flask import url_for

from splent_io.splent_feature_configurator.services import ConfiguratorService
from splent_framework.services.service_locator import (
    get_service_class,
    register_service,
)


def _feature(package, presence="optional", group=None, group_kind=None):
    return {
        "org": "splent-io",
        "package": f"splent_feature_{package}",
        "presence": presence,
        "group": group,
        "group_kind": group_kind,
    }


def _leaf(short):
    return f"{short} {{org 'splent-io', package 'splent_feature_{short}'}}"


UVL = f"""features
    cards_spl
        mandatory
            {_leaf("base")}
            session
                alternative
                    {_leaf("session_disk")}
                    {_leaf("session_redis")}
        optional
            captcha
                alternative
                    {_leaf("cloudflare")}
                    {_leaf("recaptcha")}
            feeds
                or
                    {_leaf("rss")}
                    {_leaf("atom")}
            {_leaf("ghost")}
"""

INDEX = {
    "schema": 1,
    "features": [
        {
            "short": "base",
            "repo": "splent_feature_base",
            "org": "splent-io",
            "version": "v1.4.0",
            "project_version": "1.4.0",
            "description": "The shell every product starts from",
        },
        {
            "short": "session_redis",
            "repo": "splent_feature_session_redis",
            "org": "splent-io",
            "version": "v1.1.0",
            "description": "Sessions kept in Redis",
        },
        {
            "short": "session_disk",
            "repo": "splent_feature_session_disk",
            "org": "splent-io",
        },
        {
            "short": "rss",
            "repo": "splent_feature_rss",
            "org": "splent-io",
            "version": "v0.1.0",
        },
        {
            "short": "atom",
            "repo": "splent_feature_atom",
            "org": "splent-io",
            "version": "v0.1.0",
        },
        {
            "short": "cloudflare",
            "repo": "splent_feature_cloudflare",
            "org": "splent-io",
        },
        {"short": "recaptcha", "repo": "splent_feature_recaptcha", "org": "splent-io"},
        # ghost is in the model and not in the index.
    ],
    "spls": [
        {
            "name": "cards_spl",
            "description": "Option cards",
            "model": {
                "features": {
                    "base": _feature("base", "mandatory"),
                    "session_disk": _feature(
                        "session_disk", "mandatory", "session", "alternative"
                    ),
                    "session_redis": _feature(
                        "session_redis", "mandatory", "session", "alternative"
                    ),
                    "cloudflare": _feature(
                        "cloudflare", "optional", "captcha", "alternative"
                    ),
                    "recaptcha": _feature(
                        "recaptcha", "optional", "captcha", "alternative"
                    ),
                    "rss": _feature("rss", "optional", "feeds", "or"),
                    "atom": _feature("atom", "optional", "feeds", "or"),
                    "ghost": _feature("ghost"),
                },
                "alternative_groups": [
                    {
                        "owner": "session",
                        "kind": "alternative",
                        "members": ["session_disk", "session_redis"],
                    },
                    {
                        "owner": "captcha",
                        "kind": "alternative",
                        "members": ["cloudflare", "recaptcha"],
                    },
                    {"owner": "feeds", "kind": "or", "members": ["rss", "atom"]},
                ],
                "constraints": [],
                "uvl": UVL,
            },
        }
    ],
}


class CardsConfiguratorService(ConfiguratorService):
    def get_index(self):
        return INDEX


@pytest.fixture()
def page(test_client):
    app = test_client.application
    original = get_service_class(app, "ConfiguratorService")
    register_service(app, "ConfiguratorService", CardsConfiguratorService)
    try:
        response = test_client.get("/configurator/cards_spl")
        assert response.status_code == 200
        yield response.get_data(as_text=True), app
    finally:
        register_service(app, "ConfiguratorService", original)


def _card(html, short):
    return html.split(f'id="cfg-f-{short}"', 1)[1].split("</label>", 1)[0]


def _input(html, short):
    at = html.index(f'id="cfg-f-{short}"')
    return html[html.rindex("<input", 0, at) : html.index(">", at)]


def test_a_card_says_what_the_feature_does_and_which_version_it_is(page):
    html, _app = page
    base = _card(html, "base")

    assert "The shell every product starts from" in base
    assert "v1.4.0" in base


def test_a_card_links_to_the_feature_page_in_a_new_tab(page):
    html, app = page
    redis = _card(html, "session_redis")

    if "marketplace.detail" in app.view_functions:
        with app.test_request_context():
            sheet = url_for("marketplace.detail", short="session_redis")
        assert f'href="{sheet}"' in redis
        assert 'target="_blank"' in redis
        assert "session_redis in the marketplace, in a new tab" in redis
    else:
        assert "cfg-option__link" not in redis


def test_a_feature_the_index_does_not_publish_degrades_to_name_and_package(page):
    html, _app = page
    ghost = _card(html, "ghost")

    assert "cfg-option__link" not in ghost
    assert "cfg-option__desc" not in ghost
    assert "store-pill" not in ghost
    assert "external" in ghost


def test_the_package_is_two_boxes_org_then_name(page):
    html, _app = page
    redis = _card(html, "session_redis")

    assert (
        '<span class="cfg-option__org">splent-io/</span>'
        '<span class="cfg-option__package">splent_feature_session_redis</span>'
    ) in redis


def test_groups_are_worded_by_their_kind(page):
    html, _app = page

    def hint(owner):
        choice = html.split(f'data-choice-owner="{owner}"', 1)[1]
        return choice.split('class="cfg-choice__hint">', 1)[1].split("</span>", 1)[0]

    # Whether a group must be answered at all is the solver's call, which
    # the page shows live; the heading only says how many it takes.
    assert hint("session") == "Pick one."
    assert hint("captcha") == "Pick one."
    assert hint("feeds") == "Pick one or more."


def test_an_or_group_takes_checkboxes_and_offers_no_none(page):
    html, _app = page

    assert 'type="checkbox"' in _input(html, "rss")
    assert 'type="radio"' in _input(html, "cloudflare")
    assert 'id="cfg-g-captcha-none"' in html
    assert 'id="cfg-g-feeds-none"' not in html


def test_the_status_bar_points_at_the_panel(page):
    html, _app = page

    assert 'id="cfg-bar"' in html
    assert 'href="#cfg-panel"' in html
    assert 'id="cfg-panel"' in html
    # The bar sits in the options column, so it docks above the panel.
    assert html.index('id="cfg-bar"') < html.index('id="cfg-panel"')
