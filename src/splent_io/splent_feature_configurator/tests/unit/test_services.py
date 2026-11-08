"""
Unit tests for splent_feature_configurator.

Unit tests verify individual classes and functions in isolation.
External dependencies (DB, HTTP, other services) MUST be mocked.
These tests should be fast and have zero side effects.
"""

import json

import pytest

from splent_io.splent_feature_configurator.services import ConfiguratorService


def _feature(package, presence="optional", group=None, group_kind=None):
    return {
        "org": "splent-io",
        "package": package,
        "presence": presence,
        "group": group,
        "group_kind": group_kind,
    }


def _pkg(short):
    return "{org 'splent-io', package 'splent_feature_%s'}" % short


# Fixture SPL: a mandatory base with a parameter, a required alternative group
# (skin_a | skin_b), a transitive chain comments => blog => media, the
# session_redis => redis pair the marketplace got wrong, skin_b excluding
# media, and locked, whose contract needs a feature the line does not have.
UVL = f"""features
    demo_spl
        mandatory
            base {_pkg("base")}
                mandatory
                    base_mode {{param 'BASE_MODE'}}
                        alternative
                            mode_fast {{value 'fast'}}
                            mode_safe {{value 'safe'}}
            skin
                alternative
                    skin_a {_pkg("skin_a")}
                    skin_b {_pkg("skin_b")}
        optional
            blog {_pkg("blog")}
            comments {_pkg("comments")}
            media {_pkg("media")}
            redis {_pkg("redis")}
            session_redis {_pkg("session_redis")}
            locked {_pkg("locked")}
constraints
    comments => blog
    blog => media
    session_redis => redis
    skin_b => !media
"""

MODEL = {
    "features": {
        "base": _feature("splent_feature_base", presence="mandatory"),
        "skin_a": _feature("splent_feature_skin_a", "mandatory", "skin", "alternative"),
        "skin_b": _feature("splent_feature_skin_b", "mandatory", "skin", "alternative"),
        "blog": _feature("splent_feature_blog"),
        "comments": _feature("splent_feature_comments"),
        "media": _feature("splent_feature_media"),
        "redis": _feature("splent_feature_redis"),
        "session_redis": _feature("splent_feature_session_redis"),
        "locked": _feature("splent_feature_locked"),
    },
    "alternative_groups": [
        {"owner": "skin", "kind": "alternative", "members": ["skin_a", "skin_b"]},
    ],
    "constraints": [
        ["comments", "blog"],
        ["blog", "media"],
        ["session_redis", "redis"],
    ],
    "uvl": UVL,
    "parameters": [
        {
            "node": "mode_fast",
            "key": "BASE_MODE",
            "feature": "base",
            "default": True,
            "says": "BASE_MODE = fast",
        },
        {
            "node": "mode_safe",
            "key": "BASE_MODE",
            "feature": "base",
            "default": False,
            "says": "BASE_MODE = safe",
        },
    ],
}

INDEX = {
    "schema": 1,
    "features": [{"short": "locked", "requires": {"features": ["ghost"]}}],
    "spls": [{"name": "demo_spl", "description": "Demo", "model": MODEL}],
}


@pytest.fixture()
def service(monkeypatch):
    svc = ConfiguratorService()
    monkeypatch.setattr(svc, "get_index", lambda: INDEX)
    return svc


@pytest.fixture()
def engine(service):
    return service.engine(INDEX["spls"][0], INDEX)


# ── evaluate: what the choices pull in and rule out ───────────────────


def test_every_product_has_the_mandatory_features(service, engine):
    result = service.evaluate(engine, ["skin_a"])
    assert result["selection_valid"] is True
    assert result["forced_on"]["base"] == {"by": [], "core": True}
    assert "base" in result["selection"]


def test_session_redis_brings_redis_and_says_why(service, engine):
    result = service.evaluate(engine, ["skin_a", "session_redis"])
    assert result["selection_valid"] is True
    assert result["forced_on"]["redis"] == {"by": ["session_redis"], "core": False}
    assert set(result["selection"]) == {"base", "skin_a", "redis", "session_redis"}


def test_requirements_are_transitive_with_the_feature_that_brings_them(service, engine):
    result = service.evaluate(engine, ["skin_a", "comments"])
    assert result["selection_valid"] is True
    assert result["forced_on"]["blog"]["by"] == ["comments"]
    assert result["forced_on"]["media"]["by"] == ["comments"]
    assert set(result["selection"]) == {"base", "skin_a", "comments", "blog", "media"}


