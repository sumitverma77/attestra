"""List the business overview, strategies and numbered risks of an offer document, as printed. No AI.

It goes by layout, not by any company's wording: a heading is its own paragraph, and risks are numbered down one left edge.
"""
import re
from dataclasses import dataclass

from . import pages

KINDS = {"RHP", "Other"}
LONGEST = 1500
_RISKS = re.compile(r"(?i)\binternal risks?\b|\brisks? (?:factors? )?(?:relating|related|specific) to (?:our|the) (?:business|company|issuer)\b")
_CONTENTS = "....."
_SECTION = re.compile(r"^(?:\d+ )?SECTION [IVX]+\b")
_NUMBERED = re.compile(r"(\d{1,3})[.)]")
_LISTS = {"STRENGTH": re.compile(r"(?:our)?(?:key|core)?(?:competitive|business)?strengths?|(?:our)?competitiveadvantages?"),
          "STRATEGY": re.compile(r"(?:our)?(?:key)?(?:business|growth)?strateg(?:y|ies)")}
_OVERVIEW = re.compile(r"(?:Overview|OVERVIEW|Business Overview) ((?:We |Our Company|The Company|Incorporated |Established |Founded |[A-Z][\w&.,'’ -]{2,80}? (?:Limited|Ltd\.?) )"
                       r"(?:(?!Overview|OVERVIEW).){20,1400}?(?<!Pvt)(?<!Ltd)(?<!No)(?<!Rs)\.)(?= [A-Z])")
# What a lender or investor asks about in any company. The first risk on each subject is chosen, after the ones printed first.
TOPICS = {
    "dependence on a few customers": r"(?:depend|deriv|concentrat|significant (?:portion|part)|top (?:\w+ )?(?:customers|clients)).{0,200}(?:customers?|clients?)|(?:customers?|clients?).{0,200}(?:depend|concentrat|significant (?:portion|part)|majority)",
    "dependence on suppliers": r"(?:depend|rely|reliance|top (?:\w+ )?suppliers).{0,200}(?:suppliers?|vendors?|raw materials?)|suppliers?.{0,120}(?:significant (?:portion|part)|depend)",
    "legal cases": r"outstanding (?:litigation|legal|criminal|tax|proceedings)|litigations?\b|legal (?:and (?:other )?regulatory )?proceedings",
    "losses or negative cash flows": r"negative (?:net )?cash flows?|net cash outflows?|incurred (?:net )?loss|losses in the (?:past|recent)",
    "debt and default": r"indebtedness|borrowings|financing (?:agreements|arrangements)|default(?:ed|s)? (?:in|on)|repay",
    "working capital": r"working capital",
    "approvals and regulation": r"(?:licen[cs]es?|approvals?|permits?|registrations?).{0,160}(?:obtain|renew|maintain|failure)|(?:obtain|renew|maintain).{0,160}(?:licen[cs]es?|approvals?|permits?)",
    "exports and currency": r"foreign (?:currency|exchange)|exchange rate|exports?\b",
}
_TOPICS = {name: re.compile(shape, re.I) for name, shape in TOPICS.items()}
FIRST_RISKS, MOST_RISKS, MOST_HEADINGS = 3, 8, 6
_ENDS = re.compile(r"[.!?;:][\"”’)*]*$")


@dataclass
class Text:
    kind: str
    page: int
    box: list
    text: str
    number: int | None = None


@dataclass
class _Paragraph:
    page: int
    lines: list
    last: bool = False  # the last one on its page

    @property
    def words(self):
        return [w for line in self.lines for w in line]

    @property
    def text(self):
        return " ".join(w.text for w in self.words)

    @property
    def left(self):
        return self.lines[0][0].x0


def _paragraphs(page, words) -> list[_Paragraph]:
    """Lines closer than one and a half line heights belong together."""
    lines = []
    for w in words:
        if lines and abs(w.mid[1] - lines[-1][-1].mid[1]) < (w.y1 - w.y0) * 0.5:
            lines[-1].append(w)
        else:
            lines.append([w])
    out = []
    for line in lines:
        tall = line[0].y1 - line[0].y0
        if out and 0 < line[0].y0 - out[-1].lines[-1][0].y0 < tall * 1.5 and not (
                _NUMBERED.fullmatch(line[0].text) and _ENDS.search(out[-1].lines[-1][-1].text)):
            out[-1].lines.append(line)
        else:
            out.append(_Paragraph(page, [line]))
    out = [p for p in out if not re.fullmatch(r"[\divxl]{1,5}", p.text)]  # the page number, printed first or last
    if out:
        out[-1].last = True
    return out


def _whole(p: _Paragraph, following) -> str:
    """The paragraph's text, with the rest of it when it runs on to the next page."""
    text = p.text
    if p.last and following and not _ENDS.search(text) and p.lines[-1][-1].x1 > 0.8:
        text += " " + following[0].text
    return text


def _heading(text: str) -> str | None:
    """The whole paragraph, or its first sentence when heading and body are one paragraph. Never part of a sentence."""
    if len(text) <= LONGEST:
        return text
    first = re.match(r".{30,}?\.(?= [A-Z])", text)
    return first[0] if first and len(first[0]) <= LONGEST else None


