# The checker reads the bibliography with its own code

`doxo bibliography` writes the Review's bibliography and `doxo check` parses it separately, so the marker, key and author rules exist twice. We keep the two apart on purpose: a checker that shares the writer's code accepts whatever the writer gets wrong.
