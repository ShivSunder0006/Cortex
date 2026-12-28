package dev.cortex.data

import androidx.sqlite.SQLiteConnection
import androidx.sqlite.SQLiteStatement
import androidx.sqlite.execSQL

/** Runs a statement with its values and hands over each row. */
internal fun <T> SQLiteConnection.query(sql: String, vararg values: Any, row: (SQLiteStatement) -> T): List<T> =
    prepare(sql).use { statement ->
        values.forEachIndexed { i, value ->
            when (value) {
                is Long -> statement.bindLong(i + 1, value)
                is Int -> statement.bindLong(i + 1, value.toLong())
                is String -> statement.bindText(i + 1, value)
                is ByteArray -> statement.bindBlob(i + 1, value)
                else -> error("Cannot store ${value::class}")
            }
        }
        buildList { while (statement.step()) add(row(statement)) }
    }

internal fun SQLiteConnection.run(sql: String, vararg values: Any) {
    query(sql, *values) {}
}

internal fun SQLiteConnection.long(sql: String, vararg values: Any): Long =
    query(sql, *values) { it.getLong(0) }.single()

internal inline fun <T> SQLiteConnection.transaction(block: () -> T): T {
    execSQL("BEGIN IMMEDIATE")
    val result = try {
        block().also { execSQL("COMMIT") }
    } catch (e: Throwable) {
        // SQLite may have rolled back by itself, for example when the disk is full. Keep the first error.
        runCatching { execSQL("ROLLBACK") }.onFailure(e::addSuppressed)
        throw e
    }
    return result
}
