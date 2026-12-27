from tests.conftest import login_as


def test_error_pages(client, data):
    r = client.get("/does-not-exist")
    assert r.status_code == 404 and "Page not found" in r.get_data(as_text=True)

    login_as(client, data["client"])
    assert client.get("/staff/audit").status_code == 403
    r = client.get("/staff/audit")
    assert "Access denied" in r.get_data(as_text=True)


def test_favicon_and_health(client):
    r = client.get("/favicon.ico")
    assert r.status_code == 302 and r.headers["Location"].endswith("/static/favicon.svg")
    assert client.get("/static/favicon.svg").status_code == 200
    assert client.get("/").status_code == 302
