# The checker reads the bibliography with its own code

`lit_bibtex.py` writes `references.bib` and `lit_check.py` parses it separately, so the marker, key and author rules exist twice. We keep the two apart on purpose: a checker that shares the writer's code accepts whatever the writer gets wrong.
