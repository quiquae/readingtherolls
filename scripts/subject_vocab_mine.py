#!/usr/bin/env python3
"""Mine a candidate subject vocabulary out of the entry text itself.

WHY THIS EXISTS, AND WHY IT DOES NOT USE THE INDEX

`docs/superpowers/specs/2026-09-18-tag-corpus-repair-design.md` measured that the
printed index and the entry text are different vocabularies: 958 entries contain
"homicide" and NO editor ever used it as a head (0.0% overlap); chirograph 0.0%;
usury 2.7%; jews 5.1%. So the 6,108 index heads cannot seed, train or validate a
subject vocabulary. This script therefore reads only `entries.entry_text` and
proposes terms in the text's own language, for a human to cut down.

WHAT IT MEASURES, AND WHY FREQUENCY IS NOT THE POINT

The old gate (`data/aalt/entry_text_tag_candidates.csv`) kept a term if it was
neither too common nor too rare. That was wrong twice over: rarity is precision
(treason at 0.02% is ~117 entries and is exactly what a historian searches), and
frequency was standing in for ABOUTNESS. "Commission of the peace to enquire
touching homicides, robberies and other felonies" contains `homicide` and is
about appointing justices.

So for every candidate this reports, besides the raw count:

  early      share of hits where the first occurrence falls in the first 120
             characters -- i.e. inside the operative clause, not the recitals.
  framed     share of hits where the occurrence sits in an enumerating or
             commissioning frame ("touching ...", "and other felonies",
             "oyer and terminer"), which is the signature of a mention.
  titlecase  share of hits where the occurrence is capitalised mid-sentence.
             For the occupation branch this is the surname test: `Taillour`,
             `Parker`, `Smyth`, `Cook` are overwhelmingly people, not trades.
  actmix     the three commonest `primary_type` values among the hits, so a
             term that only ever fires on commissions is visible as such.

None of these is an aboutness oracle -- the spec is explicit that no such oracle
is available from the index -- but each is a measured, checkable signal, and the
judgement of what to keep stays with the owner.

    python3 scripts/subject_vocab_mine.py --db data/rolls_public_demo.db \
        --out data/aalt/subject_vocabulary_draft.csv

Output rows are proposals. Nothing is written to entry_tag and no schema changes.
"""
from __future__ import annotations
import argparse, collections, csv, os, re, sqlite3, sys, time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORD = re.compile(r"[a-z][a-z']*")
WINDOW = 120  # characters, the proximity window scripts/proximity_fix.py settled on
# An OCR'd back-of-book index page is ingested as an "entry". There are only ~699
# of them in 584,660, but they run to 25,000 words and mention nearly every term
# in the vocabulary, so they hijacked the "merely mentioned" sample for almost
# every row before this guard existed. Same signature etl.backmatter uses:
# cross-references and running heads.
SEE = re.compile(r"\bsee\b")
CONT = re.compile(r"\bcont\b|general index|index of|— cont|-cont")


def is_back_matter(low: str, words: int) -> bool:
    if words < 60:
        return False
    n_see = len(SEE.findall(low))
    return n_see >= 3 or (CONT.search(low) is not None and n_see >= 1)
# Frames that mark an occurrence as enumerated / recited rather than operative.
FRAME_BEFORE = ("touching", "enquire", "inquire", "terminer", "as well as",
                "commission ", "to hear and", "concerning ", "relating to")
FRAME_AFTER = ("and other", "or other", ", and of", ", robberies", ", felonies",
               "and of other")

