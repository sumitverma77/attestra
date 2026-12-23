"""Find facts printed in sentences, from the standard wording of an Indian offer document. No AI.

Each rule points at words on a page. The value is read from that place later, so a rule cannot make one up.
"""
import re
from datetime import datetime

from ..core.numbers import NumberError, comparable, display, parse_number
from .suggest import CALCULATED, Absent, Found, Seen, Worked

_DATE = r"(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}"
_DAY = r"(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day ?, )?"
_FIRM = r"(?:[A-Z][^\s,;:]*|\([A-Z][^)\s]*\)|&|and|of)"  # one word of a company name
_FORMER = r"\((?:formerly|previously|erstwhile)[^)]*\)"
_FIRMS = rf"((?:(?:{_FIRM},?|{_FORMER}(?=,| and )) )*?(?:Limited|LLP)(?:(?: {_FORMER})?(?:,| and|, and) (?:{_FIRM} )+?(?:Limited|LLP))*)"
_REGISTRAR = rf"((?:(?!Registrar){_FIRM} ){{1,8}}?(?:Limited|LLP))"
_BSE, _NSE = r"BSE Limited", r"(?:the )?National Stock Exchange of India Limited"
_NAMED = r"(?: \([^)]{1,30}\))?"

# For each field, wordings in order of preference. Group 1 is the value.
OFFER = {
    "ISSUE.REGISTRAR": [rf"Registrar to the (?:Offer|Issue)(?: ?/ ?Registrar)?:? {_REGISTRAR}"],
    "ISSUE.LEAD_MANAGERS": [rf"(?i:book running lead managers?) to the (?:Offer|Issue),? (?:being|namely),? {_FIRMS}",
                            rf"(?i:book running lead managers?),? (?:being|namely),? {_FIRMS}"],
    "ISSUE.OPEN_DATE": [rf"(?:Offer|Issue) Opening Date (?:(?!Closing Date).){{0,260}}?being {_DAY}({_DATE})",
                        rf"(?i:opens on):? {_DAY}({_DATE})"],
    "ISSUE.CLOSE_DATE": [rf"(?:Offer|Issue) Closing Date (?:(?!Opening Date).){{0,260}}?being {_DAY}({_DATE})",
                         rf"(?i:closes on)(?:\(\d\))?:? {_DAY}({_DATE})"],
    "ISSUE.LISTING_DATE": [rf"(?i:commencement of trading)(?:(?!Offer|Issue).){{0,90}}?on or about {_DAY}({_DATE})"],
    "ISSUE.EXCHANGES": [rf"(?:proposed to be |to be )listed on .{{0,60}}?({_BSE}{_NAMED} and {_NSE}|{_NSE}{_NAMED} and {_BSE})",
                        r"(?:proposed to be |to be )listed on .{0,60}?((?:SME [Pp]latform|EMERGE [Pp]latform) of (?:BSE|NSE|National Stock Exchange of India)(?: Limited)?)"],
    "ISSUE.FACE_VALUE": [r"(?i:face value of (?:the |our )?equity shares? is) ((?:₹|Rs\.?|`) ?\d+(?:\.\d+)?)(?:/-)? each"],
    "ISSUE.OBJECTS": [r"objects of the (?:Offer|Issue) (?:are|is) to (\(i\) .{20,950}?)(?=\. )",
                      r"objects of the (?:Offer|Issue) (?:are|is) to ([a-z].{20,950}?)(?=\. | aggregating|; )"],
    "ISSUER.PROMOTERS": [r"Promoters? of our Company,? (?:being|namely|are|is),? ([A-Z].{2,950}?)\.? (?:For (?:further )?details|As (?:on|of|at) the date)",
                         r"PROMOTERS? OF OUR COMPANY(?:,? (?:IS|ARE)|:) ([A-Z].{2,950}?) (?=DETAILS OF|INITIAL PUBLIC|THE (?:OFFER|ISSUE))",
                         r"OUR PROMOTERS?: ([A-Z].{2,950}?) (?=DETAILS OF|INITIAL PUBLIC|THE (?:OFFER|ISSUE))"],
    "ISSUER.INCORPORATED": [rf"Company was (?:originally )?incorporated .{{0,330}}?certificate of incorporation dated ({_DATE})"],
    "ISSUER.REG_OFFICE": [r"Registered (?:and Corporate )?Office: (.{20,195}?,? India)(?=[ ;]|, Corporate)",
                          r"Registered (?:and Corporate )?Office:? ((?!of |is |The |was )[A-Z0-9].{15,170}?,? India(?:,? \d{6})?),? Tel"],
    "FIN.CONTINGENT": [r"(?i:summary of (?:our )?contingent liabilities)(?!.{0,40}\.{5}).{0,500}? Total ([\d,]+\.\d+) (?!-|[\d,]+\.\d)"],
    "CAP.PROMOTER_PRE_SHARES": [r"\(A\) Promoters? (?:and|&) Promoter Group \d{1,3} ((?:\d{1,3},)*\d{1,3},\d{3})(?= )(?=(?: \S+){0,4} \1 )"],
    "MARKET.PEER_PE": [r"P/E (?i:ratio).{0,80}? Lowest [\d.]+ (?:Industry )?(?:Average|Composite) (\d+\.\d+)(?= )"],
}
_AGENCY = (r"((?i:crisil ratings|care ratings|icra limited|india ratings(?: and research| & research)?|acuit[eé] ratings(?: & research)?"
           r"|infomerics ratings|brickwork ratings))")
