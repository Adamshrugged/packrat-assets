"""copy_to_project never writes outside the destination."""
from packrat import mcp_server


def test_member_cannot_escape_into_a_sibling_folder(tmp_path, monkeypatch):
    dest = tmp_path / "assets"
    files = [{"id": 1, "rel": "../assets2/evil.gd", "name": "evil.gd", "ext": ".gd", "pack_id": 7, "in_archive": True},
             {"id": 2, "rel": "ok.png", "name": "ok.png", "ext": ".png", "pack_id": 7, "in_archive": True}]

    def fake_get(path, params=None, raw=False):
        if raw:
            return b"data"
        if path.endswith("/files"):
            return {"files": files, "total": len(files)}
        return {"name": "Pack", "license": "", "store": []}
    monkeypatch.setattr(mcp_server, "_get", fake_get)
    fn = getattr(mcp_server.copy_to_project, "fn", mcp_server.copy_to_project)
    fn(str(dest), pack_id=7)
    assert (dest / "ok.png").exists()
    assert not (tmp_path / "assets2").exists()
