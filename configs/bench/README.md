# CortexBench topics

Each file describes one invented person's library. `cortex_ml/data/bench` turns it into facts, documents and
questions.

- `threads`: seven ongoing things, each with a name and a description that does not repeat the name.
- `fixed`: facts that never change. `changing`: facts that get new values over time.
- `disputed`: two sources give different values. `missing`: plausible questions that no document answers.
- `roles`: a person and a company per thread. Their own details are written in separate documents, so some questions
  need two documents.
- `{t}` is the thread, `{v}` the value, `{e}` the person or company.
- `signals`: word beginnings that must not appear in the thread's documents, or the question might have an answer.

Dev and test share no topic. Topics used for training must not appear here.