def test_a_feature_the_choices_exclude_is_off_with_the_choice_that_excludes_it(
    service, engine
):
    result = service.evaluate(engine, ["comments"])
    # comments brings media and skin_b excludes media, so skin_b is out for
    # good; skin_a is then the only skin and comes in on its own.
    assert result["forced_off"]["skin_b"] == {
        "by": ["comments"],
        "missing": "",
        "dead": False,
    }
    assert result["forced_on"]["skin_a"]["by"] == ["comments"]


def test_the_other_member_of_an_alternative_is_not_off_since_it_can_replace(
    service, engine
):
    result = service.evaluate(engine, ["skin_a"])
    assert "skin_b" not in result["forced_off"]


def test_a_feature_whose_contract_needs_a_missing_feature_is_off(service, engine):
    result = service.evaluate(engine, [])
    assert result["forced_off"]["locked"] == {
        "by": [],
        "missing": "ghost",
        "dead": False,
    }


def test_choices_that_cannot_go_together_are_a_conflict(service, engine):
    result = service.evaluate(engine, ["skin_b", "comments"])
    assert result["selection_valid"] is False
    conflict = next(v for v in result["violations"] if v["code"] == "conflict")
    assert set(conflict["features"]) == {"skin_b", "comments"}


def test_a_group_without_its_choice_is_pending_with_the_smallest_fix(service, engine):
    result = service.evaluate(engine, [])
    assert result["selection_valid"] is False
    assert result["complete"] is False
    assert result["violations"] == []
    assert "skin" in result["groups_needed"]
    assert result["pending"] == [
        {"owner": "skin", "kind": "alternative", "members": ["skin_a", "skin_b"]}
    ]
    assert result["suggestion"] == ["skin_a"]


def test_the_parameters_a_complete_product_starts_with(service, engine):
    result = service.evaluate(engine, ["skin_a"])
    assert result["parameters"] == [{"node": "mode_fast", "says": "BASE_MODE = fast"}]


def test_unknown_feature_is_violation(service, engine):
    result = service.evaluate(engine, ["skin_a", "nope"])
    assert result["selection_valid"] is False
    codes = [v["code"] for v in result["violations"]]
    assert "unknown_feature" in codes


def test_the_page_starts_from_the_smallest_product_without_what_it_entails(engine):
    # skin_a is the smallest product's one decision; base comes with every
    # product, so the page shows it as required instead of ticked.
    assert engine.initial() == ["skin_a"]
    assert engine.completion([]) == ["base", "skin_a"]
    assert engine.completion(["comments"]) == [
        "base",
        "skin_a",
        "blog",
        "comments",
        "media",
    ]


def test_is_product_is_exactly_what_the_model_accepts(engine):
    assert engine.is_product(["base", "skin_a"]) is True
    assert engine.is_product(["base", "skin_a", "session_redis"]) is False
    assert engine.is_product(["base", "skin_a", "skin_b"]) is False


# ── validate + command generation ─────────────────────────────────────


def test_commands_are_correct_and_ordered(service):
    result = service.validate("demo_spl", ["skin_a", "comments"], "My Shop")
    assert result["selection_valid"] is True
    assert result["commands"] == [
        # The block is pasted as one piece, so it starts detached:
        # product:create refuses to run with a product selected.
        "splent product:deselect",
        # INDEX knows no DOI for demo_spl, so there is no --spl-doi.
        "splent product:create my_shop --spl demo_spl",
        "splent product:select my_shop",
        # feature:install (clone + register + env) never asks: INDEX knows no
        # released version, so every feature is cloned editable. Each one comes
        # after the selected features it requires (comments => blog => media),
        # otherwise feature:install would stop to ask for the missing one.
        "splent feature:install splent-io/splent_feature_base --editable",
        "splent feature:install splent-io/splent_feature_skin_a --editable",
        "splent feature:install splent-io/splent_feature_media --editable",
        "splent feature:install splent-io/splent_feature_blog --editable",
        "splent feature:install splent-io/splent_feature_comments --editable",
        "splent product:resolve",
        "splent product:derive --dev",
    ]


def test_the_commands_install_what_a_choice_brings(service):
    result = service.validate("demo_spl", ["skin_a", "session_redis"], "shop")
    installs = [c for c in result["commands"] if "feature:install" in c]
    assert installs.index(
        "splent feature:install splent-io/splent_feature_redis --editable"
    ) < installs.index(
        "splent feature:install splent-io/splent_feature_session_redis --editable"
    )


def test_an_incomplete_selection_generates_no_commands(service):
    result = service.validate("demo_spl", [], "shop")
    assert result["selection_valid"] is False
    assert result["commands"] == []