# ---------------------------------------------------------------------------
# The candidate vocabulary.
#
# (facet, parent, term, forms)
#   forms  -- '|'-separated. A form containing a space is matched as a phrase in
#             the lowercased text, gated on its longest word so the phrase scan
#             only runs where it can possibly hit. A form ending in '*' is
#             expanded against `word_vocab` (the corpus's own 422,992 word types)
#             so inflections and settled OCR variants come from the data, not
#             from a guess. `a~b` requires both substrings within 120 characters
#             of each other -- the proximity window `scripts/proximity_fix.py`
#             settled on, because bare co-occurrence matches "cattle on the
#             king's highway".
#
# Facets are the ones the owner chose in the 2026-08-19 design §3. Act type and
# place already exist and are deliberately absent.
# ---------------------------------------------------------------------------
TERMS: list[tuple[str, str, str, str]] = [
    # ================= SUBJECT :: land and tenure =========================
    ("subject", "land-tenure", "manor", "manor|manors|manerio|manerium|manerii"),
    ("subject", "land-tenure", "messuage", "messuage|messuages|meffuag|meffuages|mefs"),
    ("subject", "land-tenure", "carucate-bovate-virgate", "carucate|carucates|bovate|bovates|bovat|virgate|virgates"),
    ("subject", "land-tenure", "toft-croft", "toft|tofts|croft|crofts"),
    ("subject", "land-tenure", "meadow-pasture", "meadow|meadows|pasture|pastures|prati|pratum"),
    ("subject", "land-tenure", "wood-underwood", "wood|woods|underwood|bosco|boscum"),
    ("subject", "land-tenure", "arable", "arable"),
    ("subject", "land-tenure", "marsh-moor-waste-ground", "marsh|marshes|moor|marisco"),
    ("subject", "land-tenure", "mill", "mill|mills|molendin*"),
    ("subject", "land-tenure", "fishery-weir", "fishery|fisheries|weir|weirs"),
    ("subject", "land-tenure", "seisin", "seisin|seisinam|saisinam|saisina"),
    ("subject", "land-tenure", "livery-of-seisin", "livery of seisin|livery of lands|livery of the lands"),
    ("subject", "land-tenure", "homage-and-fealty", "homage|fealty"),
    ("subject", "land-tenure", "knights-fee", "knight's fee|knights fee|knight's fees|fees of knights"),
    ("subject", "land-tenure", "socage", "socage"),
    ("subject", "land-tenure", "serjeanty", "serjeanty|serjeantry"),
    ("subject", "land-tenure", "burgage", "burgage"),
    ("subject", "land-tenure", "frankalmoin", "almoin|frankalmoin|frank almoin|free alms"),
    ("subject", "land-tenure", "tenure-in-chief", "in chief|in capite|of the king in chief"),
    ("subject", "land-tenure", "villeinage", "villein|villeins|villenage|nativus|nativi|bondmen"),
    ("subject", "land-tenure", "demesne", "demesne|demesnes"),
    ("subject", "land-tenure", "fee-simple", "fee simple|in fee simple"),
    ("subject", "land-tenure", "fee-tail-entail", "fee tail|in tail|entailed|the tail"),
    ("subject", "land-tenure", "grant-for-life", "for life|for the term of his life|for term of life"),
    ("subject", "land-tenure", "remainder-reversion", "remainder|remainders|reversion|reversions"),
    ("subject", "land-tenure", "dower", "dower|dowry|dotem"),
    ("subject", "land-tenure", "curtesy", "courtesy of england|curtesy"),
    ("subject", "land-tenure", "wardship", "wardship|wardships|ward of the king|in ward"),
    ("subject", "land-tenure", "minority-of-heir", "minority|nonage|under age|within age"),
    ("subject", "land-tenure", "marriage-of-heir", "marriage of the heir|with the marriage|and marriage of"),
    ("subject", "land-tenure", "relief-heriot", "relief of|heriot|his relief"),
    ("subject", "land-tenure", "escheat", "escheat|escheats|escaeta"),
    ("subject", "land-tenure", "forfeiture-to-crown", "forfeiture|forfeitures|forfeited"),
    ("subject", "land-tenure", "inquisition-post-mortem", "post mortem|inquisition taken|inquisitions taken"),
    ("subject", "land-tenure", "proof-of-age", "proof of age|proof of his age|of full age"),
    ("subject", "land-tenure", "extent-valuation", "extent|extended|extents"),
    ("subject", "land-tenure", "partition-purparty", "purparty|pourparty|parcener*|partition"),
    ("subject", "land-tenure", "quitclaim", "quitclaim*|quit-claim|quietum clamavit"),
    ("subject", "land-tenure", "feoffment-and-uses", "feoffment|feoffments|enfeoff*|feoffee*"),
    ("subject", "land-tenure", "alienation-licence", "alienation|alienate|alienated|to alienate"),
    ("subject", "land-tenure", "mortmain", "mortmain"),
    ("subject", "land-tenure", "ad-quod-damnum", "ad quod damnum|quod damnum"),
    ("subject", "land-tenure", "exchange-of-lands", "in exchange|exchange of lands|by way of exchange"),
    ("subject", "land-tenure", "lease-and-farm", "at farm|to ferm|at ferm|demise|demised|firmam"),
    ("subject", "land-tenure", "rent-charge-annuity", "rent-charge|yearly rent|annuity|annuities"),
    ("subject", "land-tenure", "common-of-pasture", "common of pasture|common pasture|rights of common"),
    ("subject", "land-tenure", "enclosure-assart", "assart|assarts|enclose|enclosed|enclosure|enclosures|approvement"),
    ("subject", "land-tenure", "free-warren", "free warren|warren|warrens"),
    ("subject", "land-tenure", "park-and-chase", "park|parks|parco|chace|chaces|chase of"),
    ("subject", "land-tenure", "advowson-as-property", "advowson|advowsons"),
    ("subject", "land-tenure", "scutage", "scutage|scutagio"),
    ("subject", "land-tenure", "cornage-and-customary-dues", "cornage|castle-guard|castle guard"),
    ("subject", "land-tenure", "waste-of-wardship", "waste|wastes|destruction of the woods"),
    ("subject", "land-tenure", "boundaries-perambulation", "perambulation|bounds|metes and bounds"),

    # ================= SUBJECT :: ecclesiastical ==========================
    ("subject", "ecclesiastical", "benefice", "benefice|benefices|beneficium"),
    ("subject", "ecclesiastical", "advowson", "advowson|advowsons|right of presentation"),
    ("subject", "ecclesiastical", "presentation-to-church", "presentation of|presented to the church|to the church of"),
    ("subject", "ecclesiastical", "voidance-vacancy", "voidance|void|vacant|vacancy"),
    ("subject", "ecclesiastical", "temporalities", "temporalities|temporalia"),
    ("subject", "ecclesiastical", "spiritualities", "spiritualities|spiritualia"),
    ("subject", "ecclesiastical", "appropriation-of-church", "appropriation|appropriate the church|appropriated"),
    ("subject", "ecclesiastical", "vicarage", "vicarage|vicarages"),
    ("subject", "ecclesiastical", "rectory", "rectory|rectories"),
    ("subject", "ecclesiastical", "prebend-canonry", "prebend|prebends|prebendal|canonry|canonries"),
    ("subject", "ecclesiastical", "chantry-and-obits", "chantry|chantries|obit|for his soul|for the souls"),
    ("subject", "ecclesiastical", "tithes", "tithe|tithes|decimas"),
    ("subject", "ecclesiastical", "pension-from-church", "pension|pensions"),
    ("subject", "ecclesiastical", "papal-provision", "provision|provisions|provided to"),
    ("subject", "ecclesiastical", "indult", "indult|indults"),
    ("subject", "ecclesiastical", "dispensation", "dispensation|dispensations|dispense"),
    ("subject", "ecclesiastical", "defect-of-birth", "defectu|defect of birth|illegitimacy|born of"),
    ("subject", "ecclesiastical", "plurality-and-non-residence", "plurality|pluralities|pluralist|pluralists|non-residence|incompatible benefices"),
    ("subject", "ecclesiastical", "faculty", "faculty|faculties"),
    ("subject", "ecclesiastical", "indulgence", "indulgence|indulgences|relaxation of"),
    ("subject", "ecclesiastical", "absolution-and-penance", "absolution|absolve|penance|penitentiary"),
    ("subject", "ecclesiastical", "excommunication", "excommunicat*|signification|denounced excommunicate"),
    ("subject", "ecclesiastical", "election-and-conge", "conge|leave to elect|election of|elect of"),
    ("subject", "ecclesiastical", "resignation-and-exchange", "resignation|resign|resigned|exchange of benefices"),
    ("subject", "ecclesiastical", "ordination-and-orders", "ordination|holy orders|ordained|acolyte"),
    ("subject", "ecclesiastical", "consecration-and-profession", "consecration|consecrated|profession|professed"),
    ("subject", "ecclesiastical", "visitation", "visitation|to visit the"),
    ("subject", "ecclesiastical", "monastic-foundation", "found a|foundation of|founded|newly founded"),
    ("subject", "ecclesiastical", "alien-priory", "alien priory|alien priories|alien religious"),
    ("subject", "ecclesiastical", "religious-house-custody", "custody of the abbey|custody of the priory|in the king's hands"),
    ("subject", "ecclesiastical", "hospital-and-almshouse", "hospital|hospitals|almshouse|leper|lepers"),
    ("subject", "ecclesiastical", "friars-mendicant", "friars|friar|mendicant|preachers|minors of the order"),
    ("subject", "ecclesiastical", "military-orders", "templars|hospitallers|st john of jerusalem|teutonic"),
    ("subject", "ecclesiastical", "church-fabric-and-ornaments", "fabric of|ornaments|vestments|chalice|bells of the church"),
    ("subject", "ecclesiastical", "clerical-taxation", "tenth|tenths|fifteenth|clerical subsidy|triennial tenth"),
    ("subject", "ecclesiastical", "peters-pence-and-papal-dues", "peter's pence|annates|first fruits|apostolic camera"),
    ("subject", "ecclesiastical", "papal-bull-and-letters", "apostolic letters|papal letters|bull of|see apostolic"),
    ("subject", "ecclesiastical", "sanctuary-and-abjuration", "sanctuary|abjure|abjured the realm|abjuration"),
    ("subject", "ecclesiastical", "burial-and-testament", "testament|last will|burial|executors"),
    ("subject", "ecclesiastical", "probate-and-intestacy", "probate|administration of the goods|intestate"),
    ("subject", "ecclesiastical", "marriage-dispensation-kinship", "consanguinity|affinity|degree of kindred|degrees of"),
    ("subject", "ecclesiastical", "crusade-and-holy-land", "holy land|crusade|the cross|succour of the"),
    ("subject", "ecclesiastical", "pilgrimage", "pilgrimage|pilgrim|pilgrims|compostella|compostela"),

    # ================= SUBJECT :: justice and legal process ===============
    ("subject", "justice-process", "oyer-and-terminer", "oyer|terminer"),
    ("subject", "justice-process", "gaol-delivery", "gaol delivery|delivery of the gaol|deliver the gaol"),
    ("subject", "justice-process", "commission-of-the-peace", "of the peace|keepers of the peace|justices of the peace"),
    ("subject", "justice-process", "assize", "assize|assizes|assisam|novel disseisin|mort d'ancestor"),
    ("subject", "justice-process", "general-eyre", "eyre|itinerant justices|justices in eyre"),
    ("subject", "justice-process", "trailbaston", "trailbaston|trailebaston|traillebaston|trailbastons"),
    ("subject", "justice-process", "commission-of-array", "array|arrayed|arraying|arrayers"),
    ("subject", "justice-process", "inquisition-and-inquiry", "inquisition|inquisitions|inquiry|to enquire"),
    ("subject", "justice-process", "jury-and-jurors", "jury|jurors|juries|twelve men"),
    ("subject", "justice-process", "outlawry-and-waiver", "outlaw*|waived|exigent"),
    ("subject", "justice-process", "appeal-and-approver", "appeal|appealed|approver|approvers"),
    ("subject", "justice-process", "mainprise-and-bail", "mainprise|mainpernors|mainperned|bail|bailed"),
    ("subject", "justice-process", "recognisance", "recognisance|recognisances|recognizance"),
    ("subject", "justice-process", "statute-merchant-staple", "statute merchant|statute of the staple|statute staple"),
    ("subject", "justice-process", "distraint", "distrain|distrained|distraint|distress"),
    ("subject", "justice-process", "replevin", "replevy|replevin|replevied"),
    ("subject", "justice-process", "attorney-and-proxy", "letters of attorney|attorneys|his attorney|proctor"),
    ("subject", "justice-process", "supersedeas-and-respite", "supersedeas|supersede|respite|respited"),
    ("subject", "justice-process", "certiorari-and-return-of-writ", "certiorari|scire facias|return of the writ"),
    ("subject", "justice-process", "prison-and-imprisonment", "prison|prisona|imprisoned|imprisonment|gaol"),
    ("subject", "justice-process", "release-from-prison", "release from prison|set free|delivered from prison"),
    ("subject", "justice-process", "fine-and-amercement", "amercement|amercements|amerced|fine made"),
    ("subject", "justice-process", "coroner-and-inquest", "coroner|coroners|inquest"),
    ("subject", "justice-process", "kings-bench-and-common-bench", "the bench|king's bench|common bench|coram rege"),
    ("subject", "justice-process", "chancery-and-rolls", "chancery|the rolls|enrolment|enrolled"),
    ("subject", "justice-process", "parliament", "parliament|parliaments|parl"),
    ("subject", "justice-process", "council", "the council|king's council|in council"),
    ("subject", "justice-process", "exemption-from-office-and-juries", "exemption|exempt from|exempted"),
    ("subject", "justice-process", "protection-and-safe-keeping", "protection|protectione|with clause volumus|safe keeping"),
    ("subject", "justice-process", "pardon-general", "pardon of|general pardon|pardoned him"),
    ("subject", "justice-process", "arbitration-and-award", "arbitration|award of|arbitrators"),
    ("subject", "justice-process", "villein-status-suit", "claims to be free|of servile condition|bondman"),

    # ================= SUBJECT :: crown finance ===========================
    ("subject", "crown-finance", "customs-and-subsidy", "custom|customs|subsidy|subsidies"),
    ("subject", "crown-finance", "cocket-and-seal-of-custom", "coket|cocket|cokets"),
    ("subject", "crown-finance", "lay-taxation-tenth-fifteenth", "tenth and fifteenth|fifteenth and tenth|the fifteenth"),
    ("subject", "crown-finance", "tallage", "tallage|tallages|tallaged"),
    ("subject", "crown-finance", "aid-auxilium", "aid granted|an aid|auxilium|auxilio"),
    ("subject", "crown-finance", "prise-and-purveyance", "prise|prises|purvey*|takers of"),
    ("subject", "crown-finance", "loan-to-the-crown", "loan|loans|lent to the king|mutuo"),
    ("subject", "crown-finance", "debt-to-the-crown", "owes|debt|debts|debitis|indebted"),
    ("subject", "crown-finance", "respite-or-pardon-of-debt", "respite of|pardon of the debt|quit of the debt"),
    ("subject", "crown-finance", "italian-bankers", "bardi|peruzzi|friscobaldi|frescobaldi|merchants of lucca|ballardi"),
    ("subject", "crown-finance", "wardrobe", "wardrobe|garderoba"),
    ("subject", "crown-finance", "hanaper", "hanaper|hanapario"),
    ("subject", "crown-finance", "exchequer-account", "account|accounts|accounting|to account"),
    ("subject", "crown-finance", "allowance-and-allocate", "allocate|allowance|allocari|allowed in his account"),
    ("subject", "crown-finance", "wages-and-fees-of-office", "wages|fees of|yearly fee"),
    ("subject", "crown-finance", "alms-and-charity", "alms|in alms|pittance|maundy"),
    ("subject", "crown-finance", "mint-and-coinage", "the mint|coinage|money of|exchange of money|moneyer"),
    ("subject", "crown-finance", "jewels-and-plate", "jewels|plate of silver|vessels of silver"),
    ("subject", "crown-finance", "fee-farm-of-town", "fee farm|fee-farm|ferm of the town"),

    # ================= SUBJECT :: trade and commerce ======================
    ("subject", "trade-commerce", "wool", "wool|wools|woolfells|sacks of wool|lana"),
    ("subject", "trade-commerce", "wine", "wine|wines|tuns of wine|dolia|vini"),
    ("subject", "trade-commerce", "cloth", "cloth|cloths|clothing of|pannis"),
    ("subject", "trade-commerce", "corn-and-victuals", "corn|wheat|oats|victuals|grain"),
    ("subject", "trade-commerce", "salt", "salt|salt-pits|salinas"),
    ("subject", "trade-commerce", "fish-and-herring", "fish|herring|herrings|stockfish"),
    ("subject", "trade-commerce", "timber-and-oaks", "timber|oaks|maeremium|quercus|quercubus"),
    ("subject", "trade-commerce", "metals-iron-lead-tin", "iron|lead|tin|stannary|plumbo"),
    ("subject", "trade-commerce", "hides-and-leather", "hides|leather|tanned|coria"),
    ("subject", "trade-commerce", "spices-and-pepper", "pepper|spices|spicery|ginger|saffron"),
    ("subject", "trade-commerce", "livestock", "oxen|sheep|cattle|horses|beasts|swine"),
    ("subject", "trade-commerce", "staple", "staple|staples"),
    ("subject", "trade-commerce", "market-and-fair", "market|markets|fair|fairs"),
    ("subject", "trade-commerce", "toll-and-murage-grant", "toll|tolls|quit of toll"),
    ("subject", "trade-commerce", "weights-and-measures", "weights and measures|measure of|tronage|alnage|aulnage"),
    ("subject", "trade-commerce", "guild-and-company", "gild|guild|fraternity|the company of"),
    ("subject", "trade-commerce", "foreign-merchants", "merchants of|alien merchants|foreign merchants|hanse|almain"),
    ("subject", "trade-commerce", "export-licence-and-prohibition", "to take out of the realm|export|not to be taken out|prohibition"),
    ("subject", "trade-commerce", "shipping-and-freight", "ship|ships|vessel|vessels|freight|laded|laden"),
    ("subject", "trade-commerce", "wreck-of-the-sea", "wreck|wreck of the sea|wreccum"),
    ("subject", "trade-commerce", "fair-court-and-debt-recovery", "statute of acton burnel|merchant strangers|recovery of the debt"),

    # ================= SUBJECT :: war, defence, diplomacy =================
    ("subject", "war-defence", "army-and-expedition", "army|expedition|host|going to the war"),
    ("subject", "war-defence", "muster-and-array", "muster|mustered|men arrayed"),
    ("subject", "war-defence", "archers", "archers|archer|bowmen"),
    ("subject", "war-defence", "men-at-arms", "men at arms|men-at-arms|hobelars|hobeler*"),
    ("subject", "war-defence", "footmen", "footmen|foot soldiers|pedites"),
    ("subject", "war-defence", "castle-custody-and-repair", "castle|castles|castri|castrum"),
    ("subject", "war-defence", "town-walls-and-fortification", "walls of the town|fortify|fortification|enclosing the town"),
    ("subject", "war-defence", "garrison-and-munition", "garrison|munition|victualling of the castle|victualled"),
    ("subject", "war-defence", "arms-and-armour", "arms|armour|armed|hauberk|habergeon"),
    ("subject", "war-defence", "fleet-and-admiralty", "fleet|admiral|navy|shipmen of the"),
    ("subject", "war-defence", "keeping-of-the-coast", "keeping of the coast|maritime land|defence of the coast|sea coast"),
    ("subject", "war-defence", "scottish-war", "scots|scotland|scotch|of scotland"),
    ("subject", "war-defence", "welsh-affairs", "wales|welsh|marches of wales"),
    ("subject", "war-defence", "irish-affairs", "ireland|irish|hibernia|hibernie"),
    ("subject", "war-defence", "french-war-and-gascony", "gascony|wasconie|france|aquitaine|calais"),
    ("subject", "war-defence", "truce-and-treaty", "truce|truces|treaty|peace with"),
    ("subject", "war-defence", "hostages-and-ransom", "hostage|hostages|ransom|ransoms"),
    ("subject", "war-defence", "prisoners-of-war", "prisoner of war|taken in the war|captured at"),
    ("subject", "war-defence", "envoys-and-messengers", "envoys|nuncio|nuncios|messengers|ambassadors"),
    ("subject", "war-defence", "safe-conduct", "safe conduct|safe-conduct|salvo conductu|conductu"),
    ("subject", "war-defence", "rebellion-and-disturbance", "rebel|rebels|rebellion|insurrection|disturbance"),
    ("subject", "war-defence", "enemies-of-the-king", "enemies|the king's enemies|adherents of"),

    # ================= SUBJECT :: town and infrastructure =================
    ("subject", "town-infrastructure", "murage", "murage|muragium"),
    ("subject", "town-infrastructure", "pavage", "pavage|pavagium|paving"),
    ("subject", "town-infrastructure", "pontage-and-bridges", "pontage|bridge|bridges|ponte"),
    ("subject", "town-infrastructure", "quayage-and-harbour", "quayage|keyage|quay|harbour|haven"),
    ("subject", "town-infrastructure", "borough-liberties", "burgesses|commonalty|liberties of the|borough"),
    ("subject", "town-infrastructure", "town-charter-and-incorporation", "charter to the|to the men of the town|good men of"),
    ("subject", "town-infrastructure", "highway-and-road", "highway|the king's highway|road|causeway"),
    ("subject", "town-infrastructure", "gaol-building-and-repair", "building of the gaol|repair of the gaol|the king's gaol"),
    ("subject", "town-infrastructure", "watercourse-and-conduit", "conduit|watercourse|water of the|drainage|sewers"),
    ("subject", "town-infrastructure", "london-city-government", "mayor and aldermen|city of london|sheriffs of london"),
    ("subject", "town-infrastructure", "cinque-ports", "cinque ports|barons of the ports|ports of"),

    # ================= SUBJECT :: forest ==================================
    ("subject", "forest", "royal-forest", "forest|forests|foresta|foreste"),
    ("subject", "forest", "vert-and-venison", "venison|vert|vert and venison"),
    ("subject", "forest", "deer-and-game", "deer|does|bucks|damis|dama|hinds"),
    ("subject", "forest", "hunting-rights", "hunt|hunted|hunting|chase with dogs|greyhounds"),
    ("subject", "forest", "gift-of-oaks-and-timber", "oaks in|oaks for|quercubus|timber in the forest"),
    ("subject", "forest", "forest-officers", "verderer|verderers|regarder|foresters|woodward"),
    ("subject", "forest", "forest-eyre-and-attachment", "pleas of the forest|forest eyre|attachment of"),
    ("subject", "forest", "disafforestation", "disafforest|afforested|deafforest"),

    # ================= SUBJECT :: person, family, household ===============
    ("subject", "person-household", "marriage-settlement", "to marry|marry whom|marriage of"),
    ("subject", "person-household", "widow-and-dower-assignment", "widow|late the wife of|assignment of dower"),
    ("subject", "person-household", "heirs-and-inheritance", "heir|heirs|inheritance|heredibus"),
    ("subject", "person-household", "bastardy-and-legitimation", "bastard|bastardy|legitimate|born out of"),
    ("subject", "person-household", "lunacy-and-idiocy", "idiot|lunatic|not of sound mind|out of his mind"),
    ("subject", "person-household", "corrody-and-maintenance-in-house", "corrody|maintenance in|sustenance for life"),
    ("subject", "person-household", "denization-and-aliens", "denizen|denization|alien born|of the king's allegiance"),
    ("subject", "person-household", "overseas-absence", "beyond the seas|beyond seas|going beyond|staying beyond"),
    ("subject", "person-household", "oath-of-fealty-and-allegiance", "oath of fealty|took the oath|sworn"),
    ("subject", "person-household", "servants-and-household", "his household|of the household|familia|servants"),
    ("subject", "person-household", "burial-place-request", "to be buried|burial in the"),
    ("subject", "person-household", "poverty-and-infirmity", "impotent|blind|infirm|poverty|decrepit"),

    # ================= SUBJECT :: jewry ===================================
    ("subject", "jewry", "jews", "jew|jews|judeis|judeorum|judei"),
    ("subject", "jewry", "jewry-quarter-and-exchequer-of-jews", "jewry|exchequer of the jews|justices of the jews"),
    ("subject", "jewry", "chirograph-and-archa", "chirograph*|archa|chest of the"),
    ("subject", "jewry", "jewish-debts-and-bonds", "jew~debt|jew~bond|judeorum~debit|jew~usury"),
    ("subject", "jewry", "converts-domus-conversorum", "converts|domus conversorum|house of converts|convert from"),
    ("subject", "jewry", "tallage-of-the-jews", "tallage of the jews|tallagio judeorum"),
    ("subject", "jewry", "expulsion-of-the-jews", "jew~expulsion|jew~banish|jew~expelled|jew~departure from the realm"),

    # ================= SUBJECT :: learning ================================
    ("subject", "learning", "university", "university|universitas|studium"),
    ("subject", "learning", "scholars-and-students", "scholars|scholar|students|studying"),
    ("subject", "learning", "college-and-hall", "college|halls of|hall of the scholars"),
    ("subject", "learning", "degrees-and-masters", "master of arts|doctor of|bachelor of|licentiate"),
    ("subject", "learning", "licence-to-study", "licence to study|leave to study|non-residence for study"),

    # ================= OFFENCE ============================================
    ("offence", "violence", "homicide", "homicide|homicides|homicida"),
    ("offence", "violence", "murder", "murder|murders|murdered|murderer"),
    ("offence", "violence", "death-of-pardon-formula", "for the death of|the death of one|slaying of"),
    ("offence", "violence", "killed-or-slain", "killed|slain|slew|interfecit"),
    ("offence", "violence", "assault-and-battery", "assault*|beat|beating|battery"),
    ("offence", "violence", "mayhem-and-wounding", "mayhem|maimed|wounded|wounding|mutilated"),
    ("offence", "violence", "false-imprisonment", "falsely imprisoned|detained him in prison|unjustly imprisoned"),
    ("offence", "violence", "rape-and-ravishment", "rape|ravish*|deflowered"),
    ("offence", "violence", "abduction-of-woman", "carried her away|abducted|took her away|elopement"),
    ("offence", "violence", "ravishment-of-ward", "ravishment of ward|took the ward|marriage without licence"),
    ("offence", "property", "robbery", "robber*|spoliation"),
    ("offence", "property", "highway-robbery", "highway~rob|highway~assault|highway~felon|highway robbery"),
    ("offence", "property", "burglary-and-housebreaking", "burglar*|broke the house|house-breaking|broke his houses"),
    ("offence", "property", "larceny-and-theft", "larceny|theft|thief|thieves|stole|stolen|furtively"),
    ("offence", "property", "arson", "arson|burned the house|set fire to|incendiary|burning of houses"),
    ("offence", "property", "park-breaking", "broke his park|broke the park|park-breaking|entered his park"),
    ("offence", "property", "poaching-of-venison", "took deer|hunted in the park|carried away deer|took his hares"),
    ("offence", "property", "fishpond-breaking", "broke his ponds|fished in his fishery|took fish from"),
    ("offence", "property", "trespass", "trespass|trespasses|trespassed"),
    ("offence", "property", "disseisin", "disseisin|disseised|dissaisine|novel disseisin"),
    ("offence", "property", "purpresture-and-encroachment", "purpresture|encroach*|appropriated to himself"),
    ("offence", "property", "waste-and-destruction", "waste and destruction|committed waste|destroyed the"),
    ("offence", "property", "rescue-of-distrained-goods", "rescued the|rescue of the|rescous"),
    ("offence", "state", "treason", "treason|traitor|traitors|treasonably"),
    ("offence", "state", "rebellion-and-insurrection", "rebellion|insurrection|risen against|levied war"),
    ("offence", "state", "adherence-to-enemies", "adhering to the king's enemies|adherent of the|aiding the enemy"),
    ("offence", "state", "sedition-and-false-news", "sedition|false news|seditious|scandalous words"),
    ("offence", "state", "contempt-and-disobedience", "contempt|contempts|disobedience|contumacy"),
    ("offence", "state", "desertion-from-service", "deserted|withdrew from the king's service|departed without licence"),
    ("offence", "fraud", "forgery-of-deeds-and-seals", "forged|forgery|counterfeit seal|false charters|false deeds"),
    ("offence", "fraud", "counterfeiting-and-clipping-coin", "clipping|clipped|counterfeit money|false money|coining"),
    ("offence", "fraud", "false-weights-and-measures", "false measures|false weights|deceitful measure"),
    ("offence", "fraud", "deceit-and-fraud", "deceit|fraud|fraudulently|guile|collusion"),
    ("offence", "fraud", "extortion", "extortion|extorted|took by extortion|oppression"),
    ("offence", "fraud", "conspiracy", "conspiracy|conspired|confederacy|confederates"),
    ("offence", "fraud", "maintenance-and-champerty", "maintenance of quarrels|champerty|embracery|maintainers"),
    ("offence", "fraud", "perjury-and-false-oath", "perjury|perjured|false oath|forsworn"),
    ("offence", "fraud", "bribery-and-corruption", "bribe|bribes|corruptly|corruption"),
    ("offence", "fraud", "usury", "usury|usurer|usurious|usuram"),
    ("offence", "custody", "prison-break-and-escape", "broke prison|escaped from prison|escape of|prison break"),
    ("offence", "custody", "rescue-of-prisoners", "rescued~prison|rescued~gaol|rescued~felon|rescue~prisoner|rescuing~gaol"),
    ("offence", "custody", "receiving-and-harbouring-felons", "receiving felons|harbour*|received the felons|receivers of"),
    ("offence", "custody", "abetting-and-aiding", "abetting|abettors|aiding and abetting|procuring"),
    ("offence", "custody", "outlawed-for-felony", "outlawed for|outlawry for|waived for"),
    ("offence", "custody", "felony-unspecified", "felony|felonies|felon|felons|feloniously"),
    ("offence", "revenue", "uncustomed-goods-and-smuggling", "uncustomed|without paying custom|evading the custom|secretly taken out"),
    ("offence", "revenue", "export-contrary-to-prohibition", "contrary to the prohibition|against the prohibition|contrary to the ordinance"),
    ("offence", "revenue", "false-accounting-and-embezzlement", "converted to his own use|embezzled|withheld the money|misapplied"),
    ("offence", "maritime", "piracy-and-robbery-at-sea", "pirates|piracy|robbed at sea|spoiled at sea|robbery on the sea"),
    ("offence", "maritime", "plunder-of-wreck", "goods of the wreck|plundered the ship|carried away the goods of"),
    ("offence", "religious", "heresy-and-lollardy", "heresy|heretic|heretics|lollard*"),
    ("offence", "religious", "apostasy-of-religious", "apostate|apostasy|left his religion|vagabond monk"),
    ("offence", "religious", "sacrilege-and-church-robbery", "sacrilege|broke the church|robbed the church|violence in the church"),
    ("offence", "religious", "sorcery-and-magic", "sorcery|sorcerer|magic|necromancy|enchantment"),

    # ================= CAPACITY :: status =================================
    ("capacity", "status", "knight", "knight|knights|chivaler|miles|militis|militibus"),
    ("capacity", "status", "banneret", "banneret|bannerets"),
    ("capacity", "status", "esquire", "esquire|esquires|squier|armiger|scutifer"),
    ("capacity", "status", "gentleman", "gentleman|gentilman|gentilmen|gentlemen|generosus"),
    ("capacity", "status", "yeoman", "yeoman|yoman|yeomen|valettus|valet"),
    ("capacity", "status", "husbandman", "husbandman|husbondman|husbandmen"),
    ("capacity", "status", "franklin", "franklin|frankeleyn|franklein"),
    ("capacity", "status", "citizen", "citizen|citizens|civis|cives"),
    ("capacity", "status", "burgess", "burgess|burgesses|burgensis"),
    ("capacity", "status", "villein-bondman", "villein|villeins|nativus|bondman|neif"),
    ("capacity", "status", "alien", "alien|aliens|alienigena|stranger|strangers"),
    ("capacity", "status", "widow", "widow|widows|vidua|relict"),
    ("capacity", "status", "minor-heir", "minor|minors|infant|within age"),
    ("capacity", "status", "earl", "earl|earls|comes|comite|comitis"),
    ("capacity", "status", "duke", "duke|dukes|ducis"),
    ("capacity", "status", "baron", "baron|barons|baronis"),
    ("capacity", "status", "countess-and-noblewoman", "countess|duchess|baroness|comitisse"),
    ("capacity", "status", "queen-and-consort", "the queen|queen's|regine|consort"),
    ("capacity", "status", "prince-and-king's-son", "prince|the king's son|king's brother"),
    ("capacity", "status", "clerk-in-orders", "clerk|clerks|clerico|clericus"),
    ("capacity", "status", "religious-professed", "monk|monks|nun|nuns|canon regular|brethren"),
    ("capacity", "status", "merchant", "merchant|merchants|mercator*"),

    # ================= CAPACITY :: crown and local office =================
    ("capacity", "office-crown", "sheriff", "sheriff|sheriffs|vicecomes|vicecomiti|vicecomitibus"),
    ("capacity", "office-crown", "escheator", "escheator|escheators"),
    ("capacity", "office-crown", "coroner", "coroner|coroners"),
    ("capacity", "office-crown", "justice", "justice|justices|justiciary|justiciariis|justiciario"),
    ("capacity", "office-crown", "chancellor", "chancellor|cancellario"),
    ("capacity", "office-crown", "treasurer", "treasurer|thesaurario|thesaurarius"),
    ("capacity", "office-crown", "barons-of-the-exchequer", "barons of the exchequer|baronibus"),
    ("capacity", "office-crown", "keeper-of-the-seal", "keeper of the great seal|keeper of the privy seal|privy seal"),
    ("capacity", "office-crown", "steward-of-the-household", "steward of the household|seneschal|steward"),
    ("capacity", "office-crown", "chamberlain", "chamberlain|chamberlains|camerarius"),
    ("capacity", "office-crown", "butler", "butler|butlers|pincerna"),
    ("capacity", "office-crown", "marshal", "marshal|marshals|mareschal|marescallo"),
    ("capacity", "office-crown", "constable-of-castle", "constable|constables|constabulario"),
    ("capacity", "office-crown", "keeper-or-warden", "keeper|keepers|warden|wardens|custos"),
    ("capacity", "office-crown", "lieutenant-and-deputy", "lieutenant|deputy|deputies|locum tenens"),
    ("capacity", "office-crown", "collector-of-customs-or-subsidy", "collector|collectors|collectores"),
    ("capacity", "office-crown", "controller-and-searcher", "controller|comptroller|searcher|searchers"),
    ("capacity", "office-crown", "customer-and-weigher", "customers|weigher|tronager|gauger"),
    ("capacity", "office-crown", "receiver", "receiver|receivers|receptor"),
    ("capacity", "office-crown", "purveyor-and-taker", "purveyor|purveyors|takers|taker of"),
    ("capacity", "office-crown", "bailiff", "bailiff|bailiffs|ballivis|ballivo"),
    ("capacity", "office-crown", "serjeant-at-arms", "serjeant at arms|serjeant-at-arms|serjeants at arms|serjeant"),
    ("capacity", "office-crown", "usher-and-doorkeeper", "usher|ushers|doorkeeper|janitor"),
    ("capacity", "office-crown", "clerk-of-the-king", "king's clerk|clerk of the king|clerici regis"),
    ("capacity", "office-crown", "admiral", "admiral|admirals|admiralty"),
    ("capacity", "office-crown", "commissioner", "commissioners|commissioner|deputed to"),
    ("capacity", "office-crown", "attorney", "attorney|attorneys|attornavit"),
    ("capacity", "office-crown", "escheator-sub-and-feodary", "sub-escheator|feodary|feodaries"),
    ("capacity", "office-crown", "forester-and-parker", "forester|foresters|parker|parkers|woodward"),
    ("capacity", "office-crown", "verderer", "verderer|verderers|regarder|regarders"),
    ("capacity", "office-local", "mayor", "mayor|mayors|majori|major of"),
    ("capacity", "office-local", "alderman", "alderman|aldermen"),
    ("capacity", "office-local", "reeve-and-provost", "reeve|provost|prepositus"),
    ("capacity", "office-local", "constable-of-the-hundred", "constable of the hundred|hundred constable"),
    ("capacity", "office-local", "jurat-and-good-men", "jurats|good men of|probis hominibus"),
    ("capacity", "office-local", "gaoler", "gaoler|keeper of the gaol|gaolers"),

    # ================= CAPACITY :: ecclesiastical office ==================
    ("capacity", "office-church", "pope", "pope|papal|apostolic see|summus pontifex"),
    ("capacity", "office-church", "cardinal", "cardinal|cardinals|cardinalis"),
    ("capacity", "office-church", "papal-legate-or-nuncio", "legate|nuncio|collector of the pope|papal collector"),
    ("capacity", "office-church", "archbishop", "archbishop|archbishops|archiepiscopo"),
    ("capacity", "office-church", "bishop", "bishop|bishops|episcopo|episcopus|episcopi"),
    ("capacity", "office-church", "abbot", "abbot|abbots|abbate|abbas|abbati"),
    ("capacity", "office-church", "abbess", "abbess|abbesses|abbatissa"),
    ("capacity", "office-church", "prior", "prior|priors|priore|priori|priorem"),
    ("capacity", "office-church", "prioress", "prioress|prioresses|priorissa"),
    ("capacity", "office-church", "dean-and-chapter", "dean|deans|chapter|decano"),
    ("capacity", "office-church", "archdeacon", "archdeacon|archdeacons|archidiacono"),
    ("capacity", "office-church", "precentor-chancellor-treasurer-of-church", "precentor|succentor|sacrist|treasurer of the church"),
    ("capacity", "office-church", "canon-and-prebendary", "canon|canons|prebendary|prebendaries"),
    ("capacity", "office-church", "parson-and-rector", "parson|parsons|rector|rectors"),
    ("capacity", "office-church", "vicar", "vicar|vicars|vicarius"),
    ("capacity", "office-church", "chaplain", "chaplain|chaplains|capellanus|capellano"),
    ("capacity", "office-church", "friar", "friar|friars|minorite|dominican|carmelite|austin friars"),
    ("capacity", "office-church", "master-of-hospital-or-college", "master of the hospital|warden of the college|master of the house"),
    ("capacity", "office-church", "official-and-commissary", "official of the|commissary|dean of christianity"),
    ("capacity", "office-church", "proctor-and-attorney-in-court-christian", "proctor|proctors|procurator"),

    # ================= CAPACITY :: occupation and trade ===================
    ("capacity", "occupation", "draper", "draper|drapers|drapier"),
    ("capacity", "occupation", "mercer", "mercer|mercers"),
    ("capacity", "occupation", "grocer-and-spicer", "grocer|grocers|spicer|spicers|pepperer"),
    ("capacity", "occupation", "goldsmith", "goldsmith|goldsmiths|aurifaber|orfevre"),
    ("capacity", "occupation", "tailor", "tailor|tailors|taillour|taillours|cissor"),
    ("capacity", "occupation", "skinner-and-pelter", "skinner|skinners|pelter|pelterer|peleter"),
    ("capacity", "occupation", "fishmonger", "fishmonger|fishmongers|stockfishmonger|piscator"),
    ("capacity", "occupation", "vintner", "vintner|vintners|vinetarius|taverner"),
    ("capacity", "occupation", "butcher", "butcher|butchers|carnifex"),
    ("capacity", "occupation", "baker", "baker|bakers|pistor|baxter"),
    ("capacity", "occupation", "brewer", "brewer|brewers|brasiator|braciator"),
    ("capacity", "occupation", "cook", "cook|cooks|cocus"),
    ("capacity", "occupation", "miller", "miller|millers|molendinarius"),
    ("capacity", "occupation", "smith-and-farrier", "smith|smiths|faber|ferrour|farrier|marescal"),
    ("capacity", "occupation", "carpenter", "carpenter|carpenters|carpentarius"),
    ("capacity", "occupation", "mason", "mason|masons|cementarius|freemason"),
    ("capacity", "occupation", "tiler-thatcher-plumber", "tiler|tilers|thatcher|plumber|slater"),
    ("capacity", "occupation", "glazier-and-painter", "glazier|glaziers|painter|painters|limner"),
    ("capacity", "occupation", "tanner-and-currier", "tanner|tanners|currier|barker"),
    ("capacity", "occupation", "dyer-fuller-weaver", "dyer|dyers|fuller|fullers|weaver|weavers|webster|lister|walker"),
    ("capacity", "occupation", "chapman-and-pedlar", "chapman|chapmen|pedlar|huckster"),
    ("capacity", "occupation", "ironmonger-and-woolmonger", "ironmonger|woolmonger|wolmonger|salter|salters"),
    ("capacity", "occupation", "saddler-glover-cordwainer", "saddler|glover|glovers|cordwainer|cordwainers|souter|shoemaker"),
    ("capacity", "occupation", "chandler-and-wax", "chandler|chandlers|waxchandler|tallow"),
    ("capacity", "occupation", "barber-and-surgeon", "barber|barbers|surgeon|surgeons|leech"),
    ("capacity", "occupation", "physician-and-apothecary", "physician|physicians|apothecary|apothecaries|medicus"),
    ("capacity", "occupation", "armourer-bowyer-fletcher", "armourer|armourers|bowyer|fletcher|arblaster|spurrier|lorimer"),
    ("capacity", "occupation", "cutler-and-girdler", "cutler|cutlers|girdler|girdlers|pouchmaker"),
    ("capacity", "occupation", "cooper-turner-wright", "cooper|coopers|turner|wright|wrights|sawyer"),
    ("capacity", "occupation", "potter-pewterer-founder", "potter|potters|pewterer|founder|brasier|bellfounder"),
    ("capacity", "occupation", "scrivener-and-parchmener", "scrivener|scriveners|scrivein|parchmener|stationer|text-writer"),
    ("capacity", "occupation", "haberdasher-and-hosier", "haberdasher|hosier|hosiers|capper"),
    ("capacity", "occupation", "carter-and-carrier", "carter|carters|carrier|carriers|waggoner"),
    ("capacity", "occupation", "shipman-and-mariner", "shipman|shipmen|mariner|mariners|sailor|sailors"),
    ("capacity", "occupation", "fisherman", "fisherman|fishermen|fishers"),
    ("capacity", "occupation", "shepherd-and-herdsman", "shepherd|shepherds|herdsman|swineherd|cowherd"),
    ("capacity", "occupation", "labourer-and-servant", "labourer|labourers|servant|servants|serviens"),
    ("capacity", "occupation", "minstrel-and-messenger", "minstrel|minstrels|harper|messenger|messengers|courier"),
    ("capacity", "occupation", "moneyer-and-mintmaster", "moneyer|moneyers|master of the mint|changer"),
    ("capacity", "occupation", "miner-and-stannary-worker", "miner|miners|collier|stannary men|digger"),
]


