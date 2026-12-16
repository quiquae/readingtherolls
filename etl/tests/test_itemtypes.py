"""Act-type classification: keyword rules, plural tolerance, phrase fallbacks,
and cross-entry 'The like' inheritance (the recovery of the old 'other' bucket).
"""
from etl import itemtypes as it


def c(text, prev=None):
    return it.classify(text, prev)[0]


def test_keyword_rules_singular_and_plural():
    # plural forms used to silently fall through to 'other'
    assert c("Pardon to John for the death of Hugh.") == "pardon"
    assert c("Licences for the alienation in mortmain.") == "licence"
    assert c("Protections in Ireland for Geoffrey de Caumville.") == "protection"
    assert c("Appointments of justices of oyer and terminer.") == "appointment"
    assert c("Confirmations of charters to the abbey.") == "confirmation"
    assert c("Restoration of the temporalities of Chertsey Abbey.") == "restitution"


def test_letters_of_attorney_phrase_fallback():
    # the appointment-of-attorneys formula leads with the grantee's NAME, so it
    # only matches the phrase fallback, not a line-initial keyword.
    assert c("Theobald de Verdun, staying in England, has letters nominating "
             "John his attorney in Ireland.") == "letters"
    assert c("John de Mautravers and Eleanor his wife have letters nominating "
             "Robert Lovel their attorney.") == "letters"
    assert c("She also has like letters nominating the same persons as her "
             "attorneys.") == "letters"


def test_conge_delire_phrase_fallback_beats_letters():
    # 'bringing news of the death' is a licence to elect even though the text
    # also says 'has letters' — election must win over letters.
    txt = ("Andrew, canon of Elphin, bringing news of the death of the late "
           "bishop, has letters of licence to elect.")
    assert c(txt) == "election"


def test_the_like_inherits_antecedent():
    assert it.classify("The like for the city of York.", "letters") == (
        "letters", "inherited")
    assert it.classify("The same to Thomas.", "pardon") == ("pardon", "inherited")
    # no antecedent: an elliptical 'The like' with no formula falls back to other
    assert c("The like for the town of Oxford.", None) == "other"


def test_ordinary_prose_is_not_misclassified():
    # the guard against the old 'King bug' family of false positives
    assert c("Notification that the king has acquitted the executors.") == \
        "notification"
    assert c("To the sheriff of York. Order to make proclamation.") == "order"


def test_election_is_a_public_type():
    # the new code must be wired into the public vocabulary
    assert it.TYPE_LABELS.get("election") == "Licence to elect"


class TestAddressedFormula:
    def test_act_named_after_the_addressee_is_classified(self):
        from etl.itemtypes import classify
        cases = {
            "To Thido de Varesio. Provision of a canonry.": "provision",
            "To T. de B., rector of Chelmesforde. Dispensation to hold.": "dispensation",
            "To Master R., papal chaplain. Indult to receive.": "indult",
            "To the abbot of X. Faculty to absolve.": "faculty",
        }
        for text, code in cases.items():
            got, src = classify(text, None)
            assert got == code and src == "address-formula", text

    def test_english_chancery_shapes_are_untouched(self):
        from etl.itemtypes import classify
        assert classify("Grant to John of a market.", None)[0] == "grant"
        assert classify("To the sheriff of Kent. Order to deliver.", None)[0] == "order"
        assert classify("Pardon to William.", None)[0] == "pardon"

    def test_an_address_with_no_known_act_stays_unclassified(self):
        from etl.itemtypes import classify
        assert classify("To John de Lewes, rector. Whereas lately.", None)[0] == "other"

    def test_a_chancery_act_after_a_named_addressee(self):
        # the biggest single hole: an order addressed to a PERSON matched no
        # rule ("To the …" only covers an office), so 19,000 close-roll orders
        # sat in `other`
        assert c("To John Carneles escheator in Norhamptonshire. Order to take"
                 " of Katherine who was wife of Thomas Dengayn tenant in chief"
                 " an oath that she shall not marry without licence.") == "order"

    def test_the_addressed_act_word_outranks_the_bare_order_rule(self):
        # "To the …" alone used to call every one of these an order
        assert c("To the sheriffs, and all other bailiffs, ministers, and"
                 " king s subjects. Writ of aid in favour of the said sheriff,"
                 " or those whom he shall depute.") == "writ"
        assert c("To the justices of the Bench. Notification that Willian atte"
                 " Wode and Matilda Pereles came before the king.") == \
            "notification"

    def test_an_act_word_in_a_citation_is_not_the_act(self):
        # the editors' source note closes the entry: "Writs" there is a title
        assert c("To the abbot and convent of Whiteby. Request that they will"
                 " lend the king 100/., in crder to resist the threatened"
                 " invasion of the Scctch marches by Robert de Brus and his"
                 " adherents. [Federa; Parl. Writs. ]") == "order"

    def test_a_run_on_entry_is_not_typed_by_its_second_act(self):
        # the entry opens with its own act (a power the classifier has no rule
        # for). Reading past it to the presentation that follows would file the
        # whole entry under the wrong one, so it stays unclassified.
        assert c("Power to Philip de Wylegheby, king's clerk, escheator beyond"
                 " Trent, to sell all custodies and marriages in his bailiwick"
                 " not over the value of 20/. Presentation of John de Harderne"
                 " to the church of Lympelesham in the diocese of Bath.") == \
            "other"


    def test_an_address_closed_by_an_ocr_comma_still_defers_the_act(self):
        assert c("To the same, Faculty to confer the office of notary public"
                 " on two persons.") == "faculty"

    def test_after_a_bare_name_a_comma_is_only_a_comma(self):
        # the act here is the attorney's letters; the protection belongs to the
        # next act run on into the same entry
        assert c("Richard de Barry, staying in England, has letters nominating"
                 " David Carreu and Thomas son of Maurice his attorneys in all"
                 " courts in Ireland one year, Protection, with clause"
                 " nolumus, for John de Balne, for one year.") == "letters"