RATING = {
    "RATING.AGENCY": [_AGENCY],
    "RATING.DATE": [rf"(?i:rating rationale|press release|rationale) (?:.{{0,60}}? )?({_DATE})"],
}
EXCHANGE_PAGE = {
    "ISSUE.SEGMENT": [r"(\((?:Main ?[Bb]oard|SME)\)) IPO"],
    "ISSUE.REGISTRAR": [rf"(?:Name of the Registrar|Registrar to (?:the )?Issue) {_REGISTRAR}"],
    "ISSUE.LEAD_MANAGERS": [rf"Book Running Lead Managers? {_FIRMS}(?= Sponsor Bank| Registrar| Categor)"],
    "ISSUE.OPEN_DATE": [r"Issue Period (\d{1,2}-[A-Z][a-z]{2}-\d{4}) to "],
    "ISSUE.CLOSE_DATE": [r"Issue Period \d{1,2}-[A-Z][a-z]{2}-\d{4} to (\d{1,2}-[A-Z][a-z]{2}-\d{4})"],
    "ISSUE.FACE_VALUE": [r"Face Value ((?:₹|Rs\.?) ?\d+(?:\.\d+)?) per Equity Share"],
}
RULES = {"RHP": OFFER, "Other": OFFER, "NSE data": EXCHANGE_PAGE, "Rating rationale": RATING, "Price band advertisement": {}}
NUMBERS = {"MARKET.PEER_PE", "ISSUE.FACE_VALUE", "FIN.CONTINGENT", "CAP.PROMOTER_PRE_SHARES"}
_SIZE = 1000  # the longest value a fact can hold
_COMPILED = {id(rules): {c: [re.compile(p) for p in ps] for c, ps in rules.items()} for rules in {id(r): r for r in RULES.values()}.values()}


def _joined(words):
    """The page as one line of text, and the word at each position in it."""
    text, at = [], []
    for i, w in enumerate(words):
        text.append(w.text)
        at += [i] * (len(w.text) + 1)
    return " ".join(text), at


def _fit(text: str) -> str | None:
    """The sentence, or its first part up to a semicolon. None when it is too long: half a sentence can say the opposite."""
    text = text.strip()
    if len(text) > _SIZE:
        text = text.split(";")[0]
    return text.rstrip(" ,;:.") if len(text) <= _SIZE else None


def _point(code, page, words, at, m) -> Found | None:
    if code in NUMBERS:
        inside = range(at[m.start(1)], at[m.end(1) - 1] + 1)
        return Found(code=code, period="-", page=page, word=next(i for i in inside if re.search(r"\d", words[i].text)), quote=None)
    return Found(code=code, period="-", page=page, word=None, quote=quote) if (quote := _fit(m[1])) else None


def _worked(code, page, raw, row_label, words=(), parts=()) -> Worked:
    return Worked(code=code, period="-", page=page, word=None, quote=None, raw=raw, row_label=row_label, words=list(words), parts=list(parts))


_SPLIT = re.compile(r"not (more|less) than (\d{1,2})(?:\.0+)?% of the (?:Net )?(?:Offer|Issue)(?:(?!\d%).){0,140}?(Qualified Institutional|QIB|Non-Institutional|NIB|Retail|RIB)")
_SOLD = re.compile(r"Promoter (?:Group )?Selling Shareholder (?i:up to) ((?:\S+ ){2})")
# A long-term rating carries an outlook, which a short-term one never does. Each agency has its own mark and punctuation.
_GRADE = re.compile(r"(?<!from )(?<!rated )(?:(?i:crisil|care|ind|acuit[eé]|ivr|bwr) |\[ICRA\] ?)((?:AAA|AA|A|BBB|BB|B|C)[+-]?) ?[/;(]? ?\(?((?i:stable|positive|negative))\b")
_LISTED = re.compile(rf"(?i)commencement ?of ?trading.{{0,120}}?about ?(?:[a-z]+day)?[ ,.]*({_DATE.split(')')[0][3:]})[ ,.]*(\d{{1,2}})[ ,.]+(20\d\d)(?!\d)")