def _gate(phrase, known):
    """The longest word of a phrase that the corpus actually indexes.

    `word_vocab` is stopword-filtered, so a phrase like "of the sea" has no
    gateable word at all; it is returned ungated ("") and checked on every
    entry. A gate that is not a corpus word can never fire, and the term would
    silently report zero -- which is how `rescu~prison` returned nothing.
    """
    ws = sorted(phrase.replace("'", " ").replace("~", " ").split(), key=len, reverse=True)
    for w in ws:
        if w in known:
            return w
    return ""


def expand(forms: str, vocab: list[str], known: set[str]):
    """Split a form spec into word forms, (gate, phrase) pairs and (gate, a, b) windows.

    A '~' form is satisfied only when `b` occurs within WINDOW characters of an
    occurrence of `a`, so co-occurrence anywhere in a long entry does not count.
    """
    words: set[str] = set()
    phrases: list[tuple[str, str]] = []
    near: list[tuple[str, str, str]] = []
    for f in forms.split("|"):
        f = f.strip().lower()
        if not f:
            continue
        if "~" in f:
            a, b = f.split("~", 1)
            near.append((_gate(a, known), a, b))
        elif " " in f:
            phrases.append((_gate(f, known), f))
        elif f.endswith("*"):
            pre = f[:-1]
            hits = [w for w in vocab if w.startswith(pre)]
            words.update(hits[:60] or [pre])
        else:
            words.add(f)
    return words, phrases, near


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(HERE, "data", "rolls_public_demo.db"))
    ap.add_argument("--out", default=os.path.join(HERE, "data", "aalt", "subject_vocabulary_draft.csv"))
    ap.add_argument("--authority", default=os.path.join(HERE, "data", "aalt", "tag_authority_map.csv"))
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    con = sqlite3.connect("file:%s?mode=ro" % args.db, uri=True)
    vocab = [w for (w,) in con.execute("select word from word_vocab where freq>=3")]
    known = set(vocab)

    # form -> [term_index]; gate word -> [(term_index, phrase)]
    by_word: dict[str, list[int]] = collections.defaultdict(list)
    by_gate: dict[str, list[tuple[int, str]]] = collections.defaultdict(list)
    by_near: dict[str, list[tuple[int, str, str]]] = collections.defaultdict(list)
    for i, (_f, _p, _t, forms) in enumerate(TERMS):
        w, ph, nr = expand(forms, vocab, known)
        for x in w:
            by_word[x].append(i)
        for g, p in ph:
            by_gate[g].append((i, p))
        for g, a, b in nr:
            by_near[g].append((i, a, b))

    # A gate is matched as a whole token, so a gate that is not a word in the
    # corpus can never fire and its term silently reports zero. `rescu~prison`
    # did exactly that. Fail loudly instead.
    ungated = [(i, p) for (i, p) in by_gate.pop("", [])]
    for i, a, b in by_near.pop("", []):
        ungated.append((i, a))
    if ungated:
        print("UNGATED PHRASES (scanned on every entry): %d" % len(ungated), file=sys.stderr)
    del vocab, known

    n = len(TERMS)
    cnt = [0] * n
    early = [0] * n
    framed = [0] * n
    titled = [0] * n
    backm = [0] * n
    acts = [collections.Counter() for _ in range(n)]
    best_about: list[tuple] = [None] * n   # (score, slug, snippet)
    best_ment: list[tuple] = [None] * n

    total = 0
    t0 = time.time()
    sql = "select id, slug, entry_text, primary_type from entries"
    if args.limit:
        sql += " limit %d" % args.limit
    for _eid, slug, txt, ptype in con.execute(sql):
        if not txt:
            continue
        total += 1
        low = txt.lower()
        back = is_back_matter(low, txt.count(" ") + 1)
        toks = set(WORD.findall(low))
        hit: dict[int, str] = {}
        for w in toks & by_word.keys():
            for i in by_word[w]:
                hit.setdefault(i, w)
        for i, p in ungated:
            if p in low:
                hit[i] = p
        for g in toks & by_gate.keys():
            for i, p in by_gate[g]:
                if p in low:
                    hit[i] = p
        for g in toks & by_near.keys():
            for i, a, b in by_near[g]:
                if i in hit:
                    continue
                k = low.find(a)
                while k >= 0:
                    if b in low[max(0, k - WINDOW):k + WINDOW]:
                        hit[i] = a
                        break
                    k = low.find(a, k + 1)
        if not hit:
            continue
        L = len(txt)
        for i, surface in hit.items():
            pos = low.find(surface)
            if pos < 0:
                pos = 0
            cnt[i] += 1
            acts[i][ptype or "?"] += 1
            is_early = pos <= 120
            if is_early:
                early[i] += 1
            pre = low[max(0, pos - 90):pos]
            post = low[pos:pos + 60]
            is_framed = any(f in pre for f in FRAME_BEFORE) or any(f in post for f in FRAME_AFTER)
            if is_framed:
                framed[i] += 1
            # capitalised mid-sentence => probably a name, not a common noun
            if txt[pos:pos + 1].isupper():
                j = pos - 1
                while j >= 0 and txt[j] in " \n\t":
                    j -= 1
                if j >= 0 and txt[j] not in ".;:":
                    titled[i] += 1
            if back:
                backm[i] += 1
                continue
            snip = " ".join(txt[max(0, pos - 70):pos + 150].split())
            # "about": operative, short, not framed, not a commission list
            # The length floor matters: without it the shortest entry wins, and
            # the shortest entry containing "for the death of" is the truncated
            # fragment "for the death of By p.s." -- true, and useless as a sample.
            a_score = (pos + 0.04 * L + (400 if is_framed else 0)
                       + (150 if ptype in ("commission", "inquisition") else 0)
                       + (600 if L < 110 else 0))
            if best_about[i] is None or a_score < best_about[i][0]:
                best_about[i] = (a_score, slug, snip)
            # "merely mentioned": prefer a real entry where the term sits inside
            # an enumeration, not simply the longest entry that contains it.
            m_score = (1000 if is_framed else 0) + min(pos, 500) - (400 if L > 1500 else 0)
            if (is_framed or (pos > 250 and L > 500)) and (best_ment[i] is None or m_score > best_ment[i][0]):
                best_ment[i] = (m_score, slug, snip)

    qid = load_authority(args.authority)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["facet", "parent", "term", "n_entries", "pct", "aboutness_note",
                    "qid", "sample_is_about", "sample_mentions_only"])
        for i, (facet, parent, term, _forms) in enumerate(TERMS):
            c = cnt[i]
            pct = round(100.0 * c / total, 3) if total else 0.0
            note = note_for(term, facet, parent, c, total, early[i], framed[i], titled[i], acts[i], backm[i])
            q = qid.get(term) or qid.get(ALIAS.get(term, ""), "")
            w.writerow([facet, parent, term, c, pct, note, q,
                        fmt(best_about[i]), fmt(best_ment[i])])
    print("scanned %d entries in %.0fs -> %s" % (total, time.time() - t0, args.out))
    return 0


