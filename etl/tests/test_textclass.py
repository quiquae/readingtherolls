from etl.textclass import classify

# Verbatim from the served corpus — these rank ABOVE real records for
# "Sackville" today, because BM25 rewards dense lists of proper nouns.
CATALOGUE = (
    "Ltd., 40-41, Lowbr Sackville Street, Dublin. Price One Pound Ten "
    "Shillings Net. CONTENTS. Page Preface - - - - - ... . - v Corrigenda vi "
    "Text ..-- 1 Index 569 Wt. 45388. 375. 4/22. H.T. Ltd."
)
HMSO_LIST = (
    "3773-ii Out of Stopford Sackville [re-issued, 1904, print. and extended, "
    "as Vol. I., Cd. 1892. Price ls. 10d. 8vo.] OF THE MANUSCRIPTS OF THE oF "
    "Satispury, K.G. (or Cecim 1306"
)
BOOKSELLER = (
    "Edited by Sir F. Palgrave. 1 Vol. royal 8vo. (1835). 18s. "
    "Printed for His Majesty's Stationery Office. [C.3777]"
)

# Real records that must never be reclassified, including ones that happen to
# contain words the markers look for.
WRIT = (
    "Order to deliver to Andrew de Saukevill, son and heir of Jordan de "
    "Saukevill, tenant in chief, a minor in the king's wardship, the lands "
    "which the king has taken into his hand. By p.s."
)
PRICE_WORD = (
    "Grant to William atte Price of the manor of Bergham, to hold for life of "
    "the king's gift, rendering yearly one rose at midsummer."
)
MONEY = (
    "Recognisance for 40 marks, made by Andrew de Sackville to Robert Ikford, "
    "to be levied, in default of payment, of his lands and chattels in co. Sussex."
)
INDEX_WORD = (
    "Mandate to the sheriff of Kent to take into the king's hand the lands "
    "late of John de Preface, deceased, and to make an extent thereof."
)


def test_the_publishers_pages_are_not_records():
    assert classify(CATALOGUE)[0] == "paratext"
    assert classify(HMSO_LIST)[0] == "paratext"
    assert classify(BOOKSELLER)[0] == "paratext"


def test_real_records_survive_words_that_look_like_markers():
    for text in (WRIT, PRICE_WORD, MONEY, INDEX_WORD):
        assert classify(text)[0] == "record", text[:40]


def test_one_marker_is_not_enough():
    """Under-claiming beats over-claiming: one signal leaves it a record."""
    # Fires `book_apparatus` and nothing else. One signal is not a verdict.
    one = "Mandate touching the Corrigenda of the extent made by the escheator."
    cls, markers = classify(one)
    assert cls == "record"
    assert markers, "the marker that did fire must still be recorded for review"


def test_why_is_always_recorded():
    cls, markers = classify(CATALOGUE)
    assert cls == "paratext"
    assert "+" in markers, "a reclassification must name the markers that caused it"


def test_ocr_garbage_is_damaged_not_paratext():
    assert classify("1 ■ i; hi 'p. iljillil ■■ |||~ £££")[0] == "damaged"
    assert classify("")[0] == "damaged"
    assert classify("   ")[0] == "damaged"


def test_a_short_real_entry_is_not_damaged():
    assert classify("The like to John de Batesford for one year.")[0] == "record"


def test_a_dating_line_cut_off_its_charter_is_not_a_record():
    """The place of issue, the item number and the membrane heading, split
    from the charter by the parser (558 of them classed record; the citation
    matcher chose them as the act a citation names)."""
    for line in ("Lanercost. 44 MEMBRANE 17.", "Carnarvon. 37 Membrane 6 — cont.",
                 "King's Langley. MEMBRANE 2.", "Westminster. 34. MEMBRANE 4.",
                 "Westminster. 23 1383."):
        assert classify(line) == ("damaged", "dating-line"), line


def test_a_short_act_that_starts_with_a_place_is_still_a_record():
    for text in ("Westminster. 23 Grant to Nicholas Hale of 10 marks yearly.",
                 "The like to John Cok of the same.", "Pardon to Wat Tyler, 1381."):
        assert classify(text)[0] == "record", text


# ---------------------------------------------------------------------------
# the scanner's own notice is not the book either

# Verbatim from the served corpus. This is the FIRST row /tag/admin showed,
# the largest subject page on the site at 83,740 entries: the opening page of
# a scan, carrying the digitisation programme's credit.
DIGITISATION = (
    "VH ULL VM 00110210 TERTII LUE LE NU 00110210 Digitized with financial "
    "assistance from HT u. | An Initiative by FOUNDATION a HDFC WITH YOU, "
    "RIGHT THROUGH on 27 November, 2018 ROTULI DE Oblatis ct fibus IN TURRI "
    "LONDINENSI ASSERVATI. 110210 a PREFACE to the present volume."
)


def test_a_digitisation_notice_is_paratext():
    """It was ONE marker short. All four such entries in the corpus hit
    `book_apparatus` and nothing else, and `classify` needs two, so every one
    was filed as a record -- and the ordering that exists to put non-records
    last had nothing to act on."""
    cls, why = classify(DIGITISATION)
    assert cls == "paratext", f"classified {cls} ({why})"
    assert "digitisation" in why


def test_the_marker_alone_does_not_condemn_a_record():
    """`classify` needs two markers, and that is the protection. A reading
    that merely mentions being digitised, with nothing else bookish about it,
    stays a record."""
    plain = ("Grant to Hugh Despenser and his heirs of a weekly market at "
             "Westminster. Digitized by the Internet Archive.")
    cls, _ = classify(plain)
    assert cls == "record"


def test_a_real_entry_is_untouched_by_the_new_marker():
    from etl.textclass import PARATEXT_MARKERS
    real = ("Mandate to the mayor, jurats and commonalty of Bordeaux to "
            "prevent disturbance of the king's peace.")
    assert not PARATEXT_MARKERS["digitisation"].search(real)
    assert classify(real)[0] == "record"