def _rating(joined, notes, seen, how="PRINTED") -> list[Found]:
    """The long-term rating and its outlook. Nothing when the document shows more than one, such as a parent's."""
    hits = [(page, words, at, m) for page, words, text, at in joined for m in _GRADE.finditer(text)]
    if len(shown := sorted({f"{m[1]} {m[2].capitalize()}" for *_, m in hits})) > 1:
        notes.append(f"More than one long-term rating is shown: {', '.join(shown)}. Enter the company's current rating by hand")
    if len(shown) != 1:
        return []
    for page, *_, m in hits:
        seen += [Seen("RATING.GRADE", "-", page, comparable("", None, m[1]), how), Seen("RATING.OUTLOOK", "-", page, comparable("", None, m[2]), how)]
    page, words, at, m = hits[0]
    quote = " ".join(w.text for w in words[at[m.start()]:at[m.end() - 1] + 1])
    return [Found(code=c, period="-", page=page, word=None, quote=quote) for c in ("RATING.GRADE", "RATING.OUTLOOK")]


def _listing(joined, notes) -> list[Worked]:
    """The planned listing date in an advertisement. It is usually a scan, so only a date that is clearly whole is taken, and no figures."""
    for page, _, text, at in joined:
        if m := _LISTED.search(text):
            try:
                day = datetime.strptime(f"{m[1]} {m[2]} {m[3]}", "%B %d %Y")
            except ValueError:
                continue
            notes.append("Prices and share counts are not taken from an advertisement, because digits can be lost when a scan is read")
            return [_worked("ISSUE.LISTING_DATE", page, f"{day:%B} {day.day}, {day.year}", "Planned date trading starts (on or about)",
                            range(at[m.start(1)], at[m.end(3) - 1] + 1), m.groups())]
    return []


def _split(joined, seen) -> list[Worked]:
    """The share of the offer kept for each kind of investor, when one page states all three."""
    found = []
    for page, _, text, at in joined:
        got, words = {}, []
        for m in _SPLIT.finditer(text):
            who = {"Q": "QIB", "N": "Non-institutional", "R": "Retail"}[m[3][0]]
            if who not in got:
                got[who] = f"not {m[1]} than {m[2]}%"
                words += range(at[m.start()], at[m.end() - 1] + 1)
        if len(got) == 3:
            said = "; ".join(f"{k} {got[k]}" for k in ("QIB", "Non-institutional", "Retail"))
            seen.append(Seen("ISSUE.RESERVATION", "-", page, comparable("", None, said)))
            found = found or [_worked("ISSUE.RESERVATION", page, said, "Share of the net offer for each category", words, got.values())]
    return found


# Statements that the company itself issues no new shares. Any two of them are needed, and nothing that says otherwise.
_NO_FRESH = {
    "the cover shows no fresh issue": re.compile(r"(?i)fresh issue size .{0,200}?offer for sale (?:not applicable|n\.?a\.?|nil)(?= )"),
    "the company gets no proceeds from the offer": re.compile(
        r"(?i)our company (?:will|shall) not receive any (?:portion of the )?proceeds (?:from|of) the (?:offer|issue)(?! for sale)\b"),
    "the offer is only an offer for sale": re.compile(r"(?i)the (?:offer|issue) (?:is|comprises|consists)(?: of)? (?:entirely|solely|only) (?:of )?an offer for sale"),
    "there is no fresh issue": re.compile(r"(?i)(?:there is|does not (?:include|have|comprise)) (?:no|any|a) fresh issue"),
}
_FRESH = re.compile(r"Fresh Issue (?:\([^)]{1,30}\) )?(?:of|by|comprising|aggregating|component|portion)\b|(?i:proceeds (?:of|from) the fresh issue)")
_FRESH_SIZE = re.compile(r"(?i:fresh issue)(?:(?!(?i:offer for sale|reservation|pre-ipo|private placement)|\[●\] (?i:million|crore|lakh)).){0,160}?(?i:aggregating (?:up ?to )?)(?:₹|Rs\.?|INR) ?([\d,]+(?:\.\d+)?) (?i:(million|crore|lakh))s?\b")


