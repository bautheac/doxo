"""`doxo import`: bring a search run by hand in a subscription database into a **Search**.

`doxo import <search> <source-name> <file> --query "<the query as typed>"` reads one **Export file** from
Scopus, Web of Science or any database that exports RIS, and writes its entries as **Records** of the
**Source** `<source-name>`: `<search>/records_<source-name>.jsonl`, plus one row in `<search>/hits.tsv`.
`doxo dedupe` merges those **Records** with the others, as it reads every `records*.jsonl`.

Three formats are read, each by a parser of its own below: RIS (Scopus and Web of Science both export it),
Scopus's CSV, and Web of Science's plain-text tagged format. The format is read from the file's content,
the extension only breaks a tie, and a file of none of them stops the run.

A Source's **Export files** add up: Scopus caps an export and Web of Science gives 1,000 entries a file, so
a query is imported file by file. An entry is the one already held when it has the same native ID (Scopus
EID, Web of Science UT), else the same DOI, else the same title and year; it is kept as it is and the new
one dropped, so the file keeps its order and a rerun changes nothing. A file whose SHA-256 `hits.tsv`
already holds for this Source is skipped outright.

The whole file is read before anything is written. An entry with no title stops the run, naming its line,
and leaves the Search as it was.
"""
import argparse
import csv
import datetime
import hashlib
import io
import json
import re
import sys
from pathlib import Path

from doxo import safe_write, search_name
from doxo.review import find
from doxo.work_identity import norm_doi, title_key

# The Sources doxo asks itself: an import under one of their names would mix two kinds of Record.
OWN_SOURCES = ("openalex", "semanticscholar", "core", "arxiv", "scholar")  # each owns its records file
HITS_HEADER = ["source", "query", "http", "hits_reported", "records_kept", "date", "sha256"]
SOURCE_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


class Unreadable(Exception):
    """A file or an entry doxo cannot take, with the line to name."""


def fields(**given):
    """One **Record**'s fields, in the order every Source writes them."""
    return {"title": given["title"], "year": given.get("year"), "doi": norm_doi(given.get("doi")),
            "arxiv": None, "venue": given.get("venue") or "", "type": given.get("type") or "",
            "authors": given.get("authors") or [], "abstract": given.get("abstract") or "",
            "cited_by": given.get("cited_by"), "retracted": None,
            **{k: v for k, v in (("eid", given.get("eid")), ("ut", given.get("ut"))) if v}}


def year_of(text):
    found = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", text or "")
    return int(found.group(1)) if found else None


def need_title(title, line):
    if not (title or "").strip():
        raise Unreadable(f"line {line}: an entry has no title")
    return " ".join(title.split())


# --- RIS ------------------------------------------------------------------------------------------------

RIS_LINE = re.compile(r"^([A-Z][A-Z0-9])  - ?(.*)$")
RIS_TYPES = {"JOUR": "article", "CONF": "proceedings-article", "CPAPER": "proceedings-article",
             "BOOK": "book", "CHAP": "book-chapter", "RPRT": "report", "UNPB": "preprint", "THES": "dissertation"}


def ris_entries(text):
    """(first line, {tag: [values]}) for each entry of a RIS file. A line with no tag continues the last one."""
    entry, last = None, None
    for number, line in enumerate(text.splitlines(), 1):
        line = line.rstrip()
        tagged = RIS_LINE.match(line)
        if tagged and tagged[1] == "TY":
            if entry:
                raise Unreadable(f"line {entry[0]}: the entry has no ER line before the next one starts")
            entry, last = (number, {}), None
            entry[1]["TY"] = [tagged[2].strip()]
        elif tagged and tagged[1] == "ER":
            if entry:
                yield entry
            entry, last = None, None
        elif entry is None:
            continue
        elif tagged:
            last = entry[1].setdefault(tagged[1], [])
            last.append(tagged[2].strip())
        elif line.strip() and last:
            last[-1] = f"{last[-1]} {line.strip()}"
    if entry:
        raise Unreadable(f"line {entry[0]}: the entry has no ER line to end it")


def ris_record(line, tags):
    first = lambda *names: next((v for n in names for v in tags.get(n, []) if v), "")
    eid = re.search(r"[?&]eid=([^&\s]+)", first("UR"))
    ut = first("UT", "AN")
    return fields(
        title=need_title(first("TI", "T1"), line), year=year_of(first("PY", "Y1", "DA")),
        doi=first("DO"), venue=first("JO", "JF", "T2"), type=RIS_TYPES.get(first("TY"), first("TY").lower()),
        authors=[a for n in ("AU", "A1") for a in tags.get(n, []) if a],
        abstract=first("AB", "N2"), eid=eid[1] if eid else None,
        ut=ut if ut.upper().startswith("WOS:") else None)


