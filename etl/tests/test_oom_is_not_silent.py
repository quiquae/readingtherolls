"""An out-of-memory kill has to be something somebody can find out about.

WHY

When the kernel takes a uvicorn worker, the worker cannot say so: it is gone
between one instruction and the next. All that is left is uvicorn's parent
noticing, at INFO, in one line with no traceback:

    INFO:     Child process [52716] died

The origin log had 1,069 of those and the site was degraded for a day with
nobody the wiser. `scripts/warm.py --oom-only` now counts them. These tests
exist because the FIRST version of that counter reported a clean pass against
a log holding 1,069 deaths, and a clean pass is the most convincing thing a
broken check can say. It failed three different ways, each of which is a test
below:

  * it searched for the phrase "Child process died", but the pid sits in the
    middle of the real line, so it matched nothing;
  * it read only the last 64 MB, and the parent's start banner was 79 MB above
    the end of a 545 MB log, so it could not tell which run it was counting;
  * the log carries non-UTF8 bytes from percent-encoded request paths, which
    is why plain `grep` calls the file binary and reports nothing.
"""
from __future__ import annotations

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "rolls_warm", ROOT / "scripts" / "warm.py")
warm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(warm)

RUNNING = "INFO:     Uvicorn running on http://0.0.0.0:8010\n"
START = "INFO:     Started parent process [13572]\n"
DEATH = "INFO:     Child process [{}] died\n"
NOISE = ('INFO:     1.2.3.4:0 - "GET /person/john-de-bohun HTTP/1.1" 200 OK\n'
         'INFO:     1.2.3.4:0 - "GET /search?q=pardon HTTP/1.1" 200 OK\n')


def _log(tmp_path, text: str) -> str:
    p = tmp_path / "rolls-web8010.log"
    p.write_bytes(text.encode("utf-8"))
    return str(p)


def test_it_counts_the_line_the_server_actually_writes(tmp_path):
    """The pid sits in the MIDDLE. Searching for "Child process died" as a
    phrase matches nothing at all in a log full of them."""
    log = _log(tmp_path, START + NOISE + DEATH.format(50720)
               + NOISE + DEATH.format(51187))
    n, how = warm.oom_deaths(log)
    assert n == 2, f"expected 2 deaths, got {n} ({how})"


def test_a_healthy_run_says_zero_and_passes(tmp_path):
    log = _log(tmp_path, START + NOISE * 20)
    assert warm.oom_deaths(log)[0] == 0
    assert warm.report_oom(log) == 0


def test_deaths_are_counted_for_THIS_run_not_for_all_time(tmp_path):
    """Otherwise the number only ever grows and stops meaning anything: a
    restart has to reset it, or nobody can tell a fixed site from a sick one."""
    old = START + DEATH.format(1) + DEATH.format(2) + DEATH.format(3)
    now = START + NOISE + DEATH.format(9)
    n, how = warm.oom_deaths(_log(tmp_path, old + now))
    assert n == 1, f"counted deaths from a previous run ({how})"
    assert "since the last start" in how


def test_it_looks_past_the_tail_for_the_start_banner(tmp_path):
    """The real failure: a 545 MB log whose start banner was 79 MB above the
    end. A counter that only reads the tail cannot find the banner, and one
    that cannot find the banner cannot say which run it is counting."""
    filler = NOISE * 40000                      # a few MB of ordinary traffic
    log = _log(tmp_path, START + DEATH.format(7) + filler + DEATH.format(8))
    n, how = warm.oom_deaths(log)
    assert n == 2, f"lost a death above the tail window ({how})"
    assert "since the last start" in how


def test_matches_are_not_lost_at_a_block_boundary(tmp_path):
    """The file is read in blocks; a death landing across a seam must still be
    counted exactly once."""
    n_deaths = 500
    body = "".join(NOISE + DEATH.format(i) for i in range(n_deaths))
    log = _log(tmp_path, START + body)
    warm.LOG_BLOCK_BYTES = 4096                 # force many seams
    try:
        n, how = warm.oom_deaths(log)
    finally:
        warm.LOG_BLOCK_BYTES = 8 * 1024 * 1024
    assert n == n_deaths, f"block seams changed the count: {n} ({how})"


def test_undecodable_bytes_do_not_hide_the_deaths(tmp_path):
    """Percent-encoded paths put non-UTF8 bytes in the log. That is why plain
    `grep` calls it a binary file and reports no matches."""
    p = tmp_path / "rolls-web8010.log"
    p.write_bytes(START.encode() + b'INFO: GET /search?q=%FF%FE\xff\xfe raw\n'
                  + DEATH.format(4242).encode())
    n, _how = warm.oom_deaths(str(p))
    assert n == 1


def test_a_log_it_cannot_read_is_UNKNOWN_and_never_a_pass(tmp_path):
    """A check that cannot see must not report a pass."""
    n, how = warm.oom_deaths(str(tmp_path / "does-not-exist.log"))
    assert n is None and "cannot read" in how
    assert warm.report_oom(str(tmp_path / "does-not-exist.log")) == 2


def test_deaths_make_the_check_fail_loudly(tmp_path, capsys):
    log = _log(tmp_path, START + DEATH.format(11) + DEATH.format(12))
    assert warm.report_oom(log) == 1
    err = capsys.readouterr().err
    assert "2 WORKER(S) KILLED" in err
    assert "memory: worker" in err          # points at the route that grew it


def test_a_log_with_no_banner_still_reports_its_deaths(tmp_path):
    """Rotated or truncated: the deaths in it are still real deaths, and a
    partial count of a real failure beats a shrug."""
    n, how = warm.oom_deaths(_log(tmp_path, NOISE + DEATH.format(5) + NOISE))
    assert n == 1
    assert "no start banner" in how