def _fresh_issue(joined, notes) -> list[Found]:
    """The amount of new money raised, or that there is none because every share comes from existing holders."""
    sizes = [(page, m) for page, _, text, _ in joined for m in _FRESH_SIZE.finditer(text)]
    if len({(m[1], m[2].lower()) for _, m in sizes}) == 1:
        page, m = sizes[0]
        return [Worked(code="ISSUE.FRESH_AMOUNT", period="-", page=page, word=None, quote=None, raw=m[1], scale=m[2].upper(),
                       row_label="Fresh issue aggregating up to")]
    if sizes:
        notes.append(f"Different fresh issue amounts are shown on pages {', '.join(str(p) for p in dict.fromkeys(p for p, _ in sizes))}. Enter it by hand")
        return []
    said, last = {}, {}
    for what, shape in _NO_FRESH.items():
        if hit := next(((page, at[m.end() - 1]) for page, _, text, at in joined if (m := shape.search(text))), None):
            said[what], last[hit[0]] = hit
    if len(said) < 2 or any(_FRESH.search(text) for _, _, text, _ in joined):
        return []
    return [Absent(code="ISSUE.FRESH_AMOUNT", period="-", page=(first := min(said.values())), word=last[first], quote=None,
                   reason="Offer for sale only: " + "; ".join(f"{what} (page {page})" for what, page in said.items()))]


def _promoters_after(joined, found) -> list[Worked]:
    """Promoter group shares before the offer, less those it offers for sale."""
    before = next((f for f in found if f.code == "CAP.PROMOTER_PRE_SHARES"), None)
    page, sold = max(((p, _SOLD.findall(t)) for p, _, t, _ in joined), key=lambda x: len(x[1]), default=(0, []))
    if not before or not sold:
        return []
    words = next(w for p, w, _, _ in joined if p == before.page)
    try:
        if any(not re.fullmatch(r"[\d,]{4,} (?i:equity) ", n) for n in sold):
            return []  # one is blank or in rupees, so the sum would be too low
        sold = [n.split()[0] for n in sold]
        left = parse_number(words[before.word].text) - sum(parse_number(n) for n in sold)
    except NumberError:
        return []
    return [_worked("CAP.PROMOTER_POST_SHARES", page, display(left, "SHARES"), f"{CALCULATED}{words[before.word].text} shares before the offer (page "
                    f"{before.page}) less {' + '.join(sold)} offered for sale")] if left >= 0 else []


_POST = re.compile(r"(?i)chair|manag|whole|non|executive|independent|director|nominee|additional|joint|vice|founder|chief")


def _board(joined) -> list[Worked]:
    """Names in the directors' table. Each director has an eight-digit number (DIN), which marks the row.

    The table is known by its headings, not by the sentence before it. Every row must name a post, or nothing is used."""
    names, start, places, on, column = [], None, [], {}, None
    for page, words, text, _ in joined:
        if start is None and not re.search(r"\bName\b.{0,40}\bDesignation\b.{0,40}\bDIN\b", text):
            continue
        numbers = [w for w in words if re.fullmatch(r"\d{8}", w.text)]
        dins = [w for w in words if w.text == "DIN" and any(n.y0 > w.y0 and abs(n.mid[0] - w.mid[0]) < 0.08 for n in numbers)]
        if dins:
            din = dins[0]
            head = [w for w in words if abs(w.mid[1] - din.mid[1]) < (din.y1 - din.y0) * 1.5]
            name, post = (next((w for w in head if w.text == x and w.x0 < din.x0), None) for x in ("Name", "Designation"))
            if not name or not post or not name.x0 < post.x0:
                break
            top, middle = din.y0, din.mid[0]
        elif start and page == start + max(len(on) - 1, 0) + 1:  # it runs on without repeating its headings
            top, middle = 0, column
        else:
            break
        rows = [n for n in numbers if n.y0 > top and abs(n.mid[0] - middle) < (0.08 if dins else 0.02)]
        if len(rows) < (2 if start is None and "Our Board comprises" not in text else 1):
            break
        column = rows[0].mid[0]
        tall = rows[0].y1 - rows[0].y0
        same = lambda row: sorted((w for w in words if abs(w.mid[1] - row.mid[1]) < tall * 0.5 and w.x1 <= row.x0), key=lambda w: w.x0)
        # headings are centred over their columns, so the edge of the second column is taken from the rows themselves
        firsts = [next((w.x0 for w in same(row)[1:] if _POST.match(w.text)), None) for row in rows]
        under = any(w.text == "Designation:" for w in words)  # the post is printed below the name
        if not under and None in firsts:
            return []
        edge = None if under else min(firsts)
        edge = rows[0].x0 if under else edge
        got = []
        for n, row in enumerate(rows):
            line, end = row.y0 - tall / 2, rows[n + 1].y0 - tall / 2 if n + 1 < len(rows) else 1
            mine = []
            for w in sorted((w for w in words if w.x1 < edge + 0.002 and line <= w.y0 < end), key=lambda w: (round(w.y0, 2), w.x0)):
                if w.text == "Designation:" or mine and w.y0 - mine[-1].y0 > tall * 1.6:
                    break  # the post, or the next paragraph, not a wrapped name
                mine.append(w)
            got.append(mine)
        start = start or page
        for mine in got:
            places += [i for i, w in enumerate(words) if page == start and any(w is x for x in mine)]
            on[page] = on.get(page, 0) + 1
            names.append(re.sub(r"[*#^@&$]|\(\d\)", "", " ".join(w.text for w in mine)).strip())
    together = ", ".join(names)
    return [_worked("ISSUER.BOARD", start, together, f"Names of the {len(names)} directors in the table"
                    + (": " + ", ".join(f"{n} on page {p}" for p, n in on.items()) if len(on) > 1 else ""), places,
                    names[:on[start]])] if names and all(names) and len(together) <= _SIZE else []


