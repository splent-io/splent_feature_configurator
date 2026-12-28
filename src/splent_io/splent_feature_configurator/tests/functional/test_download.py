"""The download of a configured product, over HTTP."""

import io
import zipfile

import pytest

from splent_io.splent_feature_configurator.tests.functional.test_routes import (  # noqa: F401
    configurator_client,
)

URL = "/configurator/demo_spl/download"


def _zip(response):
    assert response.status_code == 200, response.data[:200]
    return zipfile.ZipFile(io.BytesIO(response.data))


def test_a_complete_product_is_downloaded(configurator_client):  # noqa: F811
    response = configurator_client.get(f"{URL}?name=shop&selected=skin_a,blog")
    assert response.headers["Content-Type"] == "application/zip"
    assert 'filename="shop.zip"' in response.headers["Content-Disposition"]
    setup = _zip(response).read("shop/setup/setup.sh").decode()
    # What the choices pull in is there too, as in the commands of the page.
    for package in ("base", "skin_a", "blog"):
        assert f"splent-io/splent_feature_{package} " in setup
    assert "splent_feature_skin_b" not in setup


def test_it_has_the_name_the_commands_use(configurator_client):  # noqa: F811
    response = configurator_client.get(
        URL, query_string={"name": 'My "Shop"/..', "selected": "skin_a"}
    )
    assert "shop" in response.headers["Content-Disposition"]
    assert ".." not in response.headers["Content-Disposition"]
    assert _zip(response).namelist()[0].startswith("my_shop/")


def test_the_instructions_follow_the_language_of_the_page(
    configurator_client,  # noqa: F811
):
    response = configurator_client.get(
        f"{URL}?name=shop&selected=skin_a", headers={"Accept-Language": "es"}
    )
    names = _zip(response).namelist()
    assert ("shop/LEEME.txt" in names) != ("shop/README.txt" in names)


@pytest.mark.parametrize(
    "query", ["", "?selected=skin_a,skin_b", "?selected=skin_a,nothing", "?selected=,"]
)
def test_what_is_not_a_complete_product_is_refused(
    configurator_client,  # noqa: F811
    query,
):
    response = configurator_client.get(URL + query)
    assert response.status_code == 400
    assert "error" in response.get_json()


@pytest.mark.parametrize("line", ["nothing", "no_model_spl"])
def test_an_unknown_line_is_404(configurator_client, line):  # noqa: F811
    assert configurator_client.get(f"/configurator/{line}/download").status_code == 404


def test_the_page_offers_it(configurator_client):  # noqa: F811
    page = configurator_client.get("/configurator/demo_spl").get_data(as_text=True)
    assert 'data-url="/configurator/demo_spl/download"' in page
    assert page.count('id="cfg-download"') == 1