class TestRecognisance:
    def test_the_debtor_sentence_is_a_recognisance(self):
        assert c("George de Castello acknowledges that he owes to Robert de"
                 " Harewedon, parson of the church of Thyngden, 100 marks; to"
                 " be levied, in default of payment, of his lands and chattels"
                 " in the county of Northampton.") == "recognisance"

    def test_the_printed_act_noun_is_the_same_act(self):
        # the later volumes print the noun instead of the sentence
        assert c("Walter Scarle to Queen Philippa. Recognisance for 20I., to be"
                 " levied, jn default of payment, of his lands and chattels in"
                 " Roteland.") == "recognisance"

    def test_a_recognisance_recited_later_does_not_claim_the_entry(self):
        # the first act is the attorney's appointment, the recognisance is what
        # the attorney is sent to prosecute
        assert c("Thomas West puts in his place Theobald Portjoie to prosecute"
                 " a recognisance for 130 marks made to him in chancery by"
                 " Ralph Bygot.") == "letters"

    def test_recognisance_is_a_public_type(self):
        assert it.TYPE_LABELS.get("recognisance") == "Recognisance"


class TestPapalActWordsAtTheHead:
    def test_the_register_act_nouns_are_read_line_initially(self):
        # these were reachable only after an addressee, so a register that
        # leads with the act word fell through to `other`
        cases = {
            "Indult to Lambert, son of Nigel Cambii of Florence, canon of"
            " Southwell, to hold a prebend of the same.": "indult",
            "Faculty to Andrew, prior of Winchester, to contract a loan of"
            " 100l. to meet expenses.": "faculty",
            "Reservation to the apostolic see of the provision to the see of"
            " Worcester, void by the death of bishop Walter, at Amiens.":
                "provision",
            "Collation of Richard de Bures, king's clerk, to the portion of"
            " the tithes.": "provision",
            "Relaxation of a year and forty days of enjoined penance to"
            " penitents who shall visit the church of St. Paul, London.":
                "respite",
            "Rehabilitation, at the king s resquest, of Master Roger de"
            " Mortuomari, M.A.": "restitution",
        }
        for text, code in cases.items():
            assert c(text) == code, text


class TestOcrDamage:
    def test_mangled_inspeximus_spellings(self):
        # 110+ spellings of one word; "and confirmation" is what identifies it
        assert c("Inspecimus and confirmation of a charter of William Wryght,"
                 " wexchaundeler, and Joan his wife.") == "inspeximus"
        assert c("Insperimus and confirmation of letters patent.") == \
            "inspeximus"
        assert c("Jnspeximus and confirmation of a grant.") == "inspeximus"

    def test_a_word_that_is_not_inspeximus_keeps_its_own_type(self):
        assert c("Ratification and confirmation of the estate of John.") == \
            "ratification"
        assert c("Exemplification and confirmation of a charter.") == \
            "exemplification"

    def test_scan_furniture_before_the_formula(self):
        # the printed rule reads as an underscore or a dash
        assert c("_ To the sheriffs of London.") == "order"
        assert c("_ Grant, for life, to John Clayton, page of the buttery, of"
                 " a messuage in Holbourn, co. Middlesex, worth 24s.") == "grant"
        assert c("- Presentation of Walter Peytwyn, clerk, to the parish"
                 " church of St. Giles.") == "presentation"
        assert c(". Grant to John of a market.") == "grant"

    def test_a_leading_entry_number_is_kept(self):
        # digits are NOT scan noise: the inquisitions are identified by them
        assert c("1. Joun pe wa Lynne. Writ, 10 Dec. 1 Edw. I. Somerset. Ing."
                 " Monday after St. Hilary, 1 Edw. I. A certain bedelry.") == \
            "inquisition"


