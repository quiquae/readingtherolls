"""The dearest sales are read on their scans, not only in their text.

On 18 November 2026 the ward series' two dearest sales were the OCR's: Hugh de
Pateshull's "8300 marks" (1237) is printed "300 marks", the bold 3 read as 83,
and the earl of Stafford's "8,000 marks" (1394) is printed "3,000", the bold 3
read as 8. A third was the pound's italic l read as a digit ("2138/." for
"213l."), and a fourth no sale: a recognisance in a row whose charter lists
"w ards, marriages". 4 of the 15 dearest. Reading the entries had passed them
all, because the entries are the OCR. These hold that every one of the 15
dearest has its sum read on the scan, and the two rules the reading found."""
import csv

from scripts import ward_marriage_prices as wmp
from scripts import ward_marriage_view as wv

N = 15
RECOGNISANCE = (
    "Memorandum of acknowledgment of the foregoing indentures by the said John, William and Thomas W aller, 12 February. "
    "16. William de Monte Acuto earl of Salisbury to Richard earl of Arundell. Recognisance for 2,000 marks, to be levied "
    "etc. in Somerset. Edmund filz Herberd knight to William de Wenlok clerk, his heirs and assigns. Charter wath warranty "
    "of the purparty of lands ete. which he has in the town and soken of Luton co. Bedford, with w ards, marriages etc. "
    "Witnesses: Sir John de Clynton, Sir Thomas de Hea. Sir W Ware de Hoo, Sir Philip de Ly mbury, Sir Richard de "
    "Haveryng knights, Alexander Stoppesley, Thomas Stoppesley, John del Hay, Ralph son of Richard, William Camvylle, John "
    "atte Park, Hugh atte Spitille. Dated Luton, 5 February 1 Richard II.")
MOWBRAY = ("Grant to Anne countess of Stafford of the marriage of John son and heir of John late duke of Norfolk, a minor in "
           "the king s ward, she paying for the marriage 2000l. within the next 3 years, to wit, 1000 marks yearly at such "
           "terms as shall be agreed upon. By bill of the treasurer.")


def seen_rows():
    with open(wmp.SEEN, newline="", encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh) if r["status"] == "confirmed"]


def dearest():
    _, sales = wv.load()
    return sorted(sales, key=lambda r: (-r["m"], r["slug"]))[:N]


def test_each_of_the_dearest_sales_was_read_on_its_scan():
    seen = {r["slug"] for r in seen_rows() if r["marks"]}
    unread = [f'{r["slug"]} ({r["m"]:,.0f} marks)' for r in dearest() if r["slug"] not in seen]
    assert not unread, f"read these sums on their scans into {wmp.SEEN}: {unread}"


def sum_of(text: str):
    """The first sum the readers read in `text`, in marks, or None."""
    m = wmp.SUM.search(wmp.ocr_money(text))
    return (wmp.pence(m.group(0)) or 0) / 160 if m else None


def test_the_series_holds_no_sum_its_scan_corrected():
    # An entry holds more than one sum (a ward's price, the half mark paid in the hanaper for its confirmation, a
    # yearly render), and a sum read on its scan need not be the price: so the series must hold no price that is a
    # corrected sum as it was misread, whichever sum the reading was of.
    sales = {r["slug"]: r["m"] for r in wv.load()[1]}
    wrong = []
    for r in seen_rows():
        was, now = sum_of(r["read"]), sum_of(r["printed"])
        if r["slug"] in sales and was is not None and now != was and abs(sales[r["slug"]] - was) <= 0.01:
            wrong.append((r["slug"], sales[r["slug"]], r["read"], r["printed"]))
    assert not wrong, f"the series still holds a sum its scan corrected: {wrong}"


def test_each_of_the_dearest_holds_a_sum_its_scan_prints():
    printed = {}
    for r in seen_rows():
        if r["marks"]:
            printed.setdefault(r["slug"], []).append(float(r["marks"]))
    wrong = [(r["slug"], r["m"], printed.get(r["slug"])) for r in dearest()
             if not any(abs(r["m"] - v) <= 0.01 for v in printed.get(r["slug"], []))]
    assert not wrong, f"the series and the scan disagree: {wrong}"


def test_a_sum_read_on_the_scan_is_put_as_printed():
    seen = {"s": [("fine of 8300 marks", "fine of 300 marks"), ("the 8,000", "the 3,000")], "t": [("x", "x")]}
    assert wmp.as_printed("s", "for a  fine of 8300 marks,\nof the 8,000 and the 8,000", seen) == \
        "for a fine of 300 marks, of the 3,000 and the 8,000"
    assert wmp.as_printed("t", "x  y", seen) == "x y"
    assert wmp.as_printed("u", "fine of 8300 marks", seen) == "fine of 8300 marks"


def test_only_a_confirmed_reading_is_applied(tmp_path):
    p = tmp_path / "seen.csv"
    p.write_text("slug,leaf,read,printed,marks,status,decided_by,note\n"
                 "a,1,8300 marks,300 marks,300,confirmed,x,\n"
                 "b,1,8000 marks,3000 marks,3000,proposed,,\n", encoding="utf-8")
    assert wmp.seen_sums(str(p)) == {"a": [("8300 marks", "300 marks")]}


def test_a_printed_fraction_is_part_of_its_sum():
    # The OCR read every ½, ¼ and ¾ as a figure ("54 marks" for 5½); a sum is put as printed through the ledger.
    assert wmp.pence("5½ marks") == 880
    assert wmp.pence("½ mark") == 80
    assert wmp.pence("637½ marks") == 102000
    assert wmp.pence("3,028l. 18s. 7½d.") == 726944        # a part of a penny to the nearest penny
    assert wmp.pence("122l. 18s. 4d.") == 29500
    assert [m.group(0) for m in wmp.SUM.finditer("For 5½ marks paid in the hanaper")] == ["5½ marks"]


def test_every_sum_read_on_its_scan_prints_a_sum_the_readers_read():
    # A running head read into an entry, or words the readers mended into money ("[by misadventure ?]." read "7]."),
    # is put as printed to take a false sum out of the prices.
    unread = [r["slug"] for r in seen_rows() if "running head" not in r["note"]
              and not r["note"].startswith("no money") and not wmp.SUM.search(wmp.ocr_money(r["printed"]))]
    assert not unread, f"no sum read in what these print: {unread}"


def test_a_split_word_is_still_a_list_of_a_lords_rights():
    assert wmp.read_entry(RECOGNISANCE, "close")["what"] == ""


def test_a_price_paid_within_years_is_no_yearly_farm():
    from scripts import what_the_rolls_price as first
    r = wmp.read_entry(MOWBRAY, "fine")
    assert (r["what"], r["pence"], r["yearly_pence"]) == ("marriage", 480000, None)
    assert first.price(MOWBRAY) == (480000, False)
    assert first.price(MOWBRAY.replace("within the next 3 years, to wit,", "rendering"))[1] is True
