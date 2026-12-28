# 0012: SQLite directly, without Room

**Status:** accepted, 2026-12-27. Replaces "Room 2.8.x" in section 2 of the [roadmap](../plans/roadmap.md#2-architecture).

**Decision.** The app talks to SQLite through `androidx.sqlite` and its bundled driver, as it does since Phase 0. A small
runner in our code applies numbered migrations. Room is not used.

**Why.** The two parts that matter most, the sqlite-vec table and the query that joins keywords and vectors, are written by hand
with or without Room. Room would add a code generator and a second way to do the same thing.

**What it costs**
- Queries are not checked when the app is built. **So every query needs a test that runs it.**
- Room's migration tests are missing. Each migration gets its own test, from a database of the version before.
- Screens do not hear about changes by themselves. The data layer has to announce them.

**Revisit if** the number of simple tables and queries grows so much that writing them by hand causes errors.
