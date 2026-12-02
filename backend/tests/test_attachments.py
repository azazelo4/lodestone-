import os
import struct
import zlib

import pytest

from app.config import get_settings
from app.storage import S3Storage, get_storage

from .conftest import make_client

PNG = (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
       + struct.pack(">I", zlib.crc32(b"IHDR" + struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))))


def _user(admin, username):
    r = admin.post("/api/users", json={"username": username, "display_name": username.title(),
                                       "password": f"{username}-password-1"})
    assert r.status_code == 201, r.text
    return r.json()["id"], make_client(username, f"{username}-password-1")


@pytest.fixture
def team(admin, nurlan):
    """OPS is private: nurlan is its admin, dana a member, vera a viewer, eve an outsider."""
    assert nurlan.post("/api/projects", json={"key": "OPS", "name": "Ops", "is_private": True}).status_code == 201
    out = {"nurlan": nurlan}
    for name, role in (("dana", "member"), ("vera", "viewer"), ("eve", None)):
        uid, client = _user(admin, name)
        if role:
            r = nurlan.post("/api/projects/OPS/members", json={"user_id": uid, "role": role})
            assert r.status_code in (200, 201), r.text
        out[name] = client
    out["issue"] = nurlan.post("/api/projects/OPS/issues", json={"title": "Pump 3 leaks"}).json()["key"]
    return out


def _upload(client, key, data, name, ctype="application/octet-stream"):
    return client.post(f"/api/issues/{key}/attachments", params={"name": name}, content=data,
                       headers={"Content-Type": ctype})


def _path(att_id):
    root = get_settings().attachments_dir
    return next((os.path.join(d, f) for d, _, files in os.walk(root) for f in files if f == att_id), None)


def test_upload_list_download(team):
    dana, vera, eve, key = team["dana"], team["vera"], team["eve"], team["issue"]
    r = _upload(dana, key, PNG, "screen shot.png", "image/png")
    assert r.status_code == 201, r.text
    img = r.json()
    assert (img["name"], img["content_type"], img["size"], img["is_image"]) == ("screen shot.png", "image/png",
                                                                                 len(PNG), True)
    assert img["uploaded_by"]["username"] == "dana" and img["url"] == f"/api/attachments/{img['id']}"
    assert _path(img["id"]) and open(_path(img["id"]), "rb").read() == PNG

    doc = _upload(dana, key, "Отчёт: давление 4 бар\n".encode(), "отчёт.txt", "text/plain; charset=utf-8").json()
    assert doc["content_type"] == "text/plain" and not doc["is_image"]

    # viewers see and download, outsiders get 404 like for the issue itself
    rows = vera.get(f"/api/issues/{key}/attachments").json()
    assert [a["name"] for a in rows] == ["screen shot.png", "отчёт.txt"]
    r = vera.get(img["url"])
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert r.headers["content-disposition"].startswith("inline;")
    assert "sandbox" in r.headers["content-security-policy"] and r.headers["x-content-type-options"] == "nosniff"
    r = vera.get(doc["url"])
    assert r.headers["content-disposition"] == ("attachment; filename=\"_____.txt\"; "
                                                "filename*=UTF-8''%D0%BE%D1%82%D1%87%D1%91%D1%82.txt")
    assert r.text == "Отчёт: давление 4 бар\n"
    assert vera.get(img["url"], params={"download": True}).headers["content-disposition"].startswith("attachment;")
    assert eve.get(f"/api/issues/{key}/attachments").status_code == 404
    assert eve.get(img["url"]).status_code == 404

    # viewers and outsiders cannot upload
    assert _upload(vera, key, PNG, "x.png").status_code == 403
    assert _upload(eve, key, PNG, "x.png").status_code == 404

    act = [a for a in vera.get(f"/api/issues/{key}/activity").json() if a["field"] == "attachment"]
    assert [a["new_value"] for a in act] == ["screen shot.png", "отчёт.txt"]


