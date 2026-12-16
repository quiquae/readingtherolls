"""The squares and cards AALT's photographers used, read from synthetic images
(web/aalt/markers.py). No AALT image is committed; these are drawn here."""
import hashlib
import io

from PIL import Image, ImageDraw

from web.aalt.markers import (CardLabel, card_colour, load_card_table, read_card,
                              square_colour, square_counts)


def img(square=None, strip=None, dots=0, size=(37, 50), fill=(205, 190, 160)):
    im = Image.new("RGB", size, fill)
    d = ImageDraw.Draw(im)
    if square:
        d.rectangle([4, 38, 11, 45], fill=square)          # 64 px, as on AALT
    if strip:
        d.rectangle([33, 0, 36, 49], fill=strip)           # the yellow ticket
    for i in range(dots):
        im.putpixel((2 + 3 * i, 2), (0, 60, 220))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def test_blue_square():
    assert square_colour(*square_counts(img(square=(20, 60, 200)))) == "blue"


def test_red_square():
    assert square_colour(*square_counts(img(square=(220, 20, 40)))) == "red"


def test_noise_is_not_a_square():
    assert square_colour(*square_counts(img(dots=6))) is None


def test_yellow_ticket_is_not_a_square():
    assert square_colour(*square_counts(img(strip=(230, 220, 40)))) is None


def test_a_card_is_mostly_one_colour():
    assert card_colour(img(fill=(60, 60, 200))) == "blue"
    assert card_colour(img(fill=(220, 20, 50))) == "red"
    assert card_colour(img(square=(20, 60, 200))) is None    # a photo with a square


def test_known_card_by_fingerprint():
    data = b"card bytes"
    table = {(len(data), hashlib.sha1(data).hexdigest()): CardLabel.of("50", "red")}
    assert read_card(data, table).number == 50


def test_unknown_card():
    assert read_card(b"never seen", table={}) is None


def test_the_shipped_table():
    labels = list(load_card_table().values())
    assert len(labels) >= 23
    rex = [c for c in labels if c.section == "Rex"]
    assert len(rex) == 2 and all(c.number is None for c in rex)    # "REX" and "Rex"
    assert {c.number for c in labels if c.number} >= {10, 20, 40, 50, 60, 100, 200}
