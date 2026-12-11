# doxo lives in its own repository, apart from the research it serves

The literature search pipeline was built inside one research project. We moved it, with its history, into its own repository so that any research project can use it: each project holds its data and one **Review** config, and pins the doxo version that produced that data. A **Review** states its data format, and doxo refuses a format it does not read, because projects pinned to different versions would otherwise be misread or silently rewritten by a newer doxo.

## Considered Options

- **Stay inside the research project.** Simplest, but a second project would have to copy the scripts, and the two copies would drift.
- **Become part of ragademic.** It serves academics too, but it is a running retrieval service with its own release pace; doxo is a batch pipeline over committed data. Ragademic can read doxo's output instead.
