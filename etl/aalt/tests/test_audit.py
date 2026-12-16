"""The OCR quality audit: the garble detector separates clean text from the ~10%
hard-glyph noise, and the report ranks a review queue worst-first."""
from etl.aalt import audit


def test_garble_ratio_flags_ocr_noise_not_clean_text():
    clean = ("Grant, during good behaviour, to the king's clerk Robert Claydon of "
             "the office of keeper of the hanaper of Chancery, with the fees.")
    assert audit._garble_ratio(clean) < 0.03
    # ABBYY-style noise: symbols mid-word, ll->U, er->^
    noisy = "John LyverpuU jueller By biU etc Westminst^ V>'estminster \\^F(Bdera"
    assert audit._garble_ratio(noisy) > 0.3


def test_audit_report_shape_and_ranking():
    entries = [
        {"entry_text": "Grant to William de Kaynesham of the manor of Penbedw to hold for life.",
         "entry_date": "1399-10-01", "raw_date_text": "Oct. 1",
         "raw_location_text": "Westminster", "membrane": "m. 3", "page_number": 5,
         "ocr_confidence": 96, "source_ref": "vol m.3 p.5"},
        {"entry_text": "Grant to John LyverpuU jueller By biU etc Johp Qees biU",
         "entry_date": None, "raw_date_text": "Oct. 80",   # impossible day
         "raw_location_text": "Westminst^", "membrane": "m. 3", "page_number": 5,
         "ocr_confidence": 72, "source_ref": "vol m.3 p.6"},
    ]
    rep = audit.audit(entries, worst=5)
    assert rep["entries"] == 2
    assert rep["dated_pct"] == 50.0
    assert rep["conf_median"] == 84.0
    # the garbled, unreadable-date, low-confidence entry ranks first for review
    top = rep["review_queue"][0]
    assert "garbled-text" in top["flags"] and "date-unreadable" in top["flags"]
    assert top["confidence"] == 72
    assert rep["flag_counts"].get("date-unreadable") == 1