class TestInquisitionPostMortem:
    def test_the_numbered_writ_and_inquest_heading(self):
        assert c("2. JoHN DE LA Tor. Writ, on the complaint of Walter de la"
                 " Linde that the subescheator had ejected him from the"
                 " wardship of a tenement in Berewik, co. Dorset. Inq.") == \
            "inquisition"

    def test_an_ordinary_numbered_line_is_not_an_inquisition(self):
        assert c("1. 891 by reason of Roger s death, and to deliver to her the"
                 " issues received thence.") == "other"


def test_conge_delire_covers_cession_as_well_as_death():
    assert c("Robert de Lincoln, canon of Osolveston, bringing news of the"
             " cession of Ivo, his abbot, has letters of licence to elect.") \
        == "election"


def test_conge_delire_only_counts_when_it_opens_the_entry():
    # the phrase 2,000 characters into a run-on entry belongs to a later act
    tail = "The king has granted many things. " * 12
    assert c(tail + "Andrew, canon of Elphin, bringing news of the death of"
             " the late bishop, has letters of licence to elect.") == "other"


def test_attorney_put_in_place_is_letters():
    assert c("Thomas Beauflur puts in his place Thomas de Evesham and Nicholas"
             " de Oxon ia] to seek and receive in chancery 72/.") == "letters"
    assert c("Ellen, late the wife of Alexander de Bradeford, tenant in chief,"
             " puts in her place Thomas de Everyngham to sue and receive her"
             " dower.") == "letters"


