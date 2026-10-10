from flask import abort, current_app, jsonify, render_template, request, url_for
from flask_babel import gettext as _

from splent_io.splent_feature_configurator import configurator_bp
from splent_framework.services.service_locator import service_proxy

configurator_service = service_proxy("ConfiguratorService")


def _violation_message(violation: dict) -> str:
    """Translate a structured violation into a human-readable message."""
    code = violation.get("code")
    features = ", ".join(violation.get("features", []))
    if code == "unknown_feature":
        return _(
            "Feature '%(feature)s' does not exist in this SPL",
            feature=violation.get("feature"),
        )
    if code == "unknown_constraint_target":
        return _(
            "'%(required_by)s' requires '%(feature)s', which is not in this SPL model",
            required_by=violation.get("required_by"),
            feature=violation.get("feature"),
        )
    if code == "group_conflict":
        return _(
            "Group '%(group)s' is exclusive: choose only one of %(features)s",
            group=violation.get("group"),
            features=features,
        )
    if code == "group_required":
        return _(
            "Group '%(group)s' needs a choice: select one of %(features)s",
            group=violation.get("group"),
            features=features,
        )
    return str(code)


def _product_name_message(result: dict, typed: str = "") -> str | None:
    """What to tell the user when the commands use another name than typed."""
    if not result.get("product_name_changed"):
        return None
    if not typed.strip():
        return _(
            "Without a product name, the commands use %(name)s.",
            name=result.get("product_name"),
        )
    return _(
        "Product names take lowercase letters, digits and underscores, "
        "so the commands use %(name)s.",
        name=result.get("product_name"),
    )


@configurator_bp.route("/configurator", methods=["GET"])
def index():
    spls = configurator_service.list_spls()
    return render_template("configurator/index.html", spls=spls)


@configurator_bp.route("/configurator/<spl_name>", methods=["GET"])
def configure(spl_name):
    spl = configurator_service.get_spl(spl_name)
    model = (spl or {}).get("model") or {}
    if not model.get("features"):
        abort(404)
    # Model features absent from the index render marked as "external";
    # the others carry their description, released version and, when the
    # product installs the marketplace, a link to their page there.
    index = configurator_service.get_index()
    known = configurator_service.index_feature_shorts()
    tree = configurator_service.feature_tree(
        model,
        known_shorts=known,
        catalog=configurator_service.feature_catalog(index),
    )
    _link_features(tree, known)
    return render_template("configurator/configure.html", spl=spl, tree=tree)


def _link_features(tree: dict, known: set[str]) -> None:
    """Point each published feature at its marketplace page.

    SOFT dependency on the marketplace feature: the endpoint is looked up at
    runtime, never imported, and a product without it simply has no links.
    """
    has_page = "marketplace.detail" in current_app.view_functions
    members = [m for group in tree["groups"] for m in group["members"]]
    for feature in tree["mandatory"] + tree["optional"] + members:
        feature["url"] = (
            url_for("marketplace.detail", short=feature["short"])
            if has_page and feature["short"] in known
            else None
        )


def _bad_request(message):
    return jsonify({"error": message}), 400


@configurator_bp.route("/configurator/<spl_name>/validate", methods=["POST"])
def validate_selection(spl_name):
    # Public anonymous endpoint: malformed JSON must yield a clean 400,
    # never a 500 with a stacktrace.
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _bad_request(_("Request body must be a JSON object"))
    selected = payload.get("selected") or []
    if not isinstance(selected, list) or not all(
        isinstance(short, str) for short in selected
    ):
        return _bad_request(_("'selected' must be a list of feature names"))
    product_name = payload.get("product_name") or ""
    if not isinstance(product_name, str):
        return _bad_request(_("'product_name' must be a string"))
    result = configurator_service.validate(spl_name, selected, product_name)
    if result is None:
        abort(404)
    for violation in result["violations"]:
        violation["message"] = _violation_message(violation)
    result["product_name_message"] = _product_name_message(result, product_name)
    return jsonify(result)
