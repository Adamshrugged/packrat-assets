"""Thumbnails of images from untrusted packs."""
import os
from types import SimpleNamespace

from PIL import Image

from packrat import thumbs


def test_decompression_bomb_gets_no_preview(tmp_path):
    bomb = tmp_path / "bomb.png"
    Image.new("1", (20000, 10000)).save(bomb)  # 200M pixels, a tiny file
    cfg = SimpleNamespace(thumb_dir=str(tmp_path / "thumbs"), sevenzip=None)
    row = {"path": str(bomb), "member": None, "size": os.path.getsize(bomb), "mtime": os.path.getmtime(bomb)}
    assert thumbs.get_thumb(cfg, row) is None
