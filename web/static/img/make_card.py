"""Draw the social preview card (og:image) shipped at social-card.png.

Run when the wording or the palette changes:
    python3 web/static/img/make_card.py

The card is deliberately plain: the site's parchment and ink, the name, one
line saying what the corpus is, and no figures, because a number baked into
an image goes stale the moment the corpus grows and cannot be re-derived the
way the pages are.
"""
import pathlib

from PIL import Image, ImageDraw, ImageFont

W, H = 1200, 630
INK, PARCHMENT, GOLD = (28, 26, 23), (243, 237, 225), (201, 162, 39)
FONTS = "/System/Library/Fonts/Supplemental/"
HERE = pathlib.Path(__file__).parent


def font(name: str, size: int):
    return ImageFont.truetype(FONTS + name, size)


def main() -> None:
    img = Image.new("RGB", (W, H), PARCHMENT)
    d = ImageDraw.Draw(img)

    d.rectangle([0, 0, W, 14], fill=GOLD)                    # head band
    d.rectangle([64, 96, 68, H - 96], fill=GOLD)             # margin rule

    d.text((104, 104), "READING THE ROLLS", font=font("Georgia Bold.ttf", 76),
           fill=INK)
    d.text((106, 206), "The calendared records of medieval England,",
           font=font("Georgia Italic.ttf", 38), fill=(70, 64, 54))
    d.text((106, 258), "searchable as one corpus",
           font=font("Georgia Italic.ttf", 38), fill=(70, 64, 54))

    small = font("Georgia.ttf", 27)
    for i, line in enumerate((
            "Patent, Close and Fine Rolls, Papal Registers,",
            "Inquisitions and more, read from public-domain scans",
            "of the printed calendars, with every entry linked",
            "to the page it was read from.")):
        d.text((106, 344 + i * 40), line, font=small, fill=(58, 53, 45))

    d.text((106, H - 92), "readingtherolls.com", font=font("Georgia Bold.ttf", 32),
           fill=GOLD)

    # the seal, echoing the favicon
    d.ellipse([W - 232, H - 232, W - 96, H - 96], fill=GOLD)
    d.ellipse([W - 214, H - 214, W - 114, H - 114], outline=PARCHMENT, width=5)

    out = HERE / "social-card.png"
    img.save(out, "PNG", optimize=True)
    print(f"{out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
