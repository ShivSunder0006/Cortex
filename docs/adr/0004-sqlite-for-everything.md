# 0004: One SQLite file for text, keywords, vectors and graph

**Status:** accepted, 2026-12-25

**Decision.** Everything lives in one SQLite database, through `androidx.sqlite:sqlite-bundled`. FTS5 does
keyword search. sqlite-vec v0.1.9, compiled in our own build, does vector search on INT8 vectors.

**Why.** Deleting a document can remove its text, search rows, vectors and graph links in one
transaction. Two separate stores can drift apart, and a privacy app must not leave leftovers.

**Consequences**
- sqlite-vec scans every vector. That is fine for tens of thousands of chunks. The real limit is
  measured in Phase 3.
- The database is not encrypted by us in version 1. It relies on app-private storage and Android's own
  file encryption, and is excluded from cloud backup. SQLCipher would replace the SQLite library and
  complicate sqlite-vec. Phase 7 revisits this, and until then the app must not claim more.

**Revisit if** search takes longer than 100 ms at a realistic library size on the 3-4 GB phone.
