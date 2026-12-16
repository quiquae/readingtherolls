"""Configuration for the rolls website.

Everything comes from environment variables; nothing secret lives in the repo.
Settings are loaded at app-creation time so tests can point ROLLS_DB at a
fixture before instantiating the app.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = Path(__file__).resolve().parent

SITE_NAME = os.environ.get("SITE_NAME", "Reading the Rolls")
# Named once, so every citation format credits the same person. Before
# 1 November 2026 no citation named an author at all.
SITE_AUTHOR = os.environ.get("SITE_AUTHOR", "Creagh Factor")
# Surname-first for BibTeX and bibliographies. Stated, not split on the
# last space, which gets "van der Meer" wrong.
SITE_AUTHOR_SORTED = os.environ.get("SITE_AUTHOR_SORTED", "Factor, Creagh")
# Her ORCID, which is what Google Dataset Search and Scholar actually read
# to attribute a person. Without it the structured data named the project as
# an Organization and no person was credited anywhere.
SITE_AUTHOR_ORCID = os.environ.get("SITE_AUTHOR_ORCID",
                                   "0009-0005-8151-3936")
# The DOI, once the Zenodo record is published. Empty until then: an
# `identifier` naming a DOI that resolves to nothing is worse than none,
# and Dataset Search follows it.
SITE_DOI = os.environ.get("SITE_DOI", "")
# The project's own address, never a personal one: it is rendered publicly.
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "help@readingtherolls.com")
# Where readers can support the site; empty (the default) shows no link.
# The owner withdrew a Ko-fi link on 10 August ("ix-nay on ofi-kay") and
# asked for one again on 10 December: hers to switch on. complaints.no_ko_fi
# watches the live site until she does.
SUPPORT_URL = os.environ.get("SUPPORT_URL", "")


#: Where the corpus is looked for when ROLLS_DB is unset, best first.
#: `rolls_current.db` is the pointer the project maintains at the corpus
#: the origin serves; `rolls.db` is the older name and is kept only so an
#: older checkout still starts.
CORPUS_NAMES = ("rolls_current.db", "rolls.db")


def resolve_db_path() -> Path:
    """ROLLS_DB wins; else the first of CORPUS_NAMES present; else the fixture.

    THE ORDER IS THE WHOLE POINT, and it was the other way round. On this
    machine `data/rolls.db` is a 0.68 GB build from August holding 127,894
    persons, while `data/rolls_current.db` points at the 5.5 GB corpus the
    origin serves, 285,423 persons. Falling back to the first of those
    meant a plain `uvicorn web.app:app` came up two months stale and said
    nothing, and on 2026-09-26 a family-page fix was checked against it for
    half an hour: the bug being fixed could not appear there, because that
    corpus has 31 people in the `mort` bucket where production has 59 and
    no index cross-reference to `markh` at all.

    CLAUDE.md has described this function as preferring `rolls_current.db`
    since somebody created that pointer. The documentation was right and
    the code had never been changed. Production is unaffected either way:
    `rolls-web.service` sets ROLLS_DB explicitly.
    """
    env = os.environ.get("ROLLS_DB", "").strip()
    if env:
        p = Path(env)
        return p if p.is_absolute() else (REPO_ROOT / p)
    for name in CORPUS_NAMES:
        full = REPO_ROOT / "data" / name
        if full.exists():
            return full
    return REPO_ROOT / "data" / "fixture.db"


def _env_flag(name: str, default: bool = False) -> bool:
    v = os.environ.get(name, "")
    if v == "":
        return default
    return v in ("1", "true", "on", "yes")


def is_production() -> bool:
    """A live public deployment. Explicit PRODUCTION=1 wins; otherwise inferred
    from a public https SITE_BASE_URL (only ever set on a real deploy)."""
    if os.environ.get("PRODUCTION", "") != "":
        return _env_flag("PRODUCTION")
    base = os.environ.get("SITE_BASE_URL", "")
    return base.startswith("https://") and "localhost" not in base \
        and "127.0.0.1" not in base


# A reader who opened the report fold, went to look something up, and came
# back to finish. On top of the oldest copy the edge may serve.
_FLAG_TOKEN_GRACE = 2 * 86400


def _oldest_served_copy() -> int:
    """The age of the oldest cached copy of a page the edge may hand out on
    the normal path: its TTL plus the stale window it may answer from while
    refetching. Imported from web.caching rather than restated, because two
    statements of one number is how a form ends up failing for every reader
    with nothing on the page to say why."""
    from .caching import DEFAULT_STALE, edge_ttl
    return edge_ttl() + DEFAULT_STALE


def _text_restricted_default() -> bool:
    """REF's calendar text is not redistributed here. Until that changes, a
    LIVE site must not serve full transcriptions or bulk exports, so
    text-restricted defaults ON in production (snippet + link-back only). Flip
    with TEXT_RESTRICTED=0 once public-domain OCR is in place."""
    v = os.environ.get("TEXT_RESTRICTED", "")
    if v != "":
        return v in ("1", "true", "on", "yes")
    return is_production()


@dataclass
class Settings:
    db_path: Path = field(default_factory=resolve_db_path)
    # A live public deployment: turns on fail-fast secret checks (validate())
    # and the copyright-safe text default. PRODUCTION=1 on deploy.
    production: bool = field(default_factory=is_production)
    app_secret: str = field(
        default_factory=lambda: os.environ.get("APP_SECRET") or secrets.token_hex(32)
    )
    admin_token: str | None = field(
        default_factory=lambda: os.environ.get("ADMIN_TOKEN") or None
    )
    site_base_url: str = field(
        default_factory=lambda: os.environ.get(
            "SITE_BASE_URL", "http://127.0.0.1:8000"
        ).rstrip("/")
    )
    page_size: int = 20
    max_page: int = 200
    # Citations are ON. They were once hidden; that is gone, because every entry now comes
    # from public-domain Internet Archive scans (entries.source = 'ia'). A site
    # whose stated purpose is citability must show a citation. SHOW_CITATIONS=0
    # hides them again if a source is ever ingested that needs it.
    show_citations: bool = field(
        default_factory=lambda: _env_flag("SHOW_CITATIONS", default=True))
    # Demo mode = a humbler "student research project" face: a work-in-progress
    # banner, a trimmed nav, and the productized surfaces (CSV export, JSON API
    # hints, topic-dossier framing) toned down. ON by default; DEMO_MODE=0 for
    # the full public build.
    demo_mode: bool = field(
        default_factory=lambda: os.environ.get("DEMO_MODE", "1") not in ("0", "false", "off"))
    # When set, the whole site sits behind HTTP Basic auth (username 'rolls').
    # Lets a tunnel/host demo be shared with one person without being public.
    demo_password: str | None = field(
        default_factory=lambda: os.environ.get("DEMO_PASSWORD") or None)
    # The /aalt reader's password (the owner's private way through AALT's
    # photographs). Unset, it falls back to ADMIN_TOKEN; with neither, /aalt
    # answers loopback only, as /admin does.
    aalt_password: str | None = field(
        default_factory=lambda: os.environ.get("AALT_PASSWORD") or None)
    # Where the reader keeps its own database and AALT cache; unset, beside
    # the corpus (never inside it).
    aalt_data_dir: Path | None = field(
        default_factory=lambda: Path(os.environ["AALT_DATA_DIR"])
        if os.environ.get("AALT_DATA_DIR") else None)
    # Text-restricted mode: surface the inference layer (dates, places, people,
    # acts, relationships) but NOT the full transcribed REF entry text: entry
    # bodies show only a short snippet + a link to the reference edition, and
    # the full-text CSV/JSON exports are withheld. Protects against the site
    # being used to bulk-copy the corpus. TEXT_RESTRICTED=1 to enable.
    text_restricted: bool = field(default_factory=_text_restricted_default)
    summary_min_entries: int = 8   # show place/person summary analytics above this
    csv_max_rows: int = 5000
    flag_min_seconds: int = 2
    # HOW LONG A REPORT FORM STAYS VALID, and why it is not a free choice.
    #
    # The form carries a signed render timestamp and the check is
    # `flag_min_seconds <= age <= flag_token_max_age`. The MINIMUM is the
    # anti-spam measure that matters: a bot submits instantly and a person
    # cannot. The MAXIMUM is hygiene, and it is also a hard constraint on
    # caching, because the page carrying the form is cached at the edge and a
    # reader served a copy older than this gets a form that fails with
    # nothing to tell them why.
    #
    # So it is DERIVED from the cache TTL rather than set beside it. Six
    # hours was the old value and it capped the edge at two, which is the
    # wrong unit for a crawler that visits each of 982,009 URLs once
    # (web/caching.py says why). A generous grace on top covers a reader who
    # opened a tab, went away, and came back to finish the report.
    # `test_a_cached_form_still_works` asserts the invariant so neither
    # number can be raised into breaking the other.
    # A NOTE ON WHAT THIS IS NOT. Lengthening the maximum is close to free,
    # because the token is not a secret and not an authorisation: anybody can
    # load the page and be given one. It is a clock, and only its lower bound
    # is load-bearing.
    flag_token_max_age: int = field(default_factory=lambda: (
        _oldest_served_copy() + _FLAG_TOKEN_GRACE))
    max_body_bytes: int = 64 * 1024  # request size limit (forms only on this site)
    # A BOUND an operator can set, not a silent truncation. It was 10,000
    # against 577,718 entries, so 98% of the one thing this site has that
    # exists nowhere else was never offered to a search engine, and nothing
    # said so. 0 means every entry, which is the point of having a sitemap;
    # the file is paginated, so size is not a reason to cut.
    sitemap_entry_cap: int = int(
        os.environ.get("SITEMAP_ENTRY_CAP", "0") or 0)
    # Reader input (problem reports, merge requests) lives in its OWN database,
    # never in the corpus. The corpus is rebuilt wholesale and deployed by
    # replacing the file, which would destroy anything a visitor had sent since
    # the last build. Kept beside the corpus under a fixed name so it survives
    # every rebuild and every change of corpus file name.
    reports_db: Path = field(default_factory=lambda: Path(
        os.environ.get("REPORTS_DB")
        or (resolve_db_path().parent / "reports.db")))
    # Search-engine ownership proof, for the HTML-tag method. Holds only the
    # token's content value; empty means no tag is emitted. DNS verification
    # needs nothing here.
    google_site_verification: str = field(
        default_factory=lambda: os.environ.get("GOOGLE_SITE_VERIFICATION", ""))
    bing_site_verification: str = field(
        default_factory=lambda: os.environ.get("BING_SITE_VERIFICATION", ""))

    # rate limits: (capacity, window_seconds)
    rl_search: tuple[int, int] = (60, 60)     # 60 searches / minute / IP
    rl_flag: tuple[int, int] = (5, 3600)      # 5 flags / hour / IP
    rl_export: tuple[int, int] = (10, 600)    # 10 CSV exports / 10 min / IP
    rl_expensive: tuple[int, int] = (20, 60)  # heavy compute (itinerary, networks,
    #                                           family, compare, viz): 20 / min / IP

    # Not keyed on the client. Every limit above asks "has this address
    # been here too often", which sees nothing when traffic arrives one
    # request per address: 5,908 distinct IPs in 25 minutes on 28 October
    # 2026 took the site down past all four. Per worker; uvicorn runs 2.
    #
    max_in_flight: int = field(default_factory=lambda: 2 * int(
        os.environ.get("ROLLS_MAX_CONCURRENCY", "8") or 8))
    # The worst wait a reader can meet, and the number that decides who
    # gets refused. Too short and everyone is turned away the moment the
    # site is busy; long enough and only the excess is.
    max_wait_seconds: float = field(default_factory=lambda: float(
        os.environ.get("ROLLS_MAX_WAIT_SECONDS", "15") or 15))
    # hard caps on multi-value query params (prevent amplification, e.g. ?add=a,b,…)
    max_query_items: int = 12

    def validate(self) -> None:
        """Fail fast rather than boot a live site in an unsafe state."""
        if not self.production:
            return
        problems: list[str] = []
        if not os.environ.get("APP_SECRET"):
            problems.append(
                "APP_SECRET must be set (an ephemeral per-process secret breaks "
                "flag tokens and rotates the IP salt on every restart)")
        if not self.admin_token and not self.demo_password:
            problems.append(
                "ADMIN_TOKEN must be set to protect /admin on a public bind "
                "(or set DEMO_PASSWORD to gate the whole site)")
        if problems:
            raise RuntimeError(
                "Refusing to start in production (PRODUCTION=1):\n  - "
                + "\n  - ".join(problems))

    def posture(self) -> str:
        """One-line startup summary of the safety-relevant switches, logged at boot.

        NAMES THE CORPUS. `resolve_db_path` falls back to data/rolls.db when
        ROLLS_DB is unset, and on this machine that symlink points at a
        0.68 GB build from August while production serves a 5.15 GB one. A
        plain `uvicorn web.app:app` therefore comes up on a corpus two
        months stale and says nothing about it, and on 2026-09-26 a fix was
        checked against the wrong Mortimer family for half an hour before
        the page numbers stopped making sense.

        /healthz has carried entry_count all along. Reading the log should
        not require knowing to ask.
        """
        db = resolve_db_path()
        size = f"{db.stat().st_size / 1e9:.2f}GB" if db.exists() else "MISSING"
        return (f"production={self.production} text_restricted={self.text_restricted} "
                f"show_citations={self.show_citations} demo_mode={self.demo_mode} "
                f"admin={'token' if self.admin_token else ('demo_pw' if self.demo_password else 'loopback-only')} "
                f"corpus={db} ({size})")


def load_settings() -> Settings:
    return Settings()


# ---------------------------------------------------------- named indexes ---
# Each browsable index is a reference work with a name, not a section of a
# website. A reader citing "People" cites nothing; a reader citing *People
# of the Calendared Rolls* cites a thing. The name is here so the page
# title, the heading, the structured data and the citation all say it.
#
# "of the Calendared Rolls", not "of Medieval Britain": these are England's
# chancery rolls, and Scotland barely appears in them.
INDEXES = {
    "people":   "People of the Calendared Rolls",
    "places":   "Places of the Calendared Rolls",
    "counties": "Counties of the Calendared Rolls",
    "families": "Surnames of the Calendared Rolls",
    "titles":   "Offices of the Calendared Rolls",
    "kings":    "Reigns of the Calendared Rolls",
}


def index_name(key: str, fallback: str = "") -> str:
    return INDEXES.get(key, fallback or key.title())
