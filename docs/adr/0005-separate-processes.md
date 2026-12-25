# 0005: Text generation and file parsing run in their own processes

**Status:** accepted, built in Phases 3 and 4

**Decision.** The generator runs in a `:llm` service. Imported files are parsed in an isolated process with
no permissions. The Phase 0 app still runs everything in one process.

**Why**
- Stopping the `:llm` process returns all of its memory immediately. Freeing memory inside a long-lived
  process does not guarantee that.
- When a low-RAM phone runs out of memory, Android can stop the generator without closing the app.
- Imported files are untrusted. A bug in a PDF parser should not reach the user's notes.

**Cost.** Text has to cross a process boundary, and starting the process adds a delay. Experiment F
measures it.
