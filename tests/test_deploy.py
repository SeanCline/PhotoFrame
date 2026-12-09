import os

from frame import config
from tools import deploy


def test_template_parses_and_covers_every_setting():
    values, problems = config.parse(deploy.TOML_TEMPLATE)
    assert problems == []
    for key in config.SCHEMA:
        assert key in deploy.TOML_TEMPLATE, key


def test_deploy_copies_and_removes_stale(tmp_path):
    cp = tmp_path / "cp"
    (cp / "frame").mkdir(parents=True)
    (cp / "frame" / "old.py").write_text("x")
    (cp / "frame" / "app.mpy").write_bytes(b"stale")
    files = deploy.copy_tree(os.path.join(deploy.ROOT, "frame"), str(cp / "frame"), None)
    present = sorted(os.listdir(cp / "frame"))
    assert present == files and "app.py" in present
    assert "old.py" not in present and "app.mpy" not in present
