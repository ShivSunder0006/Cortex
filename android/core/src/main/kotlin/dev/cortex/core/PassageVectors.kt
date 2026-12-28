package dev.cortex.core

import android.util.Log
import dev.cortex.data.CortexDatabase
import dev.cortex.data.VectorSpace

/** Makes the vectors that search by meaning needs, passage after passage. It can stop and go on at any time. */
class PassageVectors(private val database: CortexDatabase, private val models: CoreModels) {
    private var prepared: VectorSpace? = null

    /** Passages that still have no vector. 0 without a working Core pack. */
    fun left(): Int = models.active()?.let { database.library.waitingForVectors(database.library.findVectorSpace(it.pack.embeddingSpace)) } ?: 0

    /** Works for about [millis]. Does nothing without a working Core pack. */
    suspend fun work(millis: Long = 1_000) {
        val pack = models.active()?.pack ?: return
        val space = prepared?.takeIf { it.name == pack.embeddingSpace } ?: database.library.vectorSpace(pack.embeddingSpace, pack.dimensions).also {
            // Vectors of another model cannot be compared with these, and nothing would use them anymore.
            database.library.removeOtherSpaces(it)
            prepared = it
        }
        val end = System.nanoTime() + millis * 1_000_000
        val done = linkedMapOf<Long, FloatArray?>()
        for ((id, text) in database.library.withoutVectors(space, BATCH)) {
            done[id] = models.use { core ->
                try {
                    core.vector(text)
                } catch (e: IllegalStateException) {
                    // One passage must not stop the others. Keywords still find it.
                    Log.w("CortexCore", "No vector for passage $id: ${e.javaClass.name}")
                    null
                }
            } ?: if (models.active()?.pack == pack) null else break
            if (System.nanoTime() > end) break
        }
        if (done.isNotEmpty()) database.library.saveVectors(space, done)
    }

    private companion object {
        const val BATCH = 64
    }
}