def read_ris(text):
    return [ris_record(*e) for e in ris_entries(text)]


# --- Scopus CSV -----------------------------------------------------------------------------------------

def read_scopus_csv(text):
    """Rows of a Scopus CSV. A row that does not hold the header's fields, or a quote left open, is refused,
    since the rest of the file would be read as part of that field."""
    reader = csv.DictReader(io.StringIO(text), strict=True)
    out, before = [], 1
    try:
        for row in reader:
            line, before = before + 1, reader.line_num
            if None in row or None in row.values():
                raise Unreadable(f"line {line}: the row has {'more' if None in row else 'fewer'} fields than the header")
            out.append(scopus_record(row, line))
    except csv.Error as e:
        raise Unreadable(f"line {reader.line_num}: not a readable CSV ({e})") from e
    return out


def scopus_record(row, line):
    names = re.sub(r"\s*\(\d+\)", "", row.get("Author full names") or "")
    authors = [a.strip() for a in (names or row.get("Authors") or "").split(";") if a.strip()
               and a.strip().lower() != "[no author name available]"]
    abstract = (row.get("Abstract") or "").strip()
    cited = (row.get("Cited by") or "").strip()
    return fields(
        title=need_title(row.get("Title"), line), year=year_of(row.get("Year")), doi=row.get("DOI"),
        venue=row.get("Source title"), type=(row.get("Document Type") or "").lower(), authors=authors,
        abstract="" if abstract.startswith("[No abstract") else abstract,
        cited_by=int(cited) if cited.isdigit() else None, eid=(row.get("EID") or "").strip())


# --- Web of Science plain text --------------------------------------------------------------------------

WOS_LINE = re.compile(r"^([A-Z][A-Z0-9]) (.*)$")
WOS_TYPES = {"J": "article", "B": "book", "S": "book", "C": "proceedings-article"}


def read_wos(text):
    """Entries run from a `PT` line to its `ER`; a line indented three spaces continues the tag above it,
    and the author tags keep one author to a continuation line."""
    out, entry, last = [], None, None

    def close():
        tags = entry[1]
        join = lambda tag: " ".join(tags.get(tag, []))
        out.append(fields(
            title=need_title(join("TI"), entry[0]), year=year_of(join("PY")), doi=join("DI"),
            venue=join("SO"), type=WOS_TYPES.get(join("PT"), join("PT").lower()),
            authors=tags.get("AF") or tags.get("AU") or [], abstract=join("AB"),
            cited_by=int(join("TC")) if join("TC").isdigit() else None, ut=join("UT")))

    for number, line in enumerate(text.splitlines(), 1):
        line = line.rstrip()
        if line.startswith("   ") and entry and last:
            last.append(line.strip())
            continue
        tagged = WOS_LINE.match(line)
        if tagged and tagged[1] == "PT":
            if entry:
                raise Unreadable(f"line {entry[0]}: the entry has no ER line before the next one starts")
            entry, last = (number, {}), None
        if not entry:
            continue
        if line == "ER":
            close()
            entry, last = None, None
        elif tagged:
            last = entry[1].setdefault(tagged[1], [])
            last.append(tagged[2].strip())
    if entry:
        raise Unreadable(f"line {entry[0]}: the entry has no ER line to end it")
    return out


# --- format ---------------------------------------------------------------------------------------------

FORMATS = {"ris": read_ris, "scopus-csv": read_scopus_csv, "wos": read_wos}


def format_of(path, text):
    head = text.lstrip()[:2000]
    if re.match(r"TY  - ", head):
        return "ris"
    if re.match(r"(FN |VR |PT )", head):
        return "wos"
    first = head.split("\n", 1)[0]
    if "Title" in first and ("EID" in first or "Authors" in first) and "," in first:
        return "scopus-csv"
    raise Unreadable(f"{path} is no export doxo reads (suffix {Path(path).suffix or 'none'}): expected RIS "
                     "(starts with `TY  - `), a Scopus CSV (a header row with Authors, Title and EID) or "
                     "Web of Science plain text (starts with `FN ` or `PT `)")


# --- the Search's files ---------------------------------------------------------------------------------

IDS = ("eid", "ut", "doi")


def identities(record):
    """The keys that say two entries are one: the native IDs and the DOI."""
    return [(k, record[k]) for k in IDS if record.get(k)]


def same_work(a, b):
    """Whether two entries of one title and year can be one work: no kind of ID is held by both with two values."""
    return not any(a.get(k) and b.get(k) and a[k] != b[k] for k in IDS)


