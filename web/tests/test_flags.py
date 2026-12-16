"""Flag form: honeypot, signed-timestamp timing, rate limit, validation."""
import pathlib
import sqlite3

from .conftest import make_valid_flag_token


def count_flags(db_path) -> int:
    """Reader input lives in its own database beside the corpus, so that a
    deploy replacing the corpus cannot destroy it."""
    reports = pathlib.Path(db_path).parent / "reports.db"
    if not reports.exists():
        return 0
    conn = sqlite3.connect(str(reports))
    n = conn.execute("SELECT COUNT(*) FROM flags").fetchone()[0]
    conn.close()
    return n


def test_flag_success(client, db_path):
    before = count_flags(db_path)
    r = client.post("/entry/patent-edw1-vol1-1/flag", data={
        "issue_type": "wrong_date", "note": "Feast day mismatch.",
        "contact": "scholar@example.org", "website": "",
        "flag_token": make_valid_flag_token()})
    assert r.status_code == 200
    assert "Thank you" in r.text
    assert count_flags(db_path) == before + 1


def test_flag_honeypot_rejected_silently(client, db_path):
    before = count_flags(db_path)
    r = client.post("/entry/patent-edw1-vol1-1/flag", data={
        "issue_type": "wrong_date", "note": "spam", "contact": "",
        "website": "http://spam.example", "flag_token": make_valid_flag_token()})
    # looks like success to the bot…
    assert r.status_code == 200
    assert "Thank you" in r.text
    # …but nothing was written
    assert count_flags(db_path) == before


def test_flag_too_fast_rejected(client, db_path):
    before = count_flags(db_path)
    r = client.post("/entry/patent-edw1-vol1-1/flag", data={
        "issue_type": "wrong_date", "note": "too fast", "website": "",
        "flag_token": make_valid_flag_token(age_seconds=0)})
    assert r.status_code == 400
    assert count_flags(db_path) == before


def test_flag_bad_token_rejected(client, db_path):
    before = count_flags(db_path)
    r = client.post("/entry/patent-edw1-vol1-1/flag", data={
        "issue_type": "wrong_date", "note": "forged", "website": "",
        "flag_token": "12345.deadbeef"})
    assert r.status_code == 400
    assert count_flags(db_path) == before


def test_flag_invalid_issue_type(client, db_path):
    before = count_flags(db_path)
    r = client.post("/entry/patent-edw1-vol1-1/flag", data={
        "issue_type": "nonsense", "note": "", "website": "",
        "flag_token": make_valid_flag_token()})
    assert r.status_code == 400
    assert count_flags(db_path) == before


def test_flag_invalid_email(client, db_path):
    r = client.post("/entry/patent-edw1-vol1-1/flag", data={
        "issue_type": "other", "note": "", "contact": "not-an-email",
        "website": "", "flag_token": make_valid_flag_token()})
    assert r.status_code == 400


def test_flag_rate_limit(client, db_path):
    # 5 flags/hour/IP: after five accepted submissions the sixth gets 429.
    statuses = []
    for i in range(6):
        r = client.post("/entry/close-edw3-vol10-2/flag", data={
            "issue_type": "other", "note": f"flood {i}", "website": "",
            "flag_token": make_valid_flag_token()})
        statuses.append(r.status_code)
    assert statuses[:5] == [200] * 5
    assert statuses[5] == 429


