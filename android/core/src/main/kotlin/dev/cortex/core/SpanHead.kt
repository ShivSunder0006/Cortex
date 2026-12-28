package dev.cortex.core

import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** The last layer of CortexAnswer: turns the vector of a piece into "the answer starts here" and "it ends here". */
internal class SpanHead(private val weights: FloatArray, private val constants: FloatArray) {
    val size = weights.size / 2

    /** @param vectors one after the other. @return two numbers for each */
    fun marks(vectors: FloatArray): FloatArray = FloatArray(vectors.size / size * 2) { i ->
        val row = i % 2 * size
        val start = i / 2 * size
        var sum = constants[i % 2]
        for (k in 0 until size) sum += weights[row + k] * vectors[start + k]
        sum
    }

    companion object {
        /** Reads a `safetensors` file: the length of the description, the description as JSON, and the numbers. */
        fun read(file: File): SpanHead {
            require(file.length() in 8..1_000_000) { "The answer layer has ${file.length()} bytes" }
            val bytes = ByteBuffer.wrap(file.readBytes()).order(ByteOrder.LITTLE_ENDIAN)
            val length = bytes.getLong(0)
            require(length in 2..file.length() - 8) { "The answer layer is damaged" }
            val about = JSONObject(String(bytes.array(), 8, length.toInt()))
            fun numbers(name: String): FloatArray {
                val tensor = about.getJSONObject(name)
                require(tensor.getString("dtype") == "F32") { "$name is not F32" }
                val places = tensor.getJSONArray("data_offsets")
                val start = 8 + length.toInt() + places.getInt(0)
                return FloatArray((places.getInt(1) - places.getInt(0)) / 4) { bytes.getFloat(start + 4 * it) }
            }
            return SpanHead(numbers("weight"), numbers("bias")).also { require(it.constants.size == 2) { "Not an answer layer" } }
        }
    }
}
