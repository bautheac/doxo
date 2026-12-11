"""What identifies a work: how its title, DOI and arXiv ID are read, and published or preprint.

The one place for these rules, so that every stage agrees. `doxo check` does not use
them, on purpose (docs/adr/0001).
"""
import re
import unicodedata


# Letters and ligatures that Unicode does not take apart.
WHOLE = str.maketrans({"\u00e6": "ae", "\u0153": "oe", "\u00f8": "o", "\u0142": "l", "\u0111": "d", "\u0131": "i"})


def norm(text):
    """The words of a text, lower case, with accents and ligatures folded."""
    text = unicodedata.normalize("NFKD", text or "").casefold().translate(WHOLE)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", text))


def title_key(title):
    """Two records with the same key have the same title."""
    return norm(title)[:120]


def surnames(authors):
    """The family names among authors, each written "Given Family" or "Family, Given"."""
    return {words[-1] for a in authors or [] if (words := norm(a.split(",")[0]).split())}


def norm_doi(doi):
    """A DOI bare and lower case, or None."""
    doi = (doi or "").strip().lower()
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", doi) or None


def arxiv_in_doi(doi):
    """The arXiv ID that an arXiv DOI repeats, or None for any other DOI."""
    prefix, doi = "10.48550/arxiv.", norm_doi(doi) or ""
    return doi[len(prefix):] if doi.startswith(prefix) else None


def unversioned(arxiv):
    """An arXiv ID without its version: every version is the same work."""
    return re.sub(r"v\d+$", "", arxiv) if arxiv else None


def arxiv_from(*values):
    """The first arXiv ID among values, each a bare ID or an arXiv link, else None."""
    for v in values:
        if v:
            m = re.search(r"(\d{4}\.\d{4,5})", str(v))
            if m and ("arxiv" in str(v).lower() or re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", str(v))):
                return m.group(1)
    return None


# DOI prefixes of preprint servers and data repositories, not published versions.
PREPRINT_DOI = ("10.48550/", "10.2139/ssrn", "10.5281/", "10.17605/", "10.6084/", "10.21203/", "10.31219/", "10.31235/")


def published(w):
    """Whether a record or work has the DOI of a published version."""
    doi = norm_doi(w.get("doi"))
    return bool(doi) and not doi.startswith(PREPRINT_DOI)
