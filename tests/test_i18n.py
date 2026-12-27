from app.i18n import EXPORT_FORMATS, TRANSLATIONS
from tests.conftest import login_as


def test_catalog_parity_and_export_formats():
    en, sw = TRANSLATIONS["en"], TRANSLATIONS["sw"]
    assert set(en) == set(sw)
    for _, key in EXPORT_FORMATS:
        assert key in en and key in sw


def test_language_switch_and_safe_next(client):
    r = client.get("/language/sw?next=/auth/login")
    assert r.status_code == 302 and r.headers["Location"] == "/auth/login"
    html = client.get("/auth/login").get_data(as_text=True)
    assert '<html lang="sw"' in html
    assert "Huduma za Kitaalamu, Kwa Urahisi" in html
    assert "Alto Portal" in html and "EN" in html and "SW" in html

    r = client.get("/language/en?next=//evil.com")
    assert r.status_code == 302 and r.headers["Location"].endswith("/auth/login")


def test_swahili_pages_render(client, data):
    client.get("/language/sw?next=/portal/dashboard")
    login_as(client, data["client"])
    for path in ("/portal/dashboard", "/portal/requests/new", "/auth/change-password"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert '<html lang="sw"' in r.get_data(as_text=True)
    html = client.get("/portal/requests/new").get_data(as_text=True)
    assert "PNG (Wazi)" in html and 'value="PNG (Transparent)"' in html

    login_as(client, data["admin"])
    for path in ("/staff/queue", "/staff/audit", "/staff/users", "/staff/services"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert '<html lang="sw"' in r.get_data(as_text=True)
