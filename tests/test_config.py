import os

import pytest

from frame import config

TEMPLATE = os.path.join(os.path.dirname(__file__), "..", "sd", "frame.toml")

FULL = '''
# Frame settings
wifi_ssid = "Home Net"
wifi_password = "s3cret pass"
seconds_per_photo = 1_200
brightness = 0.5                # comment
ntp_server = "time.example.org"
utc_offset_hours = 5.5
dst = "none"
orientation = "portrait"
portrait_mode = "fill"
shuffle = false
display_on = "06:30"
display_off = "23:15"
web_password = 'pw'
panel = "v2"
'''


def test_defaults_match_brief():
    v = config.defaults()
    assert v["seconds_per_photo"] == 60
    assert v["brightness"] == 0.8
    assert v["utc_offset_hours"] == -5.0
    assert v["display_on"] == 7 * 60 and v["display_off"] == 22 * 60
    assert v["web_password"] == "" and v["shuffle"] is True and v["panel"] == "auto"


def test_full_file():
    v, problems = config.parse(FULL)
    assert problems == []
    assert v["wifi_ssid"] == "Home Net"
    assert v["seconds_per_photo"] == 1200
    assert v["brightness"] == 0.5
    assert v["utc_offset_hours"] == 5.5
    assert v["orientation"] == "portrait" and v["portrait_mode"] == "fill"
    assert v["shuffle"] is False
    assert v["display_on"] == 390 and v["display_off"] == 1395
    assert v["web_password"] == "pw" and v["panel"] == "v2"


def test_empty_file_gives_defaults():
    assert config.parse("") == (config.defaults(), [])


def test_bom_and_crlf():
    v, problems = config.parse('﻿panel = "v2"\r\nshuffle = false\r\n')
    assert problems == [] and v["panel"] == "v2" and v["shuffle"] is False


def test_string_escapes_and_hash_inside_string():
    v, problems = config.parse(r'web_password = "a\"b#c\\d" # trailing')
    assert problems == [] and v["web_password"] == 'a"b#c\\d'


def test_int_accepted_for_float_key():
    v, _ = config.parse("brightness = 1")
    assert v["brightness"] == 1.0 and isinstance(v["brightness"], float)


@pytest.mark.parametrize("line,key", [
    ("seconds_per_photo = 5", "seconds_per_photo"),
    ("seconds_per_photo = 60.0", "seconds_per_photo"),
    ("seconds_per_photo = true", "seconds_per_photo"),
    ('seconds_per_photo = "60"', "seconds_per_photo"),
    ("brightness = 1.5", "brightness"),
    ("brightness = nan", "brightness"),
    ("brightness = inf", "brightness"),
    ("utc_offset_hours = 15", "utc_offset_hours"),
    ('dst = "eu"', "dst"),
    ("dst = us", "dst"),
    ('orientation = "sideways"', "orientation"),
    ("shuffle = yes", "shuffle"),
    ('display_on = "7:00"', "display_on"),
    ('display_on = "24:00"', "display_on"),
    ('display_off = "12:60"', "display_off"),
    ('panel = "v3"', "panel"),
    ('wifi_ssid = "' + "x" * 33 + '"', "wifi_ssid"),
    ('web_password = "unterminated', "web_password"),
    ('web_password = "bad \\q escape"', "web_password"),
    ('web_password = "x" extra', "web_password"),
    ("seconds_per_photo = 1__0x", "seconds_per_photo"),
    ("seconds_per_photo =", "seconds_per_photo"),
])
def test_invalid_value_falls_back_with_problem(line, key):
    v, problems = config.parse(line)
    assert v[key] == config.defaults()[key]
    assert len(problems) == 1 and key in problems[0] and "default" in problems[0]


def test_bad_lines_do_not_affect_good_ones():
    v, problems = config.parse('garbage line\n[table]\nshuffle = false\nfoo = 1\n9 x = 2\n')
    assert v["shuffle"] is False
    assert len(problems) == 4
    assert any("unknown key foo" in p for p in problems)


def test_duplicate_key_uses_later_and_warns():
    v, problems = config.parse("seconds_per_photo = 20\nseconds_per_photo = 30\n")
    assert v["seconds_per_photo"] == 30 and "already set" in problems[0]


def test_secrets_never_in_problems():
    secret = "hunter2-very-secret"
    text = ('wifi_password = "%s" junk\nweb_password = %s\nwifi_password = "%s"\n'
            % (secret, secret, secret))
    _, problems = config.parse(text)
    assert problems and not any(secret in p for p in problems)


def test_load_missing_file(tmp_path):
    cfg, problems = config.load(str(tmp_path / "frame.toml"))
    assert cfg.seconds_per_photo == 60 and "not found" in problems[0]


def test_load_reads_file(tmp_path):
    p = tmp_path / "frame.toml"
    p.write_text('seconds_per_photo = 15\nportrait_mode = "fill"\n', encoding="utf-8")
    cfg, problems = config.load(str(p))
    assert problems == [] and cfg.seconds_per_photo == 15 and cfg.portrait_mode == "fill"


def test_load_binary_garbage(tmp_path):
    p = tmp_path / "frame.toml"
    p.write_bytes(bytes(range(256)) * 4)
    cfg, problems = config.load(str(p))
    assert cfg.panel == "auto" and problems


def test_load_oversized_file(tmp_path):
    p = tmp_path / "frame.toml"
    p.write_text("shuffle = false\n" + "#" * 40000 + "\n", encoding="utf-8")
    cfg, problems = config.load(str(p))
    assert cfg.shuffle is False and "larger than" in problems[0]


@pytest.mark.parametrize("text,order", [
    ("", "random"), ('order = "date"', "date"), ("shuffle = false", "name"),
    ("shuffle = true", "random"), ('order = "date"\nshuffle = false', "date"),
    ('shuffle = true\norder = "name"', "name"),
])
def test_order_and_older_shuffle(text, order):
    v, problems = config.parse(text)
    assert v["order"] == order and problems == []


def test_template_has_every_setting_at_its_default():
    with open(TEMPLATE, encoding="utf-8") as f:
        text = f.read()
    values, problems = config.parse(text)
    assert problems == [] and values == config.defaults()
    # shuffle still works on older cards, but order replaces it for new ones.
    for key in set(config.SCHEMA) - {"shuffle"}:
        assert key + " =" in text, key


@pytest.mark.parametrize("text,servers", [
    ('"a.example"', ["a.example"]),
    ('["a.example", \'b.example\']  # two', ["a.example", "b.example"]),
    ('["a.example",]', ["a.example"]),
    ('["a]b", "c#d"]', ["a]b", "c#d"]),
    ("[]", []),
])
def test_ntp_server_takes_one_or_a_list(text, servers):
    v, problems = config.parse("ntp_server = " + text)
    assert problems == [] and v["ntp_server"] == servers


@pytest.mark.parametrize("text", [
    '["a.example"', "[", '["a.example" "b.example"]', "[1, 2]", "[a.example]", '["a"] junk',
    '["a", , "b"]', '["a" # ]', '["a", "b", "c", "d", "e", "f"]', '["unterminated]', "5",
])
def test_bad_ntp_lists_fall_back(text):
    v, problems = config.parse("ntp_server = " + text + "\nbrightness = 0.5")
    assert v["ntp_server"] == ["pool.ntp.org"] and len(problems) == 1 and v["brightness"] == 0.5


def test_lists_are_refused_where_a_string_is_expected():
    v, problems = config.parse('wifi_ssid = ["a"]\npanel = ["v1"]')
    assert v["wifi_ssid"] == "" and v["panel"] == "auto" and len(problems) == 2
