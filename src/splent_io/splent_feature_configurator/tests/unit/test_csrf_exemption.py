"""The configurator's validation answers anonymous visitors.

Its page posts the selection as JSON from the browser without a CSRF token,
so on a product with CSRF protection (all of them) every validation met a 400
and the page said "Could not validate the selection". Validation changes
nothing, it computes what the selection means and the commands that build it,
so the endpoint is exempt.
"""

from types import SimpleNamespace

from splent_io.splent_feature_configurator import _exempt_validation_from_csrf


class _RecordingCsrf:
    def __init__(self):
        self.exempted = []

    def exempt(self, view):
        self.exempted.append(view.__name__)
        return view


def test_the_validation_endpoint_is_exempt():
    csrf = _RecordingCsrf()
    _exempt_validation_from_csrf(SimpleNamespace(extensions={"splent_csrf": csrf}))
    assert csrf.exempted == ["validate_selection"]


def test_nothing_happens_when_csrf_is_off():
    _exempt_validation_from_csrf(SimpleNamespace(extensions={}))
