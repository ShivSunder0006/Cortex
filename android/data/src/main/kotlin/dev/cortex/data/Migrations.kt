package dev.cortex.data

import androidx.sqlite.SQLiteConnection
import androidx.sqlite.execSQL

/**
 * The steps that bring a database to the newest version. Step 1 creates it. A released step is never changed, only
 * followed by a new one, and each has a test that starts from the version before.
 */
internal object Migrations {
    val ALL: List<List<String>> = listOf(FIRST_VERSION, IMPORT_QUEUE, MODEL_PACKS, PAGE_TURNS)

    /** Runs the missing steps. Each is one transaction together with its version number, so a kill leaves no half step. */
    fun run(db: SQLiteConnection, steps: List<List<String>> = ALL) {
        val current = db.long("PRAGMA user_version").toInt()
        check(current <= steps.size) { "The database has version $current, but this app only knows ${steps.size}" }
        for (version in current + 1..steps.size) {
            db.transaction {
                steps[version - 1].forEach(db::execSQL)
                db.execSQL("PRAGMA user_version = $version")
            }
        }
    }
}

/**
 * Numbers of documents and chunks are never used twice (AUTOINCREMENT), so an old citation cannot point at a new text.
 *
 * - `page.text`: all pages of a document, joined without anything in between, are the text that chunk positions refer to.
 *   `page.start_at` is where the page begins in it. SQLite counts letters differently, so it cannot work that out itself.
 * - `chunk.search_text`: title, heading and text. The text is always its end, so it is not stored a second time.
 * - `chunk_fts`: keeps vowel signs (Mn, Mc) inside words. Without them, 77% of the hits for single Hindi words did not
 *   contain the word. The two separators are invisible marks after emoji. Same tokenizer as `keyword.py`.
 *   With `secure-delete`, words of deleted texts leave the index at once, not at some later merge.
 * - `vector_space`: one row for each embedding model. Its vectors are in `chunk_vec_<id>`.
 */
private val FIRST_VERSION = listOf(
    """
    CREATE TABLE document(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        kind TEXT NOT NULL,
        captured_at INTEGER NOT NULL,
        content_hash TEXT NOT NULL UNIQUE,
        chunker_version INTEGER NOT NULL
    ) STRICT
    """,
    "CREATE INDEX document_captured_at ON document(captured_at)",
    """
    CREATE TABLE page(
        document_id INTEGER NOT NULL REFERENCES document(id),
        number INTEGER NOT NULL,
        start_at INTEGER NOT NULL,
        text TEXT NOT NULL,
        read_by TEXT NOT NULL,
        PRIMARY KEY(document_id, number)
    ) STRICT
    """,
    """
    CREATE TABLE chunk(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        document_id INTEGER NOT NULL REFERENCES document(id),
        page INTEGER NOT NULL,
        start_at INTEGER NOT NULL,
        end_at INTEGER NOT NULL,
        heading TEXT NOT NULL,
        search_text TEXT NOT NULL
    ) STRICT
    """,
    "CREATE INDEX chunk_document ON chunk(document_id)",
    """
    CREATE VIRTUAL TABLE chunk_fts USING fts5(
        search_text, content='chunk', content_rowid='id',
        tokenize="porter unicode61 categories 'L* N* Co Mn Mc' separators '${"\uFE0E\uFE0F"}'"
    )
    """,
    "INSERT INTO chunk_fts(chunk_fts, rank) VALUES ('secure-delete', 1)",
    """
    CREATE TABLE vector_space(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        dimensions INTEGER NOT NULL
    ) STRICT
    """,
).map(String::trimIndent)

/**
 * - `index_job`: imports that are not finished. `attempts` counts starts without any progress.
 * - `job_page`: pages that were already read, so that a long PDF can go on where it was stopped.
 * - `page.state`: how well the page could be read, a name of `PageState` in the parser.
 * - `page_without_text`: counts such pages for the list of documents, without going through the text of all pages.
 */
private val IMPORT_QUEUE = listOf(
    """
    CREATE TABLE index_job(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        kind TEXT NOT NULL,
        captured_at INTEGER NOT NULL,
        content_hash TEXT NOT NULL UNIQUE,
        attempts INTEGER NOT NULL DEFAULT 0,
        failure TEXT
    ) STRICT
    """,
    """
    CREATE TABLE job_page(
        job_id INTEGER NOT NULL REFERENCES index_job(id),
        number INTEGER NOT NULL,
        text TEXT NOT NULL,
        state TEXT NOT NULL,
        PRIMARY KEY(job_id, number)
    ) STRICT
    """,
    "ALTER TABLE page ADD COLUMN state TEXT NOT NULL DEFAULT 'TEXT'",
    "CREATE INDEX page_without_text ON page(document_id) WHERE state IN ('SCAN', 'UNREADABLE', 'DAMAGED')",
).map(String::trimIndent)

/**
 * - `pack`: model packs that are wanted or installed. `manifest` is their part of the signed list. At most one version of a
 *   pack is active, so there is never a moment without a working one while a new one arrives.
 *   `checks` counts how often its models were loaded for the first time.
 * - `signed_list`: the newest list of packs. Older ones are refused.
 * - `vector_space.done_until`: vectors are made in the order of the chunks, so everything up to this number has been done.
 */
private val MODEL_PACKS = listOf(
    """
    CREATE TABLE pack(
        id TEXT NOT NULL,
        version INTEGER NOT NULL,
        manifest TEXT NOT NULL,
        state TEXT NOT NULL,
        any_network INTEGER NOT NULL DEFAULT 0,
        checks INTEGER NOT NULL DEFAULT 0,
        speed_ms INTEGER,
        failure TEXT,
        PRIMARY KEY(id, version)
    ) STRICT
    """,
    "CREATE UNIQUE INDEX pack_active ON pack(id) WHERE state = 'ACTIVE'",
    """
    CREATE TABLE signed_list(
        only_row INTEGER PRIMARY KEY CHECK(only_row = 1),
        sequence INTEGER NOT NULL,
        content TEXT NOT NULL
    ) STRICT
    """,
    "ALTER TABLE vector_space ADD COLUMN done_until INTEGER NOT NULL DEFAULT 0",
).map(String::trimIndent)

/**
 * - `page_turn`: which way up a person says that a page is, in quarters clockwise, -1 for "find out". It belongs to the file, so
 *   it is still known when the document is read again. `waiting` until the page was read that way.
 * - `index_job.only_turned`: only such pages are read again. The others are already in `job_page`.
 */
private val PAGE_TURNS = listOf(
    """
    CREATE TABLE page_turn(
        content_hash TEXT NOT NULL,
        number INTEGER NOT NULL,
        quarters INTEGER NOT NULL,
        waiting INTEGER NOT NULL,
        PRIMARY KEY(content_hash, number)
    ) STRICT
    """,
    "ALTER TABLE index_job ADD COLUMN only_turned INTEGER NOT NULL DEFAULT 0",
).map(String::trimIndent)
