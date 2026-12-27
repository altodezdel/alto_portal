import io

from app.extensions import db
from app.models import RequestFile
from tests.conftest import login_as, make_request


def _upload(client, request_id, kind="intake", filename="sample.txt", next_url=None):
    data = {
        "kind": kind,
        "file": (io.BytesIO(b"sample content"), filename),
    }
    if next_url is not None:
        data["next"] = next_url
    return client.post(
        f"/files/upload/{request_id}",
        data=data,
        content_type="multipart/form-data",
    )


def test_client_intake_upload_and_download(client, data):
    login_as(client, data["client"])
    req = make_request(data["client"], data["alto"])
    r = _upload(client, req.id)
    assert r.status_code == 302
    rec = RequestFile.query.filter_by(request_id=req.id).first()
    assert rec is not None and rec.kind == "intake"

    r = client.get(f"/files/download/{rec.id}")
    assert r.status_code == 200 and r.data == b"sample content"

    login_as(client, data["staff"])
    assert client.get(f"/files/download/{rec.id}").status_code == 200


def test_deliverable_upload_requires_staff(client, data):
    login_as(client, data["client"])
    req = make_request(data["client"], data["alto"])
    assert _upload(client, req.id, kind="deliverable").status_code == 403

    login_as(client, data["staff"])
    assert _upload(client, req.id, kind="deliverable", filename="final.txt").status_code == 302
    assert RequestFile.query.filter_by(request_id=req.id, kind="deliverable").count() == 1


def test_upload_blocked_on_cancelled_or_hidden_request(client, data):
    login_as(client, data["client"])
    cancelled = make_request(data["client"], data["alto"], "cancelled", "ALT-CANCELLED")
    assert _upload(client, cancelled.id).status_code == 404

    login_as(client, data["staff"])
    hidden = make_request(data["client"], data["alto"], "pending", "ALT-HIDDEN")
    assert client.post(f"/staff/requests/{hidden.id}/delete").status_code == 302
    assert _upload(client, hidden.id, kind="deliverable").status_code == 404


def test_upload_next_redirect_is_safe(client, data):
    login_as(client, data["client"])
    req = make_request(data["client"], data["alto"])
    r = _upload(client, req.id, next_url="//evil.com")
    assert r.status_code == 302 and r.headers["Location"].endswith("/portal/dashboard")

    r = _upload(client, req.id, next_url="/portal/dashboard")
    assert r.status_code == 302 and r.headers["Location"] == "/portal/dashboard"


def test_unsupported_extension_rejected(client, data):
    login_as(client, data["client"])
    req = make_request(data["client"], data["alto"])
    r = _upload(client, req.id, filename="malware.exe")
    assert r.status_code == 302
    assert RequestFile.query.filter_by(request_id=req.id).count() == 0
