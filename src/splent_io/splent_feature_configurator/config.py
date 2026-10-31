"""
configurator feature configuration.

[tool.splent.config_schema] in pyproject.toml declares SPLENT_INDEX_URL, the
last source of the marketplace index, and the framework resolves it into
app.config, typed, right after inject_config: the default, the product's
[tool.splent.config], then the environment.
"""


def inject_config(app):
    """Nothing to derive: the framework resolves every declared key."""
