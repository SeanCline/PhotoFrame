import random

import pytest

from frame import library as lib


@pytest.mark.parametrize("name,ok", [
    ("PXL_20261208_123456789.jpg", True),
    ("PXL_20261208_123456789.MP.COVER.JPEG", True),
    ("a-b_c.1.jpeg", True),
    ("x" * 96 + ".jpg", True),
    ("x" * 97 + ".jpg", False),
    ("", False),
    (".hidden.jpg", False),
    ("../etc.jpg", False),
    ("a..b.jpg", False),
    ("dir/a.jpg", False),
    ("dir\\a.jpg", False),
    ("C:a.jpg", False),
    ("with space.jpg", False),
    ("photo.png", False),
    ("photo.jpg.exe", False),
    ("nul\x00.jpg", False),
    ("café.jpg", False),
    ("frame.toml", False),
])
def test_upload_names(name, ok):
    assert lib.is_valid_upload_name(name) is ok


def test_listing_filters_and_sorts():
    names = ["b.JPG", "a.jpeg", "._a.jpg", ".tmp", "notes.txt", "IMG 01.jpg", "c.heic"]
    assert lib.list_photos(names) == ["IMG 01.jpg", "a.jpeg", "b.JPG"]


def names(n):
    return ["p%03d.jpg" % i for i in range(n)]


def take(pl, n):
    return [pl.next() for _ in range(n)]


def test_empty_playlist():
    pl = lib.Playlist([], rng=random.Random(1))
    assert pl.next() is None and len(pl) == 0


def test_sequential_order_wraps():
    pl = lib.Playlist(["c.jpg", "a.jpg", "b.jpg"], shuffle=False)
    assert take(pl, 5) == ["a.jpg", "b.jpg", "c.jpg", "a.jpg", "b.jpg"]


def test_shuffle_plays_each_once_per_pass():
    pl = lib.Playlist(names(50), rng=random.Random(7))
    for _ in range(4):
        assert sorted(take(pl, 50)) == names(50)


def test_shuffle_no_repeat_across_pass_boundary():
    for seed in range(200):
        pl = lib.Playlist(names(3), rng=random.Random(seed))
        seq = take(pl, 30)
        assert all(a != b for a, b in zip(seq, seq[1:]))


def test_single_photo_repeats():
    pl = lib.Playlist(["only.jpg"], rng=random.Random(0))
    assert take(pl, 3) == ["only.jpg"] * 3


def test_update_adds_into_current_pass_and_drops_deleted():
    pl = lib.Playlist(names(10), rng=random.Random(3))
    first = take(pl, 4)
    deleted = [n for n in names(10) if n not in first][:2]
    new = [n for n in names(10) if n not in deleted] + ["new1.jpg", "new2.jpg"]
    pl.update(new)
    rest = take(pl, len(new) - 4)
    assert set(rest) == set(new) - set(first)
    assert not set(rest) & set(deleted)


def test_update_sequential_resumes_after_last():
    pl = lib.Playlist(["a.jpg", "c.jpg", "e.jpg"], shuffle=False)
    assert take(pl, 2) == ["a.jpg", "c.jpg"]
    pl.update(["a.jpg", "b.jpg", "d.jpg", "e.jpg"])
    assert take(pl, 3) == ["d.jpg", "e.jpg", "a.jpg"]


def test_update_to_empty_then_refill():
    pl = lib.Playlist(names(3), rng=random.Random(0))
    pl.next()
    pl.update([])
    assert pl.next() is None
    pl.update(["z.jpg"])
    assert pl.next() == "z.jpg"


def test_date_order_and_resume_after_delete():
    dates = {"a.jpg": "3", "b.jpg": "1", "c.jpg": "2", "d.jpg": "2"}
    pl = lib.Playlist(list(dates), shuffle=False, key=lambda n: dates.get(n, ""))
    assert take(pl, 5) == ["b.jpg", "c.jpg", "d.jpg", "a.jpg", "b.jpg"]
    assert take(pl, 1) == ["c.jpg"]
    del dates["c.jpg"]  # the photo on screen is deleted
    dates["e.jpg"] = "15"
    pl.update(list(dates))
    assert take(pl, 3) == ["d.jpg", "a.jpg", "b.jpg"]