def _risks(pages_, notes) -> list[Text]:
    start = next((n for n, (_, text, _) in enumerate(pages_) if _RISKS.search(text) and _CONTENTS not in text), None)
    if start is None:
        return []
    found = []  # (number, place in the document, paragraph)
    for n in range(start, len(pages_)):
        if n > start and _SECTION.search(pages_[n][1][:60]):
            break
        for p in pages_[n][2]:
            first = p.words[0].text
            if (m := _NUMBERED.fullmatch(first)) and len(p.words) > 4 and re.match(r"[A-Z\"“‘(]", p.words[1].text):
                found.append((int(m[1]), n, p))
    # A risk's own text can hold a numbered list. The risks are the longest run of rising numbers down one left edge.
    best = []  # for each place: how many are in the run that ends here, and the place before it
    for i, (k, n, p) in enumerate(found):
        # The first "1." is the risk, any later one is in a list. For other numbers the list comes before the risk.
        before = max(((best[j][0], j if best[j][1] is not None else -j, j) for j, (k2, n2, p2) in enumerate(found[:i])
                      if best[j][0] and k2 < k <= k2 + 3 and n - n2 <= 12 and abs(p.left - p2.left) < 0.02), default=(0, 0, None))
        best.append((before[0] + 1, before[2]) if before[0] or k <= 3 else (0, None))
    if not any(b[0] for b in best):
        return []
    at, run = max(range(len(best)), key=lambda i: (best[i][0], i)), []
    while at is not None:
        run.append(found[at])
        at = best[at][1]
    out, expected = [], 1
    for k, n, p in reversed(run):
        notes += [f"Risk {i} was not found before page {p.page}, where risk {k} starts. Add it from its page" for i in range(expected, k)]
        expected = k + 1
        text = _heading(_whole(p, pages_[n + 1][2] if n + 1 < len(pages_) else []).split(" ", 1)[1])
        if text:
            out.append(Text("RISK", p.page, pages.bounds(p.words), text, k))
        else:
            notes.append(f"Risk {k} on page {p.page} is too long to copy. Add the part you need from its page")
    return out


def _prose(p: _Paragraph, longer_than: int) -> bool:
    """Running text across the page, as under a heading. The words in a table or a map label are not."""
    return len(p.text) > longer_than and len(p.words) > 7 and sum(w.text[:1].islower() for w in p.words) > len(p.words) / 2


def _headings(pages_, kind) -> list[Text]:
    """The short headings between 'Our strengths' or 'Our strategies' and the next main heading."""
    squeezed = lambda p: re.sub(r"[^a-z]", "", p.text.lower())
    best = []
    for n, (_, text, paragraphs) in enumerate(pages_):
        for i, p in enumerate(paragraphs):
            if _CONTENTS in text or not _LISTS[kind].fullmatch(squeezed(p)):
                continue
            capitals, found = p.text.isupper(), []
            after = [(m, q) for m in range(n, min(n + 8, len(pages_))) for q in pages_[m][2][i + 1 if m == n else 0:]]
            for here, (m, q) in enumerate(after):
                body = " ".join(q.text.split())
                if any(shape.fullmatch(squeezed(q)) for name, shape in _LISTS.items() if name != kind):
                    break
                if capitals and body.isupper() or squeezed(q).startswith(("ourproduct", "ourbusinessoperation", "ourservice", "descriptionofour")) and len(body) < 60:
                    break
                cut = q.last and q.lines[-1][-1].x1 > 0.8  # may go on overleaf, so it is not surely a heading
                if (len(q.lines) <= 3 and len(body) <= 250 and len(q.words) > 2 and re.match(r"[A-Z]", body) and not _ENDS.search(body) and not body.endswith("*")
                        and not cut and abs(q.left - p.left) < 0.05 and here + 1 < len(after) and _prose(after[here + 1][1], len(body))):
                    found.append(Text(kind, q.page, pages.bounds(q.words), body))
            best = max(best, found, key=len)
    return best


def _business(pages_, words_of) -> list[Text]:
    for page, text, _ in pages_:
        if _CONTENTS not in text and (m := _OVERVIEW.search(text)):
            first = text[:m.start(1)].count(" ")
            words = words_of[page][first:first + m[1].count(" ") + 1]
            return [Text("BUSINESS", page, pages.bounds(words), m[1])]
    return []


def read(kind: str, page_words) -> tuple[list[Text], list[str]]:
    """`page_words` is [(page number, words)]. Returns the texts found and what to look up by hand."""
    if kind not in KINDS:
        return [], []
    page_words, notes = [(n, w) for n, w in page_words if w], []
    pages_ = [(n, " ".join(w.text for w in words), _paragraphs(n, words)) for n, words in page_words]
    return _business(pages_, dict(page_words)) + _headings(pages_, "STRENGTH") + _headings(pages_, "STRATEGY") + _risks(pages_, notes), notes


def choose(kind: str, texts: list[str]) -> list[tuple[int, str]]:
    """Which texts go to the note when nobody has chosen, and why. The same rules for every company."""
    if kind == "BUSINESS":
        return [(0, "the company's own overview")] if texts else []
    if kind in _LISTS:
        return [(i, "one of the headings the company lists") for i in range(min(len(texts), MOST_HEADINGS))]
    chosen = {i: "one of the first risks in the document" for i in range(min(len(texts), FIRST_RISKS))}
    for name, shape in _TOPICS.items():
        at = next((i for i, text in enumerate(texts) if shape.search(text)), None)
        if at is not None and len(chosen) < MOST_RISKS:
            chosen.setdefault(at, f"the first risk about {name}")
    return sorted(chosen.items())