_ROUTE = {"MAINBOARD": re.compile(r"(Regulation 6 ?\((?:1|2)\)) of (?:the )?(?:SEBI|Securities and Exchange)"),
          "SME": re.compile(r"(Regulation 229 ?\((?:1|2)\)) of (?:the )?(?:SEBI|Securities and Exchange)")}


def _segment(joined, seen) -> list[Worked]:
    """Mainboard or SME: each has its own eligibility rule in the SEBI (ICDR) Regulations, and the document names the one it uses."""
    hits = {}
    for name, shape in _ROUTE.items():
        for page, _, text, at in joined:
            if m := shape.search(text):
                seen.append(Seen("ISSUE.SEGMENT", "-", page, comparable("", None, name)))
                hits.setdefault(name, (page, m[1], range(at[m.start(1)], at[m.end(1) - 1] + 1)))
    if len(hits) != 1:
        return []
    [(name, (page, rule, words))] = hits.items()
    return [_worked("ISSUE.SEGMENT", page, name, f"The offer is made under {rule} of the SEBI (ICDR) Regulations", words, [rule])]


_NOT_DEFAULTER = re.compile(r"(?i)\b((?:none of|neither) (?:our|the) company\b[^.;]{0,110}?wilful defaulters?)\b")


def _no_default(joined) -> list[Worked]:
    """The company's own statement that it is not a wilful defaulter. It is only a suggestion: a person checks the RBI list and the years."""
    for page, _, text, at in joined:
        if m := _NOT_DEFAULTER.search(text):
            return [_worked("COND.NO_DEFAULT", page, "YES", f"The document says: {m[1]}. Check the RBI list and the years too",
                            range(at[m.start(1)], at[m.end(1) - 1] + 1), [m[1]])]
    return []


_DESK = re.compile(r"(?i)book running lead managers?\b.{0,120}?contact person(?:\(s\))?(?: (?:e-?mail|telephone|and|id)\b)*")
_FIRM = re.compile(r"\s*((?:M/s )?[A-Z][\w&.,()’' -]*? (?:Limited|LLP))\b(?: \((?i:formerly|previously)[^)]*\))?")


def _managers(joined, found, notes, seen) -> list[Worked]:
    """The contact table on the cover lists every lead manager, one e-mail address each. It fills a gap, or shows that a list is cut short."""
    for page, _, text, at in joined[:4]:
        if not (m := _DESK.search(text)):
            continue
        end = text.find("REGISTRAR", m.end())
        part = text[m.end():end if end > 0 else m.end() + 1500]
        mails = [x.end() for x in re.finditer(r"\S+@\S+", part)]
        # one block for each manager: from the end of the last contact detail to its own e-mail address
        tail = re.compile(r"(?:\s*(?i:tel(?:ephone)?(?: no\.?)?):?[\s+\d/()-]+)?")
        starts = [0, *(tail.match(part, x).end() for x in mails[:-1])]
        firms = [_FIRM.match(part, x) for x in starts]
        if not mails or not all(firms):
            firms = []
        names = [f[1] for f in firms]
        now = next((f for f in found if f.code == "ISSUE.LEAD_MANAGERS"), None)
        said = (now.quote or "").lower() if now else ""
        if now and len(re.findall(r"\b(?:limited|llp)\b(?![^(]*\))", said)) >= len(mails) and all(n.lower() in said for n in names):
            return []
        if now:
            found.remove(now)
            if not names:  # a list cut short. A different name stays in `seen`, so a person settles which one is right
                seen[:] = [s for s in seen if s.code != "ISSUE.LEAD_MANAGERS"]
            notes.append(f"Page {page} lists {len(mails)} lead manager(s), which does not match the names on page {now.page}. Check the lead managers")
        if names:
            return [_worked("ISSUE.LEAD_MANAGERS", page, ", ".join(names), "The lead managers in the contact table",
                            [i for f, x in zip(firms, starts) for i in range(at[m.end() + f.start(1)], at[m.end() + f.end(1) - 1] + 1)], names)]
        return []
    return []