# A QID carried over from `data/aalt/tag_authority_map.csv`, which already holds
# 99 leaves with Wikidata anchors. Only its `typed` rows are reused: its `loose`
# and `weak` rows are disambiguation failures of exactly the kind its own spec
# warned about (eyre -> Q27 Ireland, skinner -> Q213195 B. F. Skinner, array ->
# Q44337 matrix, staple -> Q884353 blind shaft, toll-grant -> Q408004 toll-like
# receptor). A missing anchor is a review flag; a wrong one is a lie.
#
# These four are wrong despite being marked `typed`, verified against the label
# the map itself recorded:
BAD_QID = {
    "Q201330",     # office/keeper -> "goalkeeper"
    "Q11605188",   # status/alien-denizen -> "Guze no Tomogara"
    "Q5302681",    # tenure/dower -> "dower house", the building not the right
    "Q27",         # law/eyre -> "Ireland"
    "Q1752440",    # jewry/jews -> "Israeli Jews"
    "Q156362",     # trade/wine -> "winery", the building not the commodity
}

# My compound leaf -> the authority map's leaf, where the concept is the same.
# Written out rather than matched on substrings, because substring matching gave
# `parson-and-rector` the QID for *arson*.
ALIAS = {
    "advowson-as-property": "advowson",
    "larceny-and-theft": "larceny-theft",
    "rape-and-ravishment": "rape-ravishment",
    "prison-break-and-escape": "prison-escape",
    "death-of-pardon-formula": "homicide-pardon",
    "presentation-to-church": "church-presentation",
    "prebend-canonry": "prebend",
    "canon-and-prebendary": "prebend",
    "chantry-and-obits": "chantry",
    "tithes": "tithe",
    "election-and-conge": "election-conge",
    "minority-of-heir": "wardship-minority",
    "coroner-and-inquest": "coroner",
    "garrison-and-munition": "garrison",
    "chirograph-and-archa": "chirograph",
    "burglary-and-housebreaking": "burglary",
    "forgery-of-deeds-and-seals": "forgery",
    "counterfeiting-and-clipping-coin": "counterfeiting",
    "felony-unspecified": "felony",
    "outlawed-for-felony": "felony",
    "constable-of-castle": "constable",
    "admiral": "admiral-fleet",
    "escheator-sub-and-feodary": "escheator",
    "men-at-arms": "men-at-arms",
    "converts-domus-conversorum": "jewish-convert",
    "jewry-quarter-and-exchequer-of-jews": "jewry",
    "receiving-and-harbouring-felons": "receiving-felons",
    "appeal-and-approver": "approver",
    "commission-of-array": "array",
    "muster-and-array": "muster",
    "safe-conduct": "safe-conduct",
    "letters-of-attorney": "letters-of-attorney",
    "attorney-and-proxy": "letters-of-attorney",
    "alien": "alien-denizen",
    "denization-and-aliens": "alien-denizen",
    "overseas-absence": "overseas-absence",
    "pilgrimage": "pilgrimage",
    "crusade-and-holy-land": "crusade",
    "military-orders": "military-orders",
    "market-and-fair": "market-fair",
    "prise-and-purveyance": "prise-purveyance",
    "customs-and-subsidy": "custom-subsidy",
    "gaol-delivery": "gaol-delivery",
    "oyer-and-terminer": "oyer-terminer",
    "general-eyre": "eyre",
    "commission-of-the-peace": "keepers-of-peace",
    "grant-for-life": "grant-for-life",
    "church-fabric-and-ornaments": "church-fabric-art",
    "alien-priory": "alien-priory",
    "hospital-and-almshouse": "",
    "university": "university",
}