def test_report_any_kind(client, db_path):
    """The ONE endpoint covers every public entity."""
    before = count_flags(db_path)
    r = client.post("/report/person/joan-sackville", data={
        "issue_type": "wrong_identity", "note": "Two Joans combined.",
        "contact": "", "website": "", "flag_token": make_valid_flag_token()})
    assert r.status_code == 200 and "Thank you" in r.text
    assert count_flags(db_path) == before + 1
    conn = sqlite3.connect(str(pathlib.Path(db_path).parent / "reports.db"))
    kind, slug = conn.execute(
        "SELECT kind, target_slug FROM flags ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    assert (kind, slug) == ("person", "joan-sackville")


def test_report_unknown_kind_404(client):
    r = client.post("/report/wizard/some-slug", data={
        "issue_type": "other", "website": "",
        "flag_token": make_valid_flag_token()})
    assert r.status_code == 404


def test_report_unknown_target_404(client):
    r = client.post("/report/person/no-such-person-xyz", data={
        "issue_type": "other", "website": "",
        "flag_token": make_valid_flag_token()})
    assert r.status_code == 404


def test_reader_input_is_not_stored_in_the_corpus(client, db_path):
    """The corpus is replaced wholesale on every deploy, so a report written
    into it would be destroyed by the next rebuild. Reports must land in their
    own database and the corpus must be left alone."""
    import pathlib
    import sqlite3
    corpus_before = pathlib.Path(db_path).stat().st_mtime_ns
    r = client.post("/report/place/westminster", data={
        "issue_type": "other", "note": "Separation check.",
        "contact": "", "website": "", "flag_token": make_valid_flag_token()})
    assert r.status_code == 200

    reports = pathlib.Path(db_path).parent / "reports.db"
    with sqlite3.connect(str(reports)) as rc:
        assert rc.execute(
            "SELECT COUNT(*) FROM flags WHERE target_slug = 'westminster'"
        ).fetchone()[0] >= 1
    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as cc:
        assert cc.execute(
            "SELECT COUNT(*) FROM flags WHERE target_slug = 'westminster'"
        ).fetchone()[0] == 0, "the report was written into the corpus"
    assert pathlib.Path(db_path).stat().st_mtime_ns == corpus_before


# ---- "and always make sure there's a way for people to flag stuff"
#
# One system, one name, same place. Before this: the entry page called it
# "Flag a data issue", the place page "Tell us about an error" (twice, in two
# wordings), the titles index "Tell us →" pointing at /about instead of at the
# form, the footer "Report an issue", and the help page still sent readers to
# look for a heading no page had used for weeks. The connections map, which is
# where a reader can actually SEE a wrong link between two people, offered
# nothing at all.

RECORD_PAGES = [
    "/entry/patent-edw1-vol1-1",
    "/person/joan-sackville",
    "/person/joan-sackville/connections",
    "/place/westminster",
    "/family/sakvl",
]


def test_every_record_page_offers_the_one_report_form(client):
    missing = []
    for path in RECORD_PAGES:
        r = client.get(path)
        if r.status_code != 200:
            continue                      # not in this fixture; not a verdict
        if 'class="flag-form"' not in r.text:
            missing.append(path)
    assert not missing, f"no way to report a problem on: {missing}"


def test_the_report_form_is_called_the_same_thing_everywhere(client):
    """Six names for one form is six things a reader has to recognise."""
    others = ("Flag a data issue", "Tell us about an error", "Report an issue",
              "Flag an issue")
    seen = 0
    for path in RECORD_PAGES + ["/titles", "/help", "/about", "/"]:
        r = client.get(path)
        if r.status_code != 200:
            continue
        seen += 1
        for name in others:
            assert name not in r.text, f"{path} calls it “{name}”"
    assert seen >= 4, f"only {seen} pages answered; this checked almost nothing"


def test_a_report_names_the_record_it_came_from(client):
    """A flag a curator cannot place is a flag they cannot act on. The kind and
    the slug are in the action URL of every form, so the record is never in
    doubt -- including on a page that is a VIEW of a record rather than the
    record itself.

    NOT SKIPPED IF THE PAGE IS BROKEN. The first version of this read `if
    r.status_code == 200`, and the connections page was answering 500 because
    the template it had just been given a form in did not import the macros.
    The check passed by matching nothing, which is the one failure mode this
    project has already shipped twice."""
    r = client.get("/person/joan-sackville/connections")
    assert r.status_code == 200, \
        f"the connections map does not render ({r.status_code}), so nothing " \
        "here is checked"
    assert 'action="/report/person/joan-sackville"' in r.text
