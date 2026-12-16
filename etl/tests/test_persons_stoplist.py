

def test_a_document_word_is_not_a_forename():
    """"Writing of John" (46 entries) and 31 siblings were served as people:
    the close-roll formula "by writing of X" parsed with forename=Writing.
    The stoplist is the net; these are the two words that slipped it."""
    from etl.persons import FORENAME_STOP
    for w in ("Writing", "Writings", "Dower"):
        assert w in FORENAME_STOP, w