class TestActSegmentation:
    """The one splitter (itemtypes.split_spans), read against real corpus text.

    Every case below was found by reading entries the splitter had cut, not by
    imagining what it might do. The over-splits are the important ones: a false
    boundary makes two false records out of one true one, where a missed
    boundary only leaves two true records together.
    """

    def test_a_block_of_several_acts_is_cut_into_them(self):
        block = ("Mandate to the treasurer and barons of the Exchequer touching"
                 " the peace. The like to the sheriff of York. Grant to William"
                 " de Kaynesham of the manor of Penbeher. Pardon of the trespass"
                 " of Hugh de Strubbi.")
        acts = it.split_acts(block)
        assert [a.split(",")[0].split()[0] for a in acts] == [
            "Mandate", "The", "Grant", "Pardon"]

    def test_prose_with_no_internal_formula_stays_one_act(self):
        prose = ("Acknowledgment of the receipt from Llewellin son of Griffith"
                 " of 3,000 marks for the Christmas term, tested by the"
                 " archbishop of York.")
        assert it.split_acts(prose) == [prose]

    def test_an_address_keeps_the_command_it_addresses(self):
        # a close-roll writ is "To [addressee]. Order to [do X]." — ONE act
        for writ in [
            "To A. archbishop of York. Order to deliver the temporalities.",
            "To the sheriff of Gloucester. Mandate to make proclamation.",
            "To the treasurer and chamberlains. Writ of liberate for 100l.",
        ]:
            assert it.split_acts(writ) == [writ]

    def test_an_addressee_named_in_person_is_pulled_back_to_its_own_act(self):
        # only "Order" is a boundary word, so an addressee named rather than
        # titled was left on the END of the writ above: six writs on one
        # membrane came out with five addressees attached to the wrong one.
        text = ("To Master R. de Clifford, escheator this side Trent. Order to"
                " put Ralph le Usser in the king's service. To Walter de Kancia,"
                " keeper of the manor of Ryngewode. Order to deliver the manor"
                " to N. bishop of Winchester.")
        acts = it.split_acts(text)
        assert len(acts) == 2
        assert acts[1].startswith("To Walter de Kancia")

    def test_a_latin_letter_keeps_its_rubric_and_its_salutation(self):
        # the Latin volumes print rubric, then address, then command, and all
        # three are boundary words: one act was coming out as three items
        text = ("De conductu . Rex omnibus baillivis et fidelibus suis has"
                " litteras inspecturis, salutem. Sciatis nos suscepisse in"
                " salvum conductum nostrum Reginaldum, regem de Man.")
        assert it.split_acts(text) == [text]

    def test_a_latin_rubric_stays_with_the_mandate_it_titles(self):
        text = ("De damis datis .—Mandatum est custodi foreste de Roteland quod"
                " faciat habere Ricardo comiti xl. damas vivas de dono regis.")
        assert it.split_acts(text) == [text]

    def test_two_latin_letters_in_one_entry_still_separate(self):
        text = ("De electione Elyensi. Rex omnibus militibus salutem. Sciatis"
                " nos electioni facte de J. abbate favorem adhibuisse. Teste ut"
                " supra. De fuga et utlageria. Rex omnibus baillivis salutem."
                " Sciatis nos perdonasse Benedicto fugam quam fecit.")
        acts = it.split_acts(text)
        assert len(acts) == 2 and acts[1].startswith("De fuga")

    def test_a_vacated_note_never_opens_an_act(self):
        # it is the clerk's later note ON the act above it. Cutting there tore
        # the annotation off its act and cut printed lists of pardons in half.
        text = ("Mandate to the sheriff of Northumberland to buy wheat. By K."
                " Vacated because surrendered and cancelled .")
        assert it.split_acts(text) == [text]
        assert not it.BOUNDARY_RE.match("Vacated because surrendered .")
        # but an item that IS only the note still classifies as one
        assert it.classify("Vacated because otherwise below .", None)[0] == "note"

    def test_an_inquisition_heading_stays_with_its_writ(self):
        # the printed IPM is "622. SIBYL DE LA GRAVE." then the writ that
        # opened the inquest: severing them left the writ anonymous
        text = ("284. Joun pE HonEworTH. Writ, 3 November, 23 Edward III."
                " Norfolk. Inq. taken at Holt. A messuage held in chief.")
        assert it.split_acts(text) == [text]

    def test_no_cut_inside_an_editors_bracketed_citation(self):
        text = ("Mandate to the sheriff of Lancaster to be ready with his posse."
                " [ Parl. Writs. : vol. i. p. 301.] The like to Thomas de"
                " Multon.")
        acts = it.split_acts(text)
        assert len(acts) == 2 and acts[0].endswith("301.]")

    def test_a_recognisance_keeps_the_parties_it_is_between(self):
        text = ("Richard Palmere to Matthew de Sotheworth. Recognisance for"
                " 40l., to be levied etc. in Essex.")
        assert it.split_acts(text) == [text]

    def test_a_to_clause_before_some_other_act_is_not_a_party_line(self):
        # "… to Robert de Watevill; for a fine." is the tail of the respite
        # above, not the parties of the grant below
        text = ("The like, for three years from SS. Peter and Paul, to Robert de"
                " Watevill; for a fine. Grant, for life, to W. bishop of Ely of"
                " his amercements.")
        acts = it.split_acts(text)
        assert len(acts) == 2 and acts[1].startswith("Grant")

    def test_an_abbreviation_inside_the_address_does_not_hide_it(self):
        # the calendars abbreviate inside an address ("… in co. Middlesex."),
        # and every one of those stops looks like a sentence end, so the
        # nearest candidate start was only the tail of the address
        text = ("Memorandum that Cicely came into chancery. To Master Robert de"
                " Seyton, and his fellows, justices late in eyre for common"
                " pleas in co. Middlesex. Order to deliver the goods of Hugh"
                " son of Laurence de Brok.")
        acts = it.split_acts(text)
        assert len(acts) == 2 and acts[1].startswith("To Master Robert")

    def test_a_long_inquisition_heading_still_keeps_its_writ(self):
        # the editors print the tenant's descent in the heading, which puts it
        # far past the length a Latin rubric is allowed
        text = ("41. Joun pr Burpeteys, knight (chivaler), son AND HEIR OF JOHN"
                " DE BuRpDELEYS, who held of the king in chief, a minor in the"
                " king's wardship. Writ, 20 August, 21 Edward III. Cambridge."
                " Inq. taken at Cambridge.")
        assert it.split_acts(text) == [text]

    def test_a_latin_letter_is_not_cut_at_its_own_next_paragraph(self):
        # "Quia" and "Cum" open an act AND open the next paragraph of the act
        # already running. The resumptive particle after them points back at
        # what was just said, so it can only be a continuation.
        letter = ("Rex L. Dublinensi archiepiscopo, salutem. Duximus"
                  " significandum quod sani sumus. Quia etiam magnates nostri"
                  " Hibernie nichil nobis fecerunt adhuc de auxilio ab eis"
                  " petito. Cum igitur ad optinenda predicta auxilia consilium"
                  " vestrum valde possit esse necessarium, paternitatem vestram"
                  " rogamus attentius. Teste ut supra.")
        assert it.split_acts(letter) == [letter]
        # but "Quia" opening an act of its own still cuts
        two = (letter + " De tradendo in ballium .—Quia rex intellexit per"
               " inquisitionem quod Nicholaus rettatus est odio et atia.")
        assert len(it.split_acts(two)) == 2

    def test_a_warranty_belongs_to_the_act_it_warrants(self):
        # "Per eundem P." names who warranted the act ABOVE it, so it must not
        # be carried down onto the rubric of the act below
        text = ("Mandatum est P. de Rivall' quod habere faciat Engelardo xx."
                " fusta ad focum suum, de dono regis. Teste ut supra. Per eundem"
                " P. De quercubus datis .—Mandatum est eidem P. quod faciat"
                " habere probis hominibus c. quercus.")
        acts = it.split_acts(text)
        assert len(acts) == 2
        assert acts[0].rstrip().endswith("Per eundem P.")
        assert acts[1].startswith("De quercubus")

    def test_the_endorsement_dash_does_not_glue_the_next_act_on(self):
        text = ("Pardon to Robert le Hert for the death of Thomas. By p.s.-"
                " Presentation of John Gryme to the church of Ludham.")
        acts = it.split_acts(text)
        assert len(acts) == 2 and acts[1].startswith("Presentation")

    def test_spans_cover_the_whole_text_and_slice_it_exactly(self):
        # entry_items IS the entry text on the entry page, so a gap between
        # two spans would delete words from the site
        for text in [
            "",
            "   ",
            "Grant to A of the manor. Pardon to B of his trespass.",
            "  [Wolston.] Safe-conduct for Ralph de Walecote. By p.s. [3159.] ",
            "To A. Order to do X. To B. Mandate to do Y.",
        ]:
            spans = it.split_spans(text)
            if not spans:
                assert not text.strip()
                continue
            assert spans[0][0] == 0 and spans[-1][1] == len(text)
            assert all(spans[i][1] == spans[i + 1][0]
                       for i in range(len(spans) - 1))
            assert "".join(text[s:e] for s, e in spans) == text

    def test_a_fragment_is_kept_not_dropped(self):
        # the marginal place the print sets before the act, and the editors'
        # source note after it, are short: both must survive somewhere
        text = "[Wolston.] Safe-conduct for Ralph de Walecote. By p.s. [3159.]"
        assert it.split_acts(text) == [text]

    def test_a_run_of_marginal_rubrics_does_not_add_up_to_an_act(self):
        # "Pro rege." and "De vinis .—" are both marginal rubrics on the writ
        # below them. Neither is an act, but together they clear the length
        # floor, and they used to stand as an act nobody enrolled.
        text = ("Mandatum est ballivo quod faciat habere eidem xx. matrices"
                " braemias. Teste ut supra. Pro rege. De vinis .—Mandatum est"
                " camerario London' quod faciat habere unum dolium vini.")
        acts = it.split_acts(text)
        assert len(acts) == 2
        assert acts[1].startswith("Pro rege. De vinis")
        assert "camerario" in acts[1]


def test_the_ocr_parser_and_the_corpus_split_the_same_text_alike():
    """etl.aalt.parse_calendar still keeps a private copy of this splitter.

    Until it delegates to itemtypes.split_acts (a three-line change in that
    file), this pins the two to the same act COUNT so they cannot drift. The
    shared one additionally keeps the short fragments the OCR parser drops,
    which is why the texts are not compared.
    """
    from etl.aalt.parse_calendar import split_acts as ocr_split
    for text in [
        "Grant to A of the manor. Pardon to B of his trespass.",
        "To the sheriff of Gloucester. Mandate to make proclamation.",
        "Mandate to the treasurer touching the peace. The like to the sheriff"
        " of York. Grant to William de Kaynesham of the manor of Penbeher.",
        "Acknowledgment of the receipt from Llewellin son of Griffith of 3,000"
        " marks for the Christmas term.",
        "Pardon to Robert le Hert for the death of Thomas. By p.s.-"
        " Presentation of John Gryme to the church of Ludham.",
    ]:
        assert len(it.split_acts(text)) == len(ocr_split(text)), text
