from flask import (
    abort,
    current_app,
    jsonify,
    make_response,
    render_template,
    request,
    url_for,
)
from flask_babel import get_locale
from flask_babel import gettext as _

from splent_io.splent_feature_configurator import configurator_bp
from splent_framework.services.service_locator import service_proxy

configurator_service = service_proxy("ConfiguratorService")


def _names(names) -> str:
    return ", ".join(names or [])


def _violation_message(violation: dict) -> str:
    """Translate a structured violation into a human-readable message."""
    code = violation.get("code")
    if code == "unknown_feature":
        return _(
            "Feature '%(feature)s' does not exist in this SPL",
            feature=violation.get("feature"),
        )
    if code == "conflict":
        return _(
            "%(features)s cannot go together in one product",
            features=_names(violation.get("features")),
        )
    return str(code)


def _forced_on_message(reason: dict) -> str:
    if reason.get("by"):
        return _("Required by %(features)s", features=_names(reason["by"]))
    return _("Every product of this line has it")


def _forced_off_message(reason: dict) -> str:
    if reason.get("missing"):
        return _(
            "Needs %(feature)s, which this line does not have",
            feature=reason["missing"],
        )
    if reason.get("by"):
        return _("Not compatible with %(features)s", features=_names(reason["by"]))
    return _("No product of this line can have it")


def _pending_message(group: dict) -> str:
    if group.get("kind") == "alternative":
        return _("Choose one in %(group)s", group=group.get("owner"))
    return _("Choose at least one in %(group)s", group=group.get("owner"))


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
    index = configurator_service.get_index()
    spl = configurator_service.get_spl(spl_name)
    engine = configurator_service.engine(spl, index)
    if engine is None:
        abort(404)
    # Model features absent from the index render marked as "external";
    # the others carry their description, released version and, when the
    # product installs the marketplace, a link to their page there.
    known = configurator_service.index_feature_shorts()
    tree = configurator_service.feature_tree(
        engine,
        catalog=configurator_service.feature_catalog(index),
        known_shorts=known,
    )
    _link_features(tree, known)
    return render_template(
        "configurator/configure.html",
        spl=spl,
        tree=tree,
        initial=configurator_service.initial_selection(engine),
    )


def _link_features(node: dict, known: set[str]) -> None:
    """Point each published feature at its marketplace page.

    SOFT dependency on the marketplace feature: the endpoint is looked up at
    runtime, never imported, and a product without it simply has no links.
    """
    has_page = "marketplace.detail" in current_app.view_functions
    stack = [node]
    while stack:
        current = stack.pop()
        features = current["options"] + [
            member for group in current["choices"] for member in group["members"]
        ]
        for feature in features:
            feature["url"] = (
                url_for("marketplace.detail", short=feature["short"])
                if has_page and feature["short"] in known
                else None
            )
        stack.extend(features)
        stack.extend(current["sections"])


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
    for reason in result["forced_on"].values():
        reason["message"] = _forced_on_message(reason)
    for reason in result["forced_off"].values():
        reason["message"] = _forced_off_message(reason)
    for group in result["pending"]:
        group["message"] = _pending_message(group)
    result["product_name_message"] = _product_name_message(result, product_name)
    return jsonify(result)


@configurator_bp.route("/configurator/<spl_name>/download", methods=["GET"])
def download(spl_name):
    """The configured product as a zip. The address holds the selection, so
    nothing is stored and the same address gives the same product."""
    if configurator_service.engine(configurator_service.get_spl(spl_name)) is None:
        abort(404)
    found = configurator_service.download(
        spl_name,
        [name for name in request.args.get("selected", "").split(",") if name],
        request.args.get("name", ""),
        str(get_locale() or "en").split("_")[0],
    )
    if found is None:
        return _bad_request(_("These features do not make a complete product"))
    name, data = found
    response = make_response(data)
    response.headers["Content-Type"] = "application/zip"
    response.headers["Content-Disposition"] = f'attachment; filename="{name}.zip"'
    response.headers["Cache-Control"] = "no-store"
    return response
