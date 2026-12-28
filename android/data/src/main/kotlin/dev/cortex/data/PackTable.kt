package dev.cortex.data

/** The names are stored in the database, so never change them. */
enum class PackState {
    /** To be downloaded, or already on its way. */
    WANTED,

    /** Complete, and being loaded for the first time. Still here at the next start means that this ended the app. */
    CHECKING,
    ACTIVE,
    FAILED,
}

/**
 * @param manifest what the signed list says about it, as JSON
 * @param anyNetwork may also be downloaded over a network that costs money
 * @param speedMillis how long a question took in the check
 * @param failure a name of `PackFailure` in the pack manager
 */
data class PackRow(
    val id: String,
    val version: Int,
    val manifest: String,
    val state: PackState,
    val anyNetwork: Boolean,
    val speedMillis: Long?,
    val failure: String?,
)

/** Which model packs are wanted and installed. The files are the business of the pack manager. */
class PackTable internal constructor(private val database: CortexDatabase) {
    fun list(): List<PackRow> = database.read { db ->
        db.query("SELECT id, version, manifest, state, any_network, speed_ms, failure FROM pack ORDER BY id, version") {
            PackRow(
                it.getText(0), it.getLong(1).toInt(), it.getText(2), PackState.valueOf(it.getText(3)), it.getLong(4) != 0L,
                if (it.isNull(5)) null else it.getLong(5), if (it.isNull(6)) null else it.getText(6),
            )
        }
    }

    /** Replaces another version that was wanted or has failed, but not the active one. */
    fun want(id: String, version: Int, manifest: String, anyNetwork: Boolean) = database.write { db ->
        db.run("DELETE FROM pack WHERE id = ? AND state <> 'ACTIVE'", id)
        if (db.long("SELECT count(*) FROM pack WHERE id = ? AND version = ?", id, version) > 0) return@write
        db.run(
            "INSERT INTO pack(id, version, manifest, state, any_network) VALUES (?, ?, ?, 'WANTED', ?)",
            id, version, manifest, if (anyNetwork) 1 else 0,
        )
    }

    /** @return false if it was removed in the meantime */
    fun checking(id: String, version: Int): Boolean = database.write { db ->
        db.run("UPDATE pack SET state = 'CHECKING', checks = checks + 1 WHERE id = ? AND version = ? AND state = 'WANTED'", id, version)
        db.long("SELECT count(*) FROM pack WHERE id = ? AND version = ? AND state = 'CHECKING'", id, version) > 0
    }

    /** The new version takes over and the old one goes, in one step. @return false if it was removed in the meantime */
    fun activate(id: String, version: Int, speedMillis: Long): Boolean = database.write { db ->
        if (db.long("SELECT count(*) FROM pack WHERE id = ? AND version = ? AND state = 'CHECKING'", id, version) == 0L) return@write false
        db.run("DELETE FROM pack WHERE id = ? AND version <> ?", id, version)
        db.run("UPDATE pack SET state = 'ACTIVE', speed_ms = ?, failure = NULL WHERE id = ? AND version = ?", speedMillis, id, version)
        true
    }

    /**
     * Call it at the start. A check that never ended gets a second chance, because Android may also end an app for other reasons.
     * After that the models are the likely reason, and [failure] is noted.
     */
    fun checksInterrupted(failure: String) {
        if (list().none { it.state == PackState.CHECKING }) return
        database.write { db ->
            db.run("UPDATE pack SET state = 'FAILED', failure = ? WHERE state = 'CHECKING' AND checks >= 2", failure)
            db.run("UPDATE pack SET state = 'WANTED' WHERE state = 'CHECKING'")
        }
    }

    fun failed(id: String, version: Int, failure: String) = database.write {
        it.run("UPDATE pack SET state = 'FAILED', failure = ? WHERE id = ? AND version = ?", failure, id, version)
    }

    /** Stops an installation. The active version stays. */
    fun cancel(id: String) = database.write { it.run("DELETE FROM pack WHERE id = ? AND state <> 'ACTIVE'", id) }

    fun remove(id: String) = database.write { it.run("DELETE FROM pack WHERE id = ?", id) }

    /** The newest signed list, as it came. */
    fun signedList(): String? = database.read { db ->
        db.query("SELECT content FROM signed_list") { it.getText(0) }.firstOrNull()
    }

    /** @return false if a newer list is known */
    fun saveSignedList(sequence: Long, content: String): Boolean = database.write { db ->
        if (db.long("SELECT coalesce(max(sequence), 0) FROM signed_list") > sequence) return@write false
        db.run("INSERT OR REPLACE INTO signed_list VALUES (1, ?, ?)", sequence, content)
        true
    }
}