def load_authority(path):
    """Typed, non-blacklisted QIDs from the existing authority map, by tag."""
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            q = (row.get("qid") or "").strip()
            if q and row.get("match") == "typed" and q not in BAD_QID:
                out[row["tag"].strip().lower()] = q
    return out


def fmt(s):
    return "" if not s else "[%s] %s" % (s[1], s[2])


def note_for(term, facet, parent, c, total, n_early, n_framed, n_titled, act, n_back):
    if c == 0:
        return "NO HITS: the corpus does not use this word. Drop, or find the phrase it uses instead."
    pe = 100.0 * n_early / c
    pf = 100.0 * n_framed / c
    pt = 100.0 * n_titled / c
    pct = 100.0 * c / total
    bits = []
    if pct >= 8:
        bits.append("STRUCTURAL (%.1f%% of the corpus): too common to discriminate; it describes the machinery of the act, not its subject." % pct)
    elif pct >= 4:
        bits.append("BROAD (%.1f%%): check it is a subject and not a formula." % pct)
    bits.append("operative-position %.0f%%" % pe)
    bits.append("enumerated/recited %.0f%%" % pf)
    if facet == "capacity":
        bits.append("capitalised mid-sentence %.0f%%%s" % (
            pt, " -- NAME RISK: check whether these are surnames (Cook, Baker, Parker, Franklin, Marshal are all common names in this corpus) or an institution's name (Friars Preachers); a tag built on the bare word will tag the wrong thing" if pt >= 40 else ""))
    elif pt >= 60:
        bits.append("capitalised mid-sentence %.0f%% (expected for a proper noun; not itself a defect)" % pt)
    if pf >= 45:
        bits.append("USUALLY INCIDENTAL: mostly appears inside a list or a commission's recital")
    elif pe < 20 and pf < 45:
        bits.append("rarely in the opening clause; likely a detail of the act rather than its point")
    if n_back and 100.0 * n_back / c >= 2:
        bits.append("%.0f%% of hits are OCR'd index pages, not roll entries" % (100.0 * n_back / c))
    top = ", ".join("%s %d%%" % (k, round(100.0 * v / c)) for k, v in act.most_common(3))
    bits.append("act types: " + top)
    body = "; ".join(bits)
    o = OVERRIDE.get(term)
    return (o + " || " + body) if o else body


