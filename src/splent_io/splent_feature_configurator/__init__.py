from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.nav.nav_registry import register_nav_item
from splent_framework.services.service_locator import register_service

from splent_io.splent_feature_configurator.services import ConfiguratorService

configurator_bp = create_blueprint(__name__)


def init_feature(app):
    register_service(app, "ConfiguratorService", ConfiguratorService)
    # Public storefront navigation entry (composed per-derivation by the theme).
    register_nav_item(
        key="configurator", label="Configurator", href="/configurator", order=30
    )
    _exempt_validation_from_csrf(app)


def _exempt_validation_from_csrf(app):
    """The page posts the selection as JSON without a CSRF token, and the
    validation changes nothing: it only says what the selection means and
    which commands build it."""
    csrf = app.extensions.get("splent_csrf")
    if csrf is None:
        return
    from splent_io.splent_feature_configurator.routes import validate_selection

    csrf.exempt(validate_selection)


def inject_context_vars(app):
    return {}