def test_a_conflicting_selection_generates_no_commands(service):
    result = service.validate("demo_spl", ["skin_a", "skin_b"], "shop")
    assert result["selection_valid"] is False
    assert result["commands"] == []


def test_validate_unknown_spl_returns_none(service):
    assert service.validate("ghost_spl", ["skin_a"], "shop") is None


def test_an_index_without_model_text_has_no_engine(service):
    old = {"name": "old_spl", "model": dict(MODEL, uvl=None)}
    assert service.engine(old) is None


def test_product_name_is_normalized_and_defaulted():
    normalize = ConfiguratorService.normalize_product_name
    assert normalize("My Shop 2!") == "my_shop_2"
    assert normalize("") == "my_app"
    assert normalize("   ") == "my_app"


# ── feature_tree ──────────────────────────────────────────────────────


def test_feature_tree_follows_the_model(service, engine):
    tree = service.feature_tree(engine)
    assert [f["short"] for f in tree["options"]] == [
        "base",
        "blog",
        "comments",
        "media",
        "redis",
        "session_redis",
        "locked",
    ]
    # base_mode is a parameter: the product keeps its default, no option.
    assert tree["options"][0]["options"] == [] and tree["options"][0]["choices"] == []
    (skin,) = tree["sections"]
    assert skin["name"] == "skin"
    (choice,) = skin["choices"]
    assert choice["kind"] == "alternative"
    assert [m["short"] for m in choice["members"]] == ["skin_a", "skin_b"]
    assert {m["input"] for m in choice["members"]} == {"radio"}


def test_feature_tree_marks_features_absent_from_index_as_external(service, engine):
    # The model may reference features that are not published in the index
    # (e.g. only on GitHub/PyPI): they are annotated, never dropped.
    known = {"base", "skin_a", "skin_b", "blog", "comments"}
    tree = service.feature_tree(engine, known_shorts=known)
    by_short = {f["short"]: f for f in tree["options"]}
    by_short.update(
        {m["short"]: m for m in tree["sections"][0]["choices"][0]["members"]}
    )
    assert by_short["media"]["external"] is True
    assert all(by_short[short]["external"] is False for short in known)


def test_index_feature_shorts_reads_index_features(monkeypatch):
    svc = ConfiguratorService()
    monkeypatch.setattr(
        svc,
        "get_index",
        lambda: {
            "schema": 1,
            "features": [{"short": "base"}, {"short": "blog"}, {"nope": True}],
        },
    )
    assert svc.index_feature_shorts() == {"base", "blog"}


# ── index degradation (soft marketplace dependency) ───────────────────


def test_get_index_falls_back_to_local_cache(tmp_path, monkeypatch):
    svc = ConfiguratorService()
    # marketplace feature not installed → soft dependency degrades
    monkeypatch.setattr(svc, "_index_from_marketplace", lambda: None)
    cache = tmp_path / ".splent_cache" / "marketplace" / "index.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps(INDEX))
    monkeypatch.setattr(svc, "_cache_path", lambda: cache)
    monkeypatch.delenv("SPLENT_INDEX_URL", raising=False)

    index = svc.get_index()
    assert index["spls"][0]["name"] == "demo_spl"


def test_get_index_returns_none_when_no_source_available(tmp_path, monkeypatch):
    svc = ConfiguratorService()
    monkeypatch.setattr(svc, "_index_from_marketplace", lambda: None)
    monkeypatch.setattr(svc, "_cache_path", lambda: tmp_path / "missing.json")
    monkeypatch.delenv("SPLENT_INDEX_URL", raising=False)

    assert svc.get_index() is None
    assert svc.list_spls() == []


# ── An index built without the solver ─────────────────────────────────


def test_a_line_configures_when_the_index_lists_no_parameters(service, caplog):
    from splent_io.splent_feature_configurator.engine import engine_for

    # base_mode is mandatory under base, so forcing its values off, as the
    # engine does with nodes the index does not describe, leaves no product.
    engine = engine_for(UVL, [], {})

    assert sorted(engine.relaxed) == ["mode_fast", "mode_safe"]
    assert "left to the model" in caplog.text
    result = service.evaluate(engine, ["skin_a", "session_redis"])
    assert result["selection_valid"] is True
    assert "redis" in result["selection"]


def test_a_complete_index_leaves_nothing_relaxed(engine):
    assert engine.relaxed == []


def test_a_model_with_no_product_is_still_an_error():
    from splent_io.splent_feature_configurator.engine import ModelError, engine_for

    uvl = UVL.replace(
        "    skin_b => !media\n", "    skin_b => !media\n    base => !base\n"
    )
    with pytest.raises(ModelError):
        engine_for(uvl, [], {})