# Judgement a measurement cannot supply. Written by hand for the terms whose
# keep/cut decision is contested, or where the number alone would mislead.
OVERRIDE = {
 "homicide": "MENTIONS, MOSTLY. The word belongs to the commission formula ('to enquire touching homicides, robberies and other felonies'), not to the act. Pardons for killing never say it -- see death-of-pardon-formula, which is the real homicide tag.",
 "death-of-pardon-formula": "THE REAL HOMICIDE TAG. 'Pardon for the death of X' is how this corpus records a killing. 10,339 entries against 955 for the word homicide, an 11x ratio; the August collocation run measured 6x on the smaller corpus. Precision depends on the phrase, not the word.",
 "murder": "In this period 'murder' is the aggravated form (secret killing), not a synonym for homicide. Keep it separate from death-of-pardon-formula rather than merging.",
 "jews": "Usually a person's description, not the act's subject: 'for Master Elyas, the Jew, coming by the king's command' is about safe passage. Valuable as a person-facet filter; weak as a subject.",
 "usury": "Rare and precise, and the rarity is the point. Most hits are a condition attached to a licence ('that he lend no money at usury') rather than a prosecution.",
 "chirograph-and-archa": "Two senses share the word: the Jewish bond chest, and the office of chirographer of the Bench. Split before use, or the Jewry branch inherits court clerks.",
 "escheat": "Matched as a whole word. The old gate rejected escheat at 9.6% as too broad, but that figure counted escheator: escheat% matches 45,017 entries of which 41,090 are the officer. The noun is well under 1% and discriminates fine.",
 "treason": "Rejected by the old gate at 0.02% as too rare. Rarity is precision: these are the entries a historian comes for. Keep.",
 "arson": "Rejected by the old gate as too rare. Note the split: the word 'arson' is late and thin, while the act is usually described ('burned the houses of'), so the forms matter more than the count.",
 "trailbaston": "One entry in 584,660. Almost certainly an OCR or coverage gap rather than a true absence -- the trailbaston commissions of 1305-07 should be here. Worth chasing before deciding.",
 "sheriff": "STRUCTURAL. Nearly every writ is ADDRESSED to a sheriff. Being the addressee is not a subject. Keep as an actor/capacity filter, never as a topic.",
 "escheator": "STRUCTURAL, same reason as sheriff: the addressee of a whole genre of writs.",
 "knight": "STRUCTURAL as a word, but genuine as a status. Its value is 'all acts involving a knight', not 'this act is about knighthood'.",
 "clerk-in-orders": "STRUCTURAL and ambiguous: clerk-in-holy-orders, king's clerk, and a court's writing clerk share the word. Split or drop.",
 "justice": "STRUCTURAL. Addressee and office-holder, not a subject.",
 "manor": "STRUCTURAL: the unit almost every land act is denominated in. Useful only combined with another facet.",
 "heirs-and-inheritance": "STRUCTURAL: the word 'heirs' is in the habendum of nearly every grant ('to him and his heirs'). Not a subject on its own.",
 "grant-for-life": "The phrase 'for life' is a duration, and the duration is genuinely searchable -- but it also appears in recitals. Treat as the tenure-duration axis the 2026-08-19 spec opened, not as a subject.",
 "tenure-in-chief": "'in chief' is common and is a real tenurial fact, but the string also catches 'chief justice' and 'chief lord'. Needs a tighter form before it is trusted.",
 "oyer-and-terminer": "The commission itself is already an act type. Keep this only if the owner wants the judicial-process branch to duplicate the act-type axis; otherwise cut as a duplicate.",
 "inquisition-and-inquiry": "Overlaps the act type 'inquisition' almost exactly. Cut unless the branch is wanted.",
 "protection-and-safe-keeping": "Overlaps the act type 'protection'. Cut as a subject; the interesting part is the with-clause variant already tagged in admin.",
 "murage": "A clean, purely operative tag: 56% of hits are grants and the word means one thing. The best-behaved term in the town branch.",
 "felony-unspecified": "A catch-all. It will swallow the specific offences beneath it if applied first; use it only where nothing more specific fires.",
 "trespass": "Covers everything from a poaching case to a procedural form of action. Too undifferentiated to be a useful leaf on its own.",
 "merchant": "Both an occupation and, in 'merchants of Lucca', a corporate actor. The foreign-merchants term is the discriminating one.",
 "castle-custody-and-repair": "The word 'castle' is mostly a place, and places are already a facet. Keep only the custody and repair senses, which this form does not yet separate.",
 "wool": "Genuinely about wool most of the time -- the customs and export machinery runs on it. One of the strongest commodity tags.",
 "highway-robbery": "Explicit highway robberies are a handful; the 2026-08-19 spike measured 9 against 1,116 robberies overall. The real ones that never use the word are an AI-layer problem, not a keyword one.",
 "expulsion-of-the-jews": "Matched by proximity because the corpus has no set phrase for it. A tiny, hand-checkable set -- verify each before keeping.",
 "friar": "The high capitalisation is 'Friars Preachers' as an institution, not a surname. Safe.",
 "marshal": "Half the hits are the Marshal family. The office and the name need separating before this is usable.",
 "forester-and-parker": "Parker is a very common surname. Split forester (reliable) from parker (mostly people).",
 "widow-and-dower-assignment": "'late the wife of' is a formula for identifying a woman, not a statement that the entry concerns her widowhood. High count, low aboutness.",
 "debt-to-the-crown": "'owes' and 'debt' are the boilerplate of the Fine and Close rolls. Structural in those series, meaningful in none.",
 "safe-conduct": "Already an act type (safe_conduct). Keep here only if the subject tree is meant to mirror it.",
 "villein-bondman": "Small, precise, and socially the most interesting thing in the capacity facet. Do not cut for size.",
 "yeoman": "The owner named this one in the design. It is clean: low capitalisation, operative position.",
 "husbandman": "Almost all hits are the OCR-settled spelling 'husbondman' (2,859 occurrences) rather than the modern one. A reminder that the form list, not the concept, decides the count.",
}


if __name__ == "__main__":
    sys.exit(main())
