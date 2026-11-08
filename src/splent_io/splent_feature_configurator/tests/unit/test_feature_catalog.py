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
    "uvl": """features
    demo
        mandatory
            auth {org 'splent-io', package 'splent_feature_auth'}
        optional
            mail {org 'splent-io', package 'splent_feature_mail'}
            ghost {org 'splent-io', package 'splent_feature_ghost'}
""",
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
        service.engine({"model": MODEL}),
        known_shorts={"auth", "mail"},
        catalog=service.feature_catalog(INDEX),
    )

    auth = tree["options"][0]
    ghost = next(f for f in tree["options"] if f["short"] == "ghost")
    assert auth["description"] == "Accounts" and auth["version"] == "1.19.1"
    assert ghost["description"] == "" and ghost["version"] is None
    assert ghost["external"] is True


def test_without_a_catalog_a_card_has_no_description_or_version():
    service = ConfiguratorService()
    tree = service.feature_tree(service.engine({"model": MODEL}))

    assert tree["options"][0]["description"] == ""
    assert tree["options"][0]["version"] is None