_CASES = re.compile(r"Against (?:our|the) Company ((?:(?:Nil|NIL|N\. ?A\.?|NA|N/A|Not [Aa]pplicable|-|\d[\d,]*(?:\.\d+)?)(?:\(\d\))*[*#@^$]* ){4,8})")


def _legal(joined, notes) -> None:
    """Counts of cases against the company, as printed. Whether any is material is for a person to say."""
    for page, _, text, _ in joined:
        if m := _CASES.search(text + " "):
            notes.insert(0, f"Page {page} lists the cases against the company as: {m[1].strip()}. Read the columns there, then answer 'No material legal cases'")
            return


_BOTH = re.compile(r"\(A\) ([\d,]{6,}) \d{1,3}\.\d+(?:(?!\(A\)).){0,900}?Promoter Group(?:(?!\(A\)).){0,1500}?\(B\) ([\d,]{4,}) \d{1,3}\.\d+"
                   r"(?:(?!\(A\)).){0,60}?\(A ?\+ ?B\) ([\d,]{6,}) \d{1,3}\.\d+")


def _promoters_before(joined, seen) -> list[Found]:
    """Shares of the promoters and of their group, when a table prints both and a total that they add up to."""
    for page, _, text, at in joined:
        if (m := _BOTH.search(text)) and "Promoter" in text[:m.start()]:
            first, rest, total = map(parse_number, m.groups())
            if first + rest == total:
                seen.append(Seen("CAP.PROMOTER_PRE_SHARES", "-", page, comparable("", total, ""), "SUM", f"the two parts on page {page} add up to it"))
                return [Found(code="CAP.PROMOTER_PRE_SHARES", period="-", page=page, word=at[m.start(3)], quote=None)]
    return []


_NONE_OWED = re.compile(r"(?i)(?:our|the) company did not have any contingent liabilities")


_LOCKED = re.compile(r"(?i:locked?[- ]in for a period of (?:six|6) months)(?:(?!\. [A-Z]).){0,160}?(?i:other than|except(?: for)?),? (?i:the )?Equity Shares held by (.{3,400}?),? "
                     r"(?i:(?:all |both |each )?(?:of )?(?:which|whom) |who (?:is|are)|(?:being|each) (?:an? )?(?:SEBI|registered|AIF|VCF|Category))")
_LOCK_RULE = re.compile(r"(?i)pre-(?:offer|issue) equity share capital.{0,260}?locked?[- ]in for a period of (?:six|6) months")
_UP_TO = re.compile(r"(?i)\bup to (\d{1,3}(?:,\d{2,3})*) equity shares")
_bare = lambda text: re.sub(r"[^a-z0-9]", "", text.lower())


def sellers(joined, total) -> tuple[int, set] | None:
    """A page whose list of sellers adds up to the whole offer for sale. The list can run onto the next page."""
    per_page = {page: [n for x in _UP_TO.findall(text) if (n := parse_number(x)) != total] for page, _, text, _ in joined}
    for page, sold in per_page.items():
        for listed in (sold, sold + per_page.get(page + 1, [])):
            if len(sold) > 1 and sum(listed) == total:
                return page, set(listed)
    return None


