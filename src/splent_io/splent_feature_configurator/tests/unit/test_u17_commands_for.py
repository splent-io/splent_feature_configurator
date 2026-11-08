"""The configurator recipe works pasted as one block into any workspace.

It records the SPL's DOI (an empty workspace has no other way to find the
model), starts detached (product:create refuses to run with a product
selected) and never prompts (a prompt would swallow the next pasted line).
"""

import pytest

from splent_io.splent_feature_configurator.services import ConfiguratorService


def _feature(package, org="splent-io", presence="optional"):
    return {
        "org": org,
        "package": package,
        "presence": presence,
        "group": None,
        "group_kind": None,
    }


def _with_uvl(model):
    """The model with its UVL text, a flat tree of the same features and
    constraints, which is what the configurator solves."""
    lines = ["features", "    demo"]
    for presence in ("mandatory", "optional"):
        members = [
            (short, f)
            for short, f in model["features"].items()
            if f["presence"] == presence
        ]
        if members:
            lines.append(f"        {presence}")
            lines += [
                f"            {short} {{org '{f['org']}', package '{f['package']}'}}"
                for short, f in members
            ]
    if model["constraints"]:
        lines.append("constraints")
        lines += [f"    {a} => {b}" for a, b in model["constraints"]]
    return dict(model, uvl="\n".join(lines) + "\n")


MODEL = {
    "features": {
        "base": _feature("splent_feature_base", presence="mandatory"),
        "blog": _feature("splent_feature_blog", org="splent_io"),
        "local_only": _feature("splent_feature_local_only"),
    },
    "alternative_groups": [],
    "constraints": [],
}
MODEL = _with_uvl(MODEL)

INDEX = {
    "schema": 1,
    "features": [
        {"org": "splent-io", "repo": "splent_feature_base", "version": "v1.4.0"},
        {"org": "splent-io", "repo": "splent_feature_blog", "version": "v2.0.1"},
        # A --local index entry carries no released version.
        {"org": "splent-io", "repo": "splent_feature_local_only", "version": None},
        {"org": "other-org", "repo": "splent_feature_blog", "version": "v9.9.9"},
    ],
    "spls": [
        {
            "name": "demo_spl",
            "description": "Demo",
            "uvl": {"doi": "10.5281/zenodo.21610307"},
            "model": MODEL,
        },
        {"name": "no_doi_spl", "description": "No DOI", "model": MODEL},
    ],
}


@pytest.fixture()
def service(monkeypatch):
    svc = ConfiguratorService()
    monkeypatch.setattr(svc, "get_index", lambda: INDEX)
    return svc


def test_commands_for_includes_spl_doi(service):
    result = service.validate("demo_spl", ["blog", "local_only"], "My Shop")
    assert result["selection_valid"] is True
    assert (
        "splent product:create my_shop --spl demo_spl --spl-doi 10.5281/zenodo.21610307"
    ) in result["commands"]


def test_without_a_doi_no_flag_is_emitted(service):
    result = service.validate("no_doi_spl", ["blog"], "My Shop")
    assert "splent product:create my_shop --spl no_doi_spl" in result["commands"]
    assert not any("--spl-doi" in c for c in result["commands"])


def test_commands_start_detached(service):
    result = service.validate("demo_spl", ["blog"], "My Shop")
    assert result["commands"][0] == "splent product:deselect"
    assert result["commands"][1].startswith("splent product:create my_shop")


def test_feature_install_lines_never_prompt(service):
    result = service.validate("demo_spl", ["blog", "local_only"], "My Shop")
    installs = [c for c in result["commands"] if "feature:install" in c]
    assert installs == [
        "splent feature:install splent-io/splent_feature_base --pinned --version v1.4.0",
        "splent feature:install splent_io/splent_feature_blog --pinned --version v2.0.1",
        "splent feature:install splent-io/splent_feature_local_only --editable",
    ]


