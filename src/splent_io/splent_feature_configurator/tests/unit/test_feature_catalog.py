"""Descriptions and versions for the option cards, read from the index."""

from splent_io.splent_feature_configurator.services import ConfiguratorService

INDEX = {
    "schema": 1,
    "features": [
        {
            "short": "auth",
            "version": "v1.19.1",
            "project_version": "1.19.1",
            "description": "Accounts",
        },
        {"short": "mail", "version": "v0.5.0"},
        {"short": "odd", "description": 42},
        {"repo": "no_short"},
        "not a feature",
    ],
}

MODEL = {
    "features": {
        "auth": {
            "org": "splent-io",
            "package": "splent_feature_auth",
            "presence": "mandatory",
        },
        "mail": {
            "org": "splent-io",
            "package": "splent_feature_mail",
            "presence": "optional",
        },
        "ghost": {
            "org": "splent-io",
            "package": "splent_feature_ghost",
            "presence": "optional",
        },
    },
    "alternative_groups": [],
    "constraints": [],
}


def test_the_catalog_has_each_description_and_version_without_its_v():
    catalog = ConfiguratorService().feature_catalog(INDEX)

    assert catalog["auth"] == {"description": "Accounts", "version": "1.19.1"}
    assert catalog["mail"] == {"description": "", "version": "0.5.0"}
    assert catalog["odd"] == {"description": "", "version": None}
    assert set(catalog) == {"auth", "mail", "odd"}


def test_an_empty_index_is_an_empty_catalog():
    assert ConfiguratorService().feature_catalog({}) == {}


def test_the_tree_carries_what_the_catalog_says():
    service = ConfiguratorService()
    tree = service.feature_tree(
        MODEL, known_shorts={"auth", "mail"}, catalog=service.feature_catalog(INDEX)
    )

    auth = tree["mandatory"][0]
    ghost = next(f for f in tree["optional"] if f["short"] == "ghost")
    assert auth["description"] == "Accounts" and auth["version"] == "1.19.1"
    assert ghost["description"] == "" and ghost["version"] is None
    assert ghost["external"] is True


def test_without_a_catalog_the_tree_is_as_before():
    tree = ConfiguratorService().feature_tree(MODEL)

    assert "description" not in tree["mandatory"][0]
