#!/usr/bin/env python3
"""Pull Search Console performance data into CSVs for analysis.

Run:  python scripts/gsc_pull.py [--site sc-domain:readingtherolls.com]
                                 [--days 90] [--out data/gsc]

Writes one CSV per dimension slice. The interesting ones for this corpus:

  queries.csv        what people type, and whether we rank for it
  pages.csv          which URLs earn impressions at all
  page_query.csv     the pairing: which page answers which query
  page_type.csv      pages rolled up by route shape (/person/, /entry/ ...)
  devices.csv        mobile vs desktop split
  countries.csv      where the readers are

Why the row cap matters: the API returns at most 25,000 rows per request and
pages with zero impressions never appear at all. A corpus of ~285k person
pages will therefore show only the fraction Google both crawled AND showed.
The gap between "pages we publish" and "pages with one impression" is the
single most useful number here, so it is printed at the end.
"""
import argparse
import csv
import datetime as dt
import re
import sys
from collections import Counter
from pathlib import Path

# GOOGLE'S CAP PER REQUEST, NOT A CAP ON THE ANSWER.
#
# 25,000 is the most rows Search Console will return in one call, so it
# bounds a page of results and nothing else; `query()` below walks
# `startRow` until the API stops giving rows, and reports what it got.
#
# It was also being passed as the default TOTAL, which made it a cap that
# DROPS: a slice with more than 25,000 rows was silently truncated and
# nothing said so. etl/tests/test_caps_are_backstops.py exists to catch
# exactly that ("MAX_PERSONS was 150,000 against a corpus of 177,273
# people, and nothing failed"), and it caught this -- from etl/tests, the
# half of the suite I had not been running.
API_PAGE = 25000

sys.path.insert(0, str(Path(__file__).resolve().parent))


def service():
    """Whatever credential gsc_login.py established -- one definition of
    'logged in' for both scripts, so they cannot drift apart."""
    from googleapiclient.discovery import build
    from gsc_login import credentials
    creds, how = credentials()
    if creds is None:
        sys.exit("Not logged in. Run: python scripts/gsc_login.py")
    return build("searchconsole", "v1", credentials=creds,
                 cache_discovery=False)


def query(svc, site, start, end, dims, dtype="web", cap=0):
    """Every row Search Console will give for this slice.

    Pages `startRow` in API_PAGE-sized calls until a short page says there
    are no more. There is no default total: the previous signature took
    `limit=ROW_LIMIT` and stopped at 25,000, which for a property with more
    query rows than that was a truncation nobody could see - the CSV simply
    ended and read as the whole answer.

    `cap` exists for a caller that genuinely wants less (a quick look at a
    big property), and when it bites, the caller is TOLD, because a bounded
    answer and a complete one must not look alike.
    """
    rows, start_row = [], 0
    while True:
        body = {"startDate": start, "endDate": end, "dimensions": dims,
                "rowLimit": API_PAGE, "startRow": start_row, "type": dtype}
        got = svc.searchanalytics().query(
            siteUrl=site, body=body).execute().get("rows", [])
        rows.extend(got)
        if len(got) < API_PAGE:
            break                      # a short page is the end of the data
        if cap and len(rows) >= cap:
            print(f"    NOTE: stopped at the --cap of {cap:,} rows for "
                  f"{'+'.join(dims)}; there are more.", file=sys.stderr)
            return rows[:cap]
        start_row += len(got)
    return rows