# feature:install asks before installing a required feature the product does
# not have yet, so every feature must come after the features it requires.

ORDER_MODEL = {
    "features": {
        "theme": _feature("splent_feature_theme", presence="mandatory"),
        "session_redis": _feature("splent_feature_session_redis"),
        "settings": _feature("splent_feature_settings", presence="mandatory"),
        "courses": _feature("splent_feature_courses"),
        "auth": _feature("splent_feature_auth", presence="mandatory"),
        "media": _feature("splent_feature_media"),
        "redis": _feature("splent_feature_redis"),
    },
    "alternative_groups": [],
    "constraints": [
        ["theme", "settings"],
        ["session_redis", "redis"],
        ["courses", "media"],
        ["media", "auth"],
    ],
}
ORDER_MODEL = _with_uvl(ORDER_MODEL)

ORDER_INDEX = {
    "schema": 1,
    "features": [
        {
            "org": "splent-io",
            "repo": "splent_feature_courses",
            "version": "v1.0.0",
            # The contract can require more than the model declares.
            "requires": {"features": ["auth"]},
        },
    ],
    "spls": [{"name": "order_spl", "model": ORDER_MODEL}],
}


def _installed(commands):
    return [
        c.split()[2].split("/")[1].removeprefix("splent_feature_")
        for c in commands
        if "feature:install" in c
    ]


def test_required_features_are_installed_first(monkeypatch):
    svc = ConfiguratorService()
    monkeypatch.setattr(svc, "get_index", lambda: ORDER_INDEX)
    result = svc.validate("order_spl", ["session_redis", "courses"], "App")
    assert result["selection_valid"] is True
    order = _installed(result["commands"])
    assert sorted(order) == sorted(result["selection"])
    position = {short: i for i, short in enumerate(order)}
    assert position["settings"] < position["theme"]
    assert position["redis"] < position["session_redis"]
    assert position["media"] < position["courses"]
    assert position["auth"] < position["media"]
    # The order of the UVL tree is kept wherever nothing forces a change.
    assert order == [
        "settings",
        "theme",
        "auth",
        "redis",
        "session_redis",
        "media",
        "courses",
    ]


def test_contract_requires_also_order_installs(monkeypatch):
    model = _with_uvl(
        {
            "features": {
                "courses": _feature("splent_feature_courses"),
                "auth": _feature("splent_feature_auth"),
            },
            "alternative_groups": [],
            "constraints": [],
        }
    )
    index = dict(ORDER_INDEX, spls=[{"name": "c_spl", "model": model}])
    svc = ConfiguratorService()
    monkeypatch.setattr(svc, "get_index", lambda: index)
    result = svc.validate("c_spl", ["courses", "auth"], "App")
    assert _installed(result["commands"]) == ["auth", "courses"]


def test_a_requires_cycle_still_emits_every_feature(service):
    model = dict(MODEL, constraints=[["blog", "local_only"], ["local_only", "blog"]])
    commands = service.commands_for(
        "demo_spl", model, ["base", "blog", "local_only"], "x"
    )
    assert sorted(_installed(commands)) == ["base", "blog", "local_only"]


@pytest.mark.parametrize(
    "doi",
    ["10.5281/zenodo.1 x", "10.1002/(SICI)1097-4571", "10.5281/zenodo.1;rm"],
)
def test_a_doi_a_shell_could_misread_is_not_emitted(service, doi):
    commands = service.commands_for("demo_spl", MODEL, ["base"], "x", spl_doi=doi)
    assert commands[1] == "splent product:create x --spl demo_spl"


def test_a_version_with_a_newline_is_not_emitted(service):
    versions = {("splent-io", "splent_feature_base"): "v1.0.0\n"}
    commands = service.commands_for("demo_spl", MODEL, ["base"], "x", versions=versions)
    assert "splent feature:install splent-io/splent_feature_base --editable" in commands