def locked_in(joined, numbers: dict, notes) -> list[Worked]:
    """Other holders' shares that cannot be sold for six months: all of them, less those sold in the offer and those of the
    funds that the document exempts by name. Nothing when a holding is not clear. A person always checks this one."""
    total, before, after, sale = (numbers.get(c) for c in ("CAP.PRE_ISSUE_SHARES", "CAP.PROMOTER_PRE_SHARES", "CAP.PROMOTER_POST_SHARES", "ISSUE.OFS_SHARES"))
    rule = next((page for page, _, text, _ in joined if _LOCK_RULE.search(text)), None)
    if rule is None or None in (total, before, after):
        return []
    if sale is None:
        if any("Selling Shareholder" in text or re.search(r"(?i)offer for sale (?:of|by|\(\d\)|up to)", text) for _, _, text, _ in joined):
            return []  # others sell too, but the number is not known
        sale = 0
    free, said = 0, []
    for page, _, text, _ in joined:
        if m := _LOCKED.search(text):
            rule = page
            for name in re.split(r",? and |, ", m[1]):
                letters = [re.escape(x) for x in re.findall(r"[A-Za-z0-9]+", name)]
                if not letters:
                    continue
                shape = re.compile(r"[^A-Za-z0-9]{1,4}".join(letters) + r"\W{1,3}([\d,]{5,}) \d{1,2}\.\d{1,2}\b", re.I)
                held = {parse_number(n) for _, _, t, _ in joined for n in shape.findall(t)}
                if len(held) != 1:
                    notes.append(f"Page {page} exempts {name.strip()} from the lock-in, but its holding is not clear. Work out other holders' locked-in shares by hand")
                    return []
                free += (one := held.pop())
                said.append(f"{display(one, 'SHARES')} of {name.strip()}")
            break
    locked = total - before - (sale - (before - after)) - free
    if locked < 0:
        return []
    notes.append(f"Other holders' locked-in shares were worked out from the rule on page {rule}. Employee option shares can also be exempt, so check them")
    text = (f"{CALCULATED}{display(total, 'SHARES')} shares - {display(before, 'SHARES')} of promoters - {display(sale - (before - after), 'SHARES')} "
            f"others sell" + (f" - {display(free, 'SHARES')} exempt" if free else ""))
    if said:
        notes.append(f"Exempt from the lock-in (page {rule}): " + "; ".join(said))
    return [_worked("CAP.LOCKED_IN_SHARES", rule, display(locked, "SHARES"), text)]


_USE = re.compile(r"(?i)(?:utili[sz]ation|use) of (?:the )?net proceeds|objects of the (?:fresh issue|offer|issue)|proposed to be (?:utili[sz]ed|funded|deployed)")


def _objects(joined) -> list[Worked]:
    """The table that says how the new money is used: each purpose, down to general corporate purposes."""
    for page, words, text, _ in joined:
        if "....." in text or not _USE.search(text) or not re.search(r"(?i)general corporate purposes?", text):
            continue
        rows = []
        for i, w in sorted(enumerate(words), key=lambda x: x[1].mid[1]):  # by place: an amount can be stored after the whole wrapped text
            if rows and abs(w.mid[1] - words[rows[-1][0]].mid[1]) < (w.y1 - w.y0) * 0.5:
                rows[-1].append(i)
            else:
                rows.append([i])
        rows = [sorted(row, key=lambda i: words[i].x0) for row in rows]

        def amounts(row):  # the figures that end the row
            ends = []
            for i in reversed(row):
                if words[i].x0 < 0.3 or not re.fullmatch(r"(?:[\d,]+\.\d+|\[?●\]?|\d{1,3}(?:,\d{2,3})+|[-–])(?:\(\d\))*[*#^]*", words[i].text):
                    break
                ends.append(i)
            return ends
        said = lambda row: " ".join(words[i].text for i in row)
        number, mark = re.compile(r"\(?(?:\d{1,2}|[a-z]|[ivx]+)[.)]", re.I), re.compile(r"(?:\s*(?:\(\d\)|[*#^]))+$")
        for last, row in enumerate(rows):  # the table ends with this purpose, so it is read up to there
            if not amounts(row) or not re.search(r"(?i)general corporate purposes?$", mark.sub("", said([i for i in row if i not in amounts(row)]))):
                continue
            numbered = bool(number.fullmatch(words[row[0]].text))
            items = []  # a purpose starts with its number, or with its amount if the table has no numbers, and can wrap
            for row in rows[:last + 1]:
                amount = amounts(row)
                label = [i for i in row if i not in amount]
                first, starts = words[row[0]], bool(number.fullmatch(words[row[0]].text))
                label = label[1:] if starts else label
                if re.match(r"(?i)(?:total|(?:gross |net )?proceeds|\(?less|particulars|objects? )", said(label)) and first.x0 < 0.5:
                    items = []  # the heading, or the sum of another table
                elif starts if numbered else amount and label and first.x0 < 0.5:
                    if numbered and re.fullmatch(r"\(?1[.)]", first.text):
                        items = []
                    items.append([label, bool(amount)])
                elif items and not label and amount and not items[-1][1]:
                    items[-1][1] = True  # an amount set between the lines of its text
                elif items and label and (not amount or not items[-1][1]) and first.x0 < 0.5:
                    items[-1][0] += label
                    items[-1][1] = items[-1][1] or bool(amount)
            names = [mark.sub("", said(x[0])).strip() for x in items]
            whole = lambda n: 8 < len(n) < 400 and n[0].isupper() and n.count("(") == n.count(")") and not n.endswith((",", " of", " and", " the", " at", " in"))
            if len(names) > 1 and all(x[1] for x in items) and all(map(whole, names)) and len("; ".join(names)) <= _SIZE:
                return [_worked("ISSUE.OBJECTS", page, "; ".join(names), "Use of the net proceeds, as listed", [i for x in items for i in x[0]], names)]
    return []


