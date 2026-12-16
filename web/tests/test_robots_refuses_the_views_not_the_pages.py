"""robots.txt refuses the view parameters, and no page the sitemap offers.

SEO audit, 10 December 2026, item 8: re-ordered, filtered and re-packaged
views of a page (with=, date_from=, sort=, cite= ...) took the crawl that
the pages themselves needed. They now are refused in every group, wherever
the key stands in the query; `page=` stays open, and so do `in=` and
`person=` until the owner decides how lists link entries.

Read the way Google reads it: `*` matches anything, the longest matching
rule wins, and Allow wins a tie.
"""
from __future__ import annotations

import re

import pytest

LOC = re.compile(r"<loc>([^<]+)</loc>")


def _groups(text: str) -> dict:
    groups, agents, in_rules = {}, [], False
    for line in text.splitlines():
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(value)
            for a in agents:
                groups.setdefault(a, [])
        elif key in ("allow", "disallow") and agents:
            in_rules = True
            for a in agents:
                groups[a].append((key, value))
    return groups


def _allowed(rules, target: str) -> bool:
    best = ("allow", "")
    for kind, pattern in rules:
        if not pattern:
            continue
        rx = re.escape(pattern).replace(r"\*", ".*")
        rx = rx[:-2] + "$" if rx.endswith(r"\$") else rx
        if re.match(rx, target):
            longer = len(pattern) > len(best[1])
            tie = len(pattern) == len(best[1]) and kind == "allow"
            if longer or tie:
                best = (kind, pattern)
    return best[0] == "allow"


@pytest.fixture()
def groups(client):
    return _groups(client.get("/robots.txt").text)


@pytest.mark.parametrize("agent", ["Bingbot", "*"])
@pytest.mark.parametrize("target, allowed", [
    ("/person/hugh-le-despenser", True),
    ("/person/hugh-le-despenser?page=2", True),
    ("/person/hugh-le-despenser?with=x", False),
    ("/family/despenser?date_from=1300&date_to=1310", False),
    ("/tag/pardon?page=3&sort=length", False),
    ("/entry/close-1?cite=bib", False),
    ("/entry/close-1?in=%2Fsearch%3Fq%3Dx&n=2&of=9", True),
    ("/entry/close-1?etype=grant", True),
])
def test_a_view_is_refused_and_a_page_is_not(groups, agent, target, allowed):
    assert agent in groups, sorted(groups)
    assert _allowed(groups[agent], target) is allowed, target


def test_no_url_the_sitemaps_offer_is_refused(client, groups):
    offered = []
    for child in LOC.findall(client.get("/sitemap.xml").text):
        path = "/" + child.split("//", 1)[-1].split("/", 1)[1]
        offered += [u.split("//", 1)[-1].split("/", 1)[1] for u in
                    LOC.findall(client.get(path).text)]
    assert offered, "the sitemaps offered nothing, so this proves nothing"
    refused = [u for u in offered if not _allowed(groups["*"], "/" + u)]
    assert not refused, refused[:5]
