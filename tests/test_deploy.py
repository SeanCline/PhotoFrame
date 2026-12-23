import os

from frame import config
from frame import schedule
from tools import deploy

TEMPLATE = os.path.join(deploy.ROOT, "sd", "frame.toml")


def test_template_parses_and_covers_every_setting():
    with open(TEMPLATE, encoding="utf-8") as f:
        text = f.read()
    values, problems = config.parse(text)
    assert problems == []
    # shuffle still works on older cards, but order replaces it for new ones.
    for key in set(config.SCHEMA) - {"shuffle"}:
        assert key + " =" in text, key
        assert values[key] == config.defaults()[key], key


def test_deploy_replaces_frame_folder(tmp_path):
    (tmp_path / "frame").mkdir()
    (tmp_path / "frame" / "old.py").write_text("x")
    deploy.deploy(str(tmp_path))
    present = os.listdir(tmp_path / "frame")
    assert "app.py" in present and "old.py" not in present and "__pycache__" not in present
    assert sorted(f for f in os.listdir(tmp_path) if f.endswith(".py")) == ["boot.py", "code.py", "safemode.py"]


def test_deploy_creates_sd_mount_point_and_keeps_its_files(tmp_path):
    deploy.deploy(str(tmp_path))
    (tmp_path / "sd" / "mine.txt").write_text("keep")
    deploy.deploy(str(tmp_path))
    assert (tmp_path / "sd" / "mine.txt").read_text() == "keep"


def test_deploy_writes_code_py_last_and_leaves_other_files(tmp_path):
    (tmp_path / "settings.toml").write_text("keep")
    assert deploy.deploy(str(tmp_path))[-1] == "code.py"
    assert (tmp_path / "settings.toml").read_text() == "keep"


def _rule(std):
    return lambda t: schedule.us_dst_active(t, std)


def test_host_clock_recognises_us_and_no_dst():
    for std in (-5 * 3600, -8 * 3600, -10 * 3600):
        assert deploy.host_clock(std, _rule(std), 2027) == "us"
    assert deploy.host_clock(-7 * 3600, lambda t: False, 2027) == "none"  # Arizona


def test_host_clock_rejects_other_rules():
    # Central Europe: last Sunday in March to last Sunday in October, 01:00 UTC.
    def eu(t):
        y = 2027
        start = schedule.days_from_civil(y, 3, 28) * 86400 + 3600
        end = schedule.days_from_civil(y, 10, 31) * 86400 + 3600
        return start <= t < end
    assert deploy.host_clock(3600, eu, 2027) is None


def test_sd_settings_take_the_host_clock(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "host_clock", lambda std, isdst, year: "none")
    monkeypatch.setattr(deploy.time, "timezone", -int(5.5 * 3600))  # India
    msg = deploy.deploy_sd(str(tmp_path))
    values, problems = config.parse((tmp_path / "frame.toml").read_text(encoding="utf-8"))
    assert problems == [] and values["utc_offset_hours"] == 5.5 and values["dst"] == "none"
    assert "5.5" in msg
    assert "kept" in deploy.deploy_sd(str(tmp_path))