def test_unsafe_names_and_types(team):
    dana, key = team["dana"], team["issue"]
    a = _upload(dana, key, b"<script>alert(1)</script>", "../../etc/passwd\x00.html", "image/png").json()
    # the name loses its path, a fake image is not an image, nothing is ever shown inline but real images
    assert a["name"] == "passwd.html" and a["content_type"] == "application/octet-stream" and not a["is_image"]
    assert dana.get(a["url"]).headers["content-disposition"].startswith("attachment;")
    svg = _upload(dana, key, b"<svg onload=alert(1)/>", "x.svg", "image/svg+xml").json()
    assert svg["content_type"] == "image/svg+xml" and not svg["is_image"]
    assert dana.get(svg["url"]).headers["content-disposition"].startswith("attachment;")
    # a real PNG sent as something else is still an image
    assert _upload(dana, key, PNG, "shot", "application/octet-stream").json()["content_type"] == "image/png"
    assert _upload(dana, key, b"", "empty.txt").status_code == 422
    assert dana.post(f"/api/issues/{key}/attachments", content=b"x").status_code == 422  # no name


def test_size_limit(team, monkeypatch):
    monkeypatch.setattr(get_settings(), "attachments_max_mb", 1)
    dana, key = team["dana"], team["issue"]
    assert _upload(dana, key, b"x" * (1024 * 1024), "ok.bin").status_code == 201
    r = _upload(dana, key, b"x" * (1024 * 1024 + 1), "big.bin")
    assert r.status_code == 413 and "1 MB" in r.json()["detail"]

    # without Content-Length (chunked) the limit holds while reading
    def chunks():
        for _ in range(3):
            yield b"y" * (512 * 1024)
    r = dana.post(f"/api/issues/{key}/attachments", params={"name": "stream.bin"}, content=chunks())
    assert r.status_code == 413
    assert len(dana.get(f"/api/issues/{key}/attachments").json()) == 1


def test_delete_rules(team):
    nurlan, dana, key = team["nurlan"], team["dana"], team["issue"]
    mine = _upload(dana, key, PNG, "mine.png").json()
    theirs = _upload(nurlan, key, PNG, "theirs.png").json()
    assert dana.delete(theirs["url"]).status_code == 403  # members delete only their own files
    assert team["vera"].delete(mine["url"]).status_code == 403
    assert dana.delete(mine["url"]).status_code == 204
    assert _path(mine["id"]) is None and dana.get(mine["url"]).status_code == 404
    assert nurlan.delete(theirs["url"]).status_code == 204  # project admin
    act = [a for a in nurlan.get(f"/api/issues/{key}/activity").json() if a["field"] == "attachment"]
    assert [(a["old_value"], a["new_value"]) for a in act] == [(None, "mine.png"), (None, "theirs.png"),
                                                               ("mine.png", None), ("theirs.png", None)]

    # deleting the issue deletes its files
    again = _upload(dana, key, PNG, "again.png").json()
    assert nurlan.delete(f"/api/issues/{key}").status_code == 204
    assert _path(again["id"]) is None and nurlan.get(again["url"]).status_code == 404


def test_s3_storage(team, monkeypatch):
    moto = pytest.importorskip("moto")
    with moto.mock_aws():
        s3 = S3Storage("lodestone", prefix="files/", region="us-east-1", access_key="k", secret_key="s")
        s3.client.create_bucket(Bucket="lodestone")
        monkeypatch.setattr(get_settings(), "attachments_storage", "s3")
        get_storage.cache_clear()
        monkeypatch.setattr("app.storage.get_storage", lambda: s3)
        monkeypatch.setattr("app.attachments.get_storage", lambda: s3)
        monkeypatch.setattr("app.routers.attachments.get_storage", lambda: s3)
        dana, key = team["dana"], team["issue"]
        a = _upload(dana, key, PNG, "s3.png").json()
        [obj] = s3.client.list_objects_v2(Bucket="lodestone")["Contents"]
        assert obj["Key"].startswith("files/") and obj["Key"].endswith(a["id"]) and obj["Size"] == len(PNG)
        assert dana.get(a["url"]).content == PNG
        assert dana.delete(a["url"]).status_code == 204
        assert s3.client.list_objects_v2(Bucket="lodestone").get("KeyCount") == 0
    get_storage.cache_clear()