def _others(joined, code, names, own) -> Seen | None:
    """Other pages that print these names. Together they must have every one."""
    wanted, pages_ = {_bare(n) for n in names}, []
    if any(len(n) <= 5 for n in wanted):
        return None
    for page, _, text, _ in joined:
        if page not in own and wanted and (here := {n for n in wanted if n in (plain := _bare(text))}):
            wanted -= here
            pages_.append(page)
    return Seen(code, "-", pages_[0], "", "NAMES") if pages_ and not wanted else None


def read(kind: str, page_words, seen=None) -> tuple[list[Found], list[str]]:
    """`page_words` is [(page number, words)]. Returns the places found and what to look up by hand.

    `seen` collects every page that gives a value for a field, to confirm the one that is used."""
    seen = [] if seen is None else seen
    rules = RULES.get(kind)
    if rules is None:
        return [], []
    joined, best, notes = [(n, w, *_joined(w)) for n, w in page_words if w], {}, []
    for page, words, text, at in joined:
        for code, wordings in _COMPILED[id(rules)].items():
            for rank, wording in enumerate(wordings):
                if (m := wording.search(text)) and (place := _point(code, page, words, at, m)):
                    if code not in best or rank < best[code][0]:  # an earlier page keeps the same wording
                        best[code] = rank, place
                    if code != "FIN.CONTINGENT":  # its unit is not known here
                        try:
                            number = parse_number(re.sub(r"^(?:₹|Rs\.?|`)", "", words[place.word].text).strip("/-")) if code in NUMBERS else None
                            seen.append(Seen(code, "-", page, comparable(code, number, place.quote or "")))
                        except NumberError:
                            pass
                    break
    found = [f for _, f in best.values()]
    if rules is RATING:
        found += _rating(joined, notes, seen)
    if kind == "Price band advertisement":
        found += _listing(joined, notes)
    if rules is OFFER:
        new_money = _objects(joined)
        if new_money and not any(f.code == "ISSUE.OBJECTS" for f in found):
            found += new_money
        if not any(f.code == "CAP.PROMOTER_PRE_SHARES" for f in found):
            found += _promoters_before(joined, seen)
        found += _fresh_issue(joined, notes) + _split(joined, seen) + _promoters_after(joined, found) + (board := _board(joined))
        found += _managers(joined, found, notes, seen) + _segment(joined, seen) + _no_default(joined) + _rating(joined, notes, seen, "ASIDE")
        _legal(joined, notes)
        if not any(f.code == "FIN.CONTINGENT" for f in found):
            if none := next(((page, at[m.start()], m[0]) for page, _, text, at in joined if (m := _NONE_OWED.search(text))), None):
                found.append(Absent(code="FIN.CONTINGENT", period="-", page=none[0], word=none[1], quote=None, reason=f"Page {none[0]} says: {none[2]}"))
        lists = {"ISSUER.BOARD": board[0].raw.split(", ")} if board else {}
        if promoters := next((f.quote for f in found if f.code == "ISSUER.PROMOTERS"), None):
            lists["ISSUER.PROMOTERS"] = re.split(r",? and |, ", promoters)
        for code, names in lists.items():
            own = next(f for f in found if f.code == code)
            if again := _others(joined, code, names, {own.page, *map(int, re.findall(r"on page (\d+)", getattr(own, "row_label", "")))}):
                seen.append(again._replace(value=comparable(code, None, own.quote or getattr(own, "raw", "")), text="every name is"))
        for page, _, text, _ in joined:
            if not board and re.search(r"Board of Directors Our Board comprises", text):
                notes.append(f"Page {page} lists the directors in a table. Enter the board of directors by hand")
                break
        if any(re.search(r"Underwriters? \[●\]", t) for _, _, t, _ in joined):
            notes.append("The underwriters are left blank, [●], in this document")
        if (f := next((f for f in found if f.code == "FIN.CONTINGENT"), None)):
            notes.append(f"Contingent liabilities are from page {f.page}. Check the date they are stated at")
    return found, notes