def merged(held, new, source, query):
    """`held` then the entries of `new` it does not hold, ranked within their file; (rows, added).

    An entry is held when a row shares its EID, UT or DOI, or shares its title and year without any ID of the
    two differing. A held row gains the IDs the entry supplies and it lacked, so the order of two files does
    not change what is kept.
    """
    rows, by_id, by_title, added = list(held), {}, {}, 0
    for row in rows:
        for key in identities(row):
            by_id.setdefault(key, row)
        by_title.setdefault((title_key(row["title"]), row["year"]), []).append(row)
    for rank, record in enumerate(new, 1):
        title = (title_key(record["title"]), record["year"])
        twin = next((by_id[k] for k in identities(record) if k in by_id), None) \
            or next((r for r in by_title.get(title, []) if same_work(r, record)), None)
        if twin:
            for k in IDS:
                if record.get(k) and not twin.get(k):
                    twin[k] = record[k]
                    by_id.setdefault((k, record[k]), twin)
            continue
        row = {"source": source, "query": query, "rank": rank, **record}
        rows.append(row)
        by_title.setdefault(title, []).append(row)
        for key in identities(row):
            by_id.setdefault(key, row)
        added += 1
    return rows, added


def hits_rows(path):
    if not path.exists():
        return [HITS_HEADER]
    rows = [line.split("\t") for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if rows and rows[0] == HITS_HEADER[:5]:
        rows[0] = HITS_HEADER  # a seed search's file, which has no place for the file's date and hash
    return rows


def main(argv):
    """Import the export file, or say why not and write nothing."""
    parser = argparse.ArgumentParser(
        prog="doxo import",
        description="Bring a search you ran by hand in Scopus, Web of Science or any database that exports "
                    "RIS into a Search. Reads one export file (RIS, a Scopus CSV or a Web of Science "
                    "plain-text file, told apart by content) and writes its entries as Records of the "
                    "Source you name: <search>/records_<source-name>.jsonl, plus one row in "
                    "<search>/hits.tsv with the date, the query, the entries the file holds, the ones it "
                    "added and the file's SHA-256. A Source's files add up, and an entry already held "
                    "(same Scopus EID or Web of Science UT, else DOI, else title and year) is kept as it is, "
                    "so a file imported again changes nothing. An entry with no title stops the run, "
                    "naming its line, and nothing is written. It asks no Source and needs no key. "
                    "`doxo dedupe` then merges these Records with the rest.")
    search_name.add_argument(parser)
    parser.add_argument("source_name", metavar="<source-name>",
                        help="the Source these entries are Records of, such as scopus or wos: lower case "
                             "letters, digits, - and _, and not one of the Sources doxo asks itself")
    parser.add_argument("file", metavar="<file>", help="the export file to read")
    parser.add_argument("--query", required=True, metavar="<query>",
                        help="the query as you typed it into the database, kept in hits.tsv and on each Record")
    args = parser.parse_args(argv)
    review = find()
    search = review.search(args.search)
    if not SOURCE_NAME.match(args.source_name) or args.source_name in OWN_SOURCES:
        sys.exit(f"{args.source_name!r} is no name for an imported Source: use lower case letters, digits, - "
                 f"and _, and none of {', '.join(OWN_SOURCES)}, which `doxo search` asks itself. Nothing written.")
    if not args.query.strip():
        sys.exit("--query is empty: record the query as you ran it. Nothing written.")
    path = Path(args.file)
    try:
        blob = path.read_bytes()
        text = blob.decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f"cannot read {path}: {e}. Nothing written.")
    digest = hashlib.sha256(blob).hexdigest()
    hits_path = search / "hits.tsv"
    hits = hits_rows(hits_path)
    if any(row[0] == args.source_name and row[-1] == digest for row in hits[1:]):
        print(f"{path.name} is already imported as {args.source_name} (sha256 {digest[:12]}): nothing changed")
        return
    try:
        kind = format_of(path, text)
        entries = FORMATS[kind](text)
    except Unreadable as e:
        sys.exit(f"{path}: {e}. Nothing written.")
    if not entries:
        sys.exit(f"{path} holds no entries. Nothing written.")
    records = search / f"records_{args.source_name}.jsonl"
    held = [json.loads(line) for line in records.read_text(encoding="utf-8").splitlines()] if records.exists() else []
    rows, added = merged(held, entries, args.source_name, args.query)
    safe_write.write_jsonl(records, rows)
    hits.append([args.source_name, args.query.replace("\t", " ").replace("\n", " "), "imported",
                 str(len(entries)), str(added), datetime.date.today().isoformat(), digest])
    safe_write.write_text(hits_path, "".join("\t".join(r) + "\n" for r in hits))
    print(f"{args.source_name}: read {len(entries)} entries of {path.name} as {kind}, added {added}, "
          f"{len(rows)} held in {records.name}")
