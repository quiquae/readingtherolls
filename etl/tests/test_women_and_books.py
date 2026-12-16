"""The reader of `scripts/women_and_books.py`, on entries that once misled it.

Each test is one misreading found while its classes were read by hand
(docs/WOMEN_AND_BOOKS_2026-11-18.md, "How it was checked"), or a case the
reader must keep."""
from scripts import women_and_books as wb


def test_a_ravished_womans_primer_is_hers():
    got = wb.read("Pardon, at the supplication of William de Horbury, clerk of Chancery, to Thomas Horde, esquire, of "
                  "Northwode, for ravishing Juliana Rous daughter of Thomas Rous, robbing her of a primer, a horse and "
                  "other goods and chattels of Robert Kendale, knight, and for escaping from prison.")
    assert got["tied"] and "primer" in got["book_words"] and "Juliana" in got["women"]
    assert "owner" in got["ties"] and "stolen" in got["ties"]


def test_a_birth_written_in_the_missal_is_a_record():
    got = wb.read("Richard de Tutesham, aged 40 years and more, agrees, and knows it because he was present in the said "
                  "church on the day that the said Isabel was baptized, and at the request of Sir Auger, then vicar of "
                  "the church, godfather of the said Isabel, he wrote in the missal the day and year of her birth.")
    assert got["tied"] and got["tie"] == "record"


def test_libris_in_the_latin_rolls_is_pounds():
    assert wb.read("Dominus rex commisit Marie uxori Roberti de Curtenay manerium de Sedbergh pro xx libris quas "
                   "annuatim ad Scaccarium percipere consuevit.") is None


def test_a_church_of_st_mary_is_no_woman():
    got = wb.read("the abbot of St. Mary Graces by the Tower of London, and his men, lands, vessels, jewels, books, "
                  "vestments, things and possessions.")
    assert got is not None and got["tied"] is False


def test_the_printers_to_the_queen_are_the_back_matter():
    assert wb.read("London: Printed by Eyre and Spottiswoode, Printers to the Queen's most Excellent Majesty. For Her "
                   "Majesty's Stationery Office.") is None


def test_a_surname_after_de_is_no_woman():
    got = wb.read("Eodem modo scribitur de centum libros quos ipsi episcopi liberaverunt Galfrido de Lucy.")
    assert got is not None and got["tied"] is False
