"""The web API end to end, against a small library on disk (no network)."""
import os
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from packrat import config, db, itch, stores
from packrat.app import create_app
from conftest import toml_str


def wait_idle(client, job, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        state = client.get("/api/activity").json()[job]
        if not state["running"]:
            return state
        time.sleep(0.05)
    raise AssertionError(f"{job} still running")


@pytest.fixture
def app(tmp_path, monkeypatch):
    lib = tmp_path / "lib"
    (lib / "Dice Pack").mkdir(parents=True)
    (lib / "Dice Pack" / "dice.png").write_bytes(b"\x89PNG not really")
    with zipfile.ZipFile(lib / "Forest Tiles.zip", "w") as z:
        z.writestr("Forest/tree.png", b"tree")
        z.writestr("Forest/License.txt", b"CC0")
    (tmp_path / "dl").mkdir()  # a chosen download folder must exist (it may be on a drive that's not connected)
    (tmp_path / "config.toml").write_text(
        f'[paths]\ndata_dir = {toml_str(tmp_path / "data")}\n[itch]\ndownload_dir = {toml_str(tmp_path / "dl")}\n'
        f'sync_every_hours = 0.0\n[[roots]]\npath = {toml_str(lib)}\n')
    monkeypatch.setenv("PACKRAT_SECRETS", str(tmp_path / "secrets.toml"))
    cfg = config.load(str(tmp_path / "config.toml"))
    client = TestClient(create_app(cfg), base_url="http://localhost")
    wait_idle(client, "scan")  # a new install scans on its own
    return client, cfg


def test_library_browse_and_search(app):
    client, _ = app
    facets = client.get("/api/facets").json()
    assert facets["totals"]["packs"] == 2 and facets["roots"] == [{"name": "lib", "count": 2}]
    packs = {p["name"]: p for p in client.get("/api/packs").json()}
    assert set(packs) == {"Dice Pack", "Forest Tiles"}

    forest = packs["Forest Tiles"]
    top = client.get(f"/api/packs/{forest['id']}/files").json()
    assert top["dirs"] == [{"name": "Forest", "path": "Forest", "count": 2, "archive": False}]
    inner = client.get(f"/api/packs/{forest['id']}/files", params={"dir": "Forest"}).json()
    tree = next(f for f in inner["files"] if f["name"] == "tree.png")
    assert tree["in_archive"] and client.get(tree["raw"]).content == b"tree"

    hits = client.get("/api/search", params={"q": "tree"}).json()
    assert [f["name"] for f in hits["files"]] == ["tree.png"]
    assert client.get("/api/search", params={"q": "tree nothing"}).json()["matched"] == "any word"


def test_notes_are_saved_and_searchable(app):
    client, _ = app
    dice = next(p for p in client.get("/api/packs").json() if p["name"] == "Dice Pack")
    out = client.patch(f"/api/packs/{dice['id']}", json={"tags": "Board, dice ", "rating": 9, "favorite": True}).json()
    assert out["tags"] == ["board", "dice"] and out["rating"] == 5 and out["favorite"]
    assert [p["name"] for p in client.get("/api/search", params={"q": "board"}).json()["packs"]] == ["Dice Pack"]


def test_settings_round_trip(app, tmp_path):
    client, cfg = app
    s = client.get("/api/settings").json()
    assert not s["first_run"] and [r["path"] for r in s["roots"]] == [str(tmp_path / "lib")]
    assert not s["can_reveal"]  # the test client isn't a browser on this computer (127.0.0.1)
    other = tmp_path / "more"
    other.mkdir()
    out = client.put("/api/settings", json={"roots": [{"path": str(tmp_path / "lib")}, {"path": str(other)}],
                                            "sync": {"every_hours": 6}}).json()
    assert out["rescan"] and len(out["roots"]) == 2 and cfg.sync_hours == 6
    assert client.put("/api/settings", json={"roots": [{"path": "/nope"}], "itch": {}}).status_code == 400
    wait_idle(client, "scan")


def test_purchases_download_and_cancel(app, monkeypatch):
    client, cfg = app
    c = db.connect(cfg)
    with c:
        c.execute("INSERT INTO store_items(store, store_id, key_id, title) VALUES ('itch', '1', 'k', 'Owned Pack')")
        for n in range(3):
            c.execute("INSERT INTO store_files(item_id, upload_id, filename, size) VALUES (1, ?, ?, 10)",
                      (str(n), f"part{n}.zip"))
        c.execute("INSERT INTO store_files(item_id, upload_id, filename, size) VALUES (1, 'x', 'readme.txt', 1)")
    file_ids = [r[0] for r in c.execute("SELECT id FROM store_files WHERE filename LIKE 'part%' ORDER BY id")]
    c.close()

    summary = client.get("/api/store/summary").json()
    assert summary["counts"] == {"missing": 1} and summary["pending_files"] == 3  # the readme is an extra
    item = client.get("/api/store/items").json()[0]
    assert item["status"] == "missing" and [f["extra"] for f in item["files"]] == [False, False, False, True]

    def fake_fetch(url, target, progress=None, md5=None, size_hint=None):
        for got in (0, 5, 10):
            progress(got, 10)
            time.sleep(0.15)
        open(target, "wb").write(b"x")
        return 1
    monkeypatch.setattr(itch, "download_link", lambda row, session: ("https://example.invalid/file", None))
    monkeypatch.setattr(stores, "fetch_to", fake_fetch)

    assert not client.post("/api/store/download", json={"file_ids": file_ids[:2]}).json()["queued_behind"]
    assert client.post("/api/store/download", json={"file_ids": file_ids[2:]}).json()["queued_behind"]
    time.sleep(0.6)
    assert client.get("/api/activity").json()["items"] == {"1": "running"}
    client.post("/api/downloads/cancel")
    done = wait_idle(client, "download")
    assert done["result"]["cancelled"]
    assert client.get("/api/activity").json()["items"] == {}
    assert os.listdir(os.path.join(cfg.itch_download_dir, "Owned Pack"))  # the finished file was kept


def test_failed_sync_waits_a_full_interval(app):
    client, cfg = app
    c = db.connect(cfg)
    assert db.get_kv(c, "last_sync_attempt") is None
    client.post("/api/store/sync")  # no key: fails at once
    assert "Settings" in wait_idle(client, "sync")["error"]
    assert float(db.get_kv(c, "last_sync_attempt")) > time.time() - 60  # the scheduler counts from this
    c.close()


def test_same_named_folders_get_distinct_labels(tmp_path):
    for d in ("a/assets", "b/assets"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "c.toml").write_text(f'[[roots]]\npath = {toml_str(tmp_path / "a/assets")}\n[[roots]]\npath = {toml_str(tmp_path / "b/assets")}\n')
    labels = [r.label for r in config.load(str(tmp_path / "c.toml")).roots if not r.auto]
    assert labels == ["assets", "assets (2)"]


def test_desktop_app_endpoints(app):
    client, _ = app
    assert client.get("/api/ping").json() == {"app": "packrat"}  # how a second launch finds this one
    s = client.get("/api/settings").json()
    assert not s["can_quit"] and s["start_at_login"] is None  # a server (and a remote browser) gets neither
    assert client.post("/api/quit").status_code == 403


def test_download_folder_inside_the_library(tmp_path):
    """Each purchase in the download folder is its own pack, even when that folder is inside a library folder."""
    from packrat.scanner import scan
    lib = tmp_path / "lib"
    for d in ("itch.io/Coins/coin.png", "itch.io/Swords/sword.png", "Other Pack/x.png"):
        (lib / d).parent.mkdir(parents=True, exist_ok=True)
        (lib / d).write_bytes(b"x")
    (tmp_path / "c.toml").write_text(f'[paths]\ndata_dir = {toml_str(tmp_path / "data")}\n[itch]\ndownload_dir = '
                                     f'{toml_str(lib / "itch.io")}\n[[roots]]\npath = {toml_str(lib)}\n')
    cfg = config.load(str(tmp_path / "c.toml"))
    db.init(cfg)
    scan(cfg)
    c = db.connect(cfg)
    assert sorted(r[0] for r in c.execute("SELECT name FROM packs")) == ["Coins", "Other Pack", "Swords"]


def test_removed_library_folder_packs_are_flagged_missing(app, tmp_path):
    client, cfg = app
    other = tmp_path / "other"
    (other / "Extra Pack").mkdir(parents=True)
    (other / "Extra Pack" / "e.png").write_bytes(b"x")
    roots = [{"path": str(tmp_path / "lib")}, {"path": str(other)}]
    client.put("/api/settings", json={"roots": roots, "itch": {}})
    wait_idle(client, "scan")
    assert "Extra Pack" in [p["name"] for p in client.get("/api/packs").json()]
    client.put("/api/settings", json={"roots": roots[:1], "itch": {}})
    wait_idle(client, "scan")
    assert "Extra Pack" not in [p["name"] for p in client.get("/api/packs").json()]
    assert "Extra Pack" in [p["name"] for p in client.get("/api/packs", params={"missing": True}).json()]  # kept


def _zips(folder, names):
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        with zipfile.ZipFile(folder / f"{n}.zip", "w") as z:
            z.writestr(f"{n}.png", b"x")


def test_folders_of_archives(tmp_path):
    """A folder of zips is split into packs, except a purchase's folder: that stays one pack."""
    from packrat.scanner import scan
    lib = tmp_path / "lib"
    _zips(lib / "Music", ["Calm", "Battle", "Town"])                     # separate packs
    _zips(lib / "itch.io" / "Texture Pack", ["Bricks", "Grass", "Wood"])  # one purchase
    _zips(lib / "humble" / "Mega Bundle", ["A", "B", "C"])               # inside a listed container
    (tmp_path / "c.toml").write_text(
        f"[paths]\ndata_dir = {toml_str(tmp_path / 'data')}\n[itch]\ndownload_dir = {toml_str(lib / 'itch.io')}\n"
        f"[[roots]]\npath = {toml_str(lib)}\ncontainers = ['humble']\n")
    cfg = config.load(str(tmp_path / "c.toml"))
    db.init(cfg)
    scan(cfg)
    names = sorted(r[0] for r in db.connect(cfg).execute("SELECT name FROM packs"))
    assert names == ["Battle", "Calm", "Mega Bundle", "Texture Pack", "Town"]


def test_ignored_folders(app, tmp_path):
    client, _ = app
    lib = tmp_path / "lib"
    (lib / "backup").mkdir()
    (lib / "backup" / "old.png").write_bytes(b"x")
    (lib / "Dice Pack" / "drafts").mkdir()
    (lib / "Dice Pack" / "drafts" / "draft.png").write_bytes(b"x")
    (lib / "axb").mkdir()
    (lib / "axb" / "keep.png").write_bytes(b"x")
    client.post("/api/scan")
    wait_idle(client, "scan")
    assert {"backup", "axb"} <= {p["name"] for p in client.get("/api/packs").json()}

    out = client.put("/api/settings", json={"roots": [{"path": str(lib), "ignore": ["backup", str(lib / "Dice Pack" / "drafts"), "a_b"]}], "itch": {}}).json()
    assert out["rescan"] and out["roots"][0]["ignore"] == ["Dice Pack/drafts", "a_b", "backup"]
    wait_idle(client, "scan")
    names = {p["name"] for p in client.get("/api/packs").json()}
    assert "backup" not in names and "axb" in names  # "a_b" is a name, not a pattern
    assert "backup" not in {p["name"] for p in client.get("/api/packs", params={"missing": True}).json()}  # removed
    assert not client.get("/api/search", params={"q": "draft"}).json()["files"]  # left out inside a pack too
    bad = client.put("/api/settings", json={"roots": [{"path": str(lib), "ignore": [str(tmp_path)]}], "itch": {}})
    assert bad.status_code == 400  # must be inside the library folder


def test_folder_of_packs_from_settings(app, tmp_path):
    client, _ = app
    lib = tmp_path / "lib"
    for d in ("Bundle/Castle/tiles", "Bundle/Forest/tiles"):
        (lib / d).mkdir(parents=True)
        (lib / d / "t.png").write_bytes(b"x")
    client.post("/api/scan")
    wait_idle(client, "scan")
    assert "Bundle" in {p["name"] for p in client.get("/api/packs").json()}  # one big pack at first
    out = client.put("/api/settings", json={"roots": [{"path": str(lib), "containers": [str(lib / "Bundle")]}], "itch": {}}).json()
    assert out["rescan"] and out["roots"][0]["containers"] == ["Bundle"]
    wait_idle(client, "scan")
    names = {p["name"] for p in client.get("/api/packs").json()}
    assert {"Castle", "Forest"} <= names and "Bundle" not in names


def test_raw_files_are_sandboxed(app):
    """A pack's .html/.svg opened from Packrat must not run scripts on Packrat's own address."""
    client, _ = app
    for name in ("dice.png", "tree.png"):  # a file on disk and an archive member
        f = client.get("/api/search", params={"q": name.split(".")[0]}).json()["files"][0]
        assert client.get(f["raw"]).headers["content-security-policy"] == "sandbox"


def test_rescan_keeps_file_ids(app):
    client, _ = app
    ids = lambda: sorted(f["id"] for f in client.get("/api/search", params={"q": "png"}).json()["files"])
    before = ids()
    client.post("/api/scan")
    wait_idle(client, "scan")
    assert ids() == before


def test_unreadable_pack_stays_listed(app, monkeypatch):
    client, _ = app
    from packrat import scanner

    def broken(conn, cfg, spec):
        if spec.name == "Dice Pack":
            raise OSError("network drive hiccup")
        return real(conn, cfg, spec)
    real = scanner.gather
    monkeypatch.setattr(scanner, "gather", broken)
    client.post("/api/scan")
    assert wait_idle(client, "scan")["result"]["errors"] == 1
    assert "Dice Pack" in [p["name"] for p in client.get("/api/packs").json()]


def test_pdfs_are_not_sandboxed(app, tmp_path):
    """Browser PDF viewers refuse sandboxed pages; a PDF's scripts stay inside the viewer anyway."""
    client, _ = app
    (tmp_path / "lib" / "Dice Pack" / "manual.pdf").write_bytes(b"%PDF-1.4")
    client.post("/api/scan")
    wait_idle(client, "scan")
    f = client.get("/api/search", params={"q": "manual"}).json()["files"][0]
    assert "content-security-policy" not in client.get(f["raw"]).headers