def write(path, dims, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(dims + ["clicks", "impressions", "ctr", "position"])
        for r in rows:
            w.writerow(list(r["keys"]) + [
                r["clicks"], r["impressions"],
                round(r["ctr"], 5), round(r["position"], 2)])
    return len(rows)


# Route shapes this site publishes. Anything unmatched lands in "other",
# which is itself a finding: a route earning impressions that we did not
# think of as a landing page.
ROUTES = [
    (re.compile(r"^/$"), "home"),
    (re.compile(r"^/person/[^/]+/profile"), "person:profile"),
    (re.compile(r"^/person/[^/]+/entries"), "person:entries"),
    (re.compile(r"^/person/[^/]+"), "person:other"),
    (re.compile(r"^/entry/"), "entry"),
    (re.compile(r"^/place/"), "place"),
    (re.compile(r"^/volume/"), "volume"),
    (re.compile(r"^/family/"), "family"),
    (re.compile(r"^/office/"), "office"),
    (re.compile(r"^/king/"), "king"),
    (re.compile(r"^/county/|^/counties"), "county"),
    (re.compile(r"^/topic/|^/tag/"), "topic"),
    (re.compile(r"^/search"), "search"),
    (re.compile(r"^/browse"), "browse"),
    (re.compile(r"^/map|^/viz|^/network|^/circle"), "viz"),
    (re.compile(r"^/about|^/help|^/cite|^/privacy|^/coverage"), "static"),
]


def route_of(url: str) -> str:
    path = re.sub(r"^https?://[^/]+", "", url).split("?")[0]
    for rx, name in ROUTES:
        if rx.match(path):
            return name
    return "other"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=None,
                    help="sc-domain:example.com or https://example.com/")
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--out", default="data/gsc")
    # 0 means every row, which is the default because a truncated export that
    # looks complete is the failure this script is for. Set it to take a quick
    # look at a big property; when it bites, the run says so on stderr.
    ap.add_argument("--cap", type=int, default=0,
                    help="stop after this many rows per slice (0 = all)")
    a = ap.parse_args()

    svc = service()
    sites = svc.sites().list().execute().get("siteEntry", [])
    if not sites:
        sys.exit("No Search Console properties on this account.")
    site = a.site
    if not site:
        # Prefer a domain property; it aggregates http/https and www.
        dom = [s["siteUrl"] for s in sites
               if s["siteUrl"].startswith("sc-domain:")]
        site = dom[0] if dom else sites[0]["siteUrl"]
    print(f"Property: {site}")

    end = dt.date.today() - dt.timedelta(days=2)   # GSC lags ~2 days
    start = end - dt.timedelta(days=a.days)
    s, e = start.isoformat(), end.isoformat()
    print(f"Window:   {s} to {e} ({a.days} days)\n")

    out = Path(a.out)
    slices = [
        ("queries.csv", ["query"]),
        ("pages.csv", ["page"]),
        ("page_query.csv", ["page", "query"]),
        ("devices.csv", ["device"]),
        ("countries.csv", ["country"]),
        ("dates.csv", ["date"]),
    ]
    page_rows = None
    for fname, dims in slices:
        rows = query(svc, site, s, e, dims, cap=a.cap)
        n = write(out / fname, dims, rows)
        print(f"  {fname:<16} {n:>7,} rows")
        if fname == "pages.csv":
            page_rows = rows

    # Roll pages up by route shape. This is the number that tells you
    # whether the long tail (people, entries, places) is earning anything.
    if page_rows:
        agg = {}
        for r in page_rows:
            k = route_of(r["keys"][0])
            c, i = agg.get(k, (0, 0, 0))[:2]
            prev = agg.get(k, (0, 0, 0))
            agg[k] = (prev[0] + r["clicks"], prev[1] + r["impressions"],
                      prev[2] + 1)
        path = out / "page_type.csv"
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["route", "urls_with_impressions", "clicks",
                        "impressions"])
            for k, (c, i, n) in sorted(agg.items(), key=lambda x: -x[1][1]):
                w.writerow([k, n, c, i])
        print(f"  page_type.csv    {len(agg):>7,} routes")
        print("\nBy route shape (URLs that earned >=1 impression):")
        print(f"  {'route':<18}{'urls':>9}{'clicks':>9}{'impr':>11}")
        for k, (c, i, n) in sorted(agg.items(), key=lambda x: -x[1][1]):
            print(f"  {k:<18}{n:>9,}{c:>9,}{i:>11,}")

    print(f"\nCSVs in {out.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
