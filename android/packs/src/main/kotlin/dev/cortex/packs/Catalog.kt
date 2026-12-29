package dev.cortex.packs

import org.json.JSONException
import org.json.JSONObject
import java.security.GeneralSecurityException
import java.security.KeyFactory
import java.security.PublicKey
import java.security.Signature
import java.security.spec.X509EncodedKeySpec
import java.util.Base64

/** Why something did not work. The names are stored in the database, so never change them. */
enum class PackFailure {
    /** Not signed with our key, or changed on the way. */
    NOT_SIGNED,

    /** A newer list is known. Somebody could offer an old one to bring back an old mistake. */
    OLD_LIST,

    /** The list or the pack needs a newer version of the app. */
    OLD_APP,
    NO_NETWORK,
    SERVER,

    /** A file is not the one from the list. */
    WRONG_CONTENT,
    NO_SPACE,

    /** The file that was picked is not a pack, or not complete. */
    NOT_A_PACK,

    /** The models do not work on this phone. */
    CHECK_FAILED,

    /** The app ended while it tried the models. */
    CHECK_CRASHED,

    /** An installed file is gone. */
    FILE_LOST,
    UNKNOWN,
}

class PackException(val reason: PackFailure, cause: Throwable? = null) : Exception(reason.name, cause)

/** @param path name on the server, next to the list */
data class PackFile(val role: String, val path: String, val bytes: Long, val sha256: String)

/** @param embeddingSpace empty if the pack does not make vectors, then [dimensions] and [chunkerVersion] are 0 */
data class Pack(
    val id: String,
    val version: Int,
    val license: String,
    val embeddingSpace: String,
    val dimensions: Int,
    val chunkerVersion: Int,
    val minAppVersion: Int,
    val minRamMb: Long,
    val files: List<PackFile>,
    /** The part of the signed list that this comes from. */
    val manifest: String,
) {
    val bytes get() = files.sumOf { it.bytes }

    companion object {
        private val ID = Regex("[a-z0-9-]{1,40}")
        private val PATH = Regex("[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}")
        private val SHA256 = Regex("[0-9a-f]{64}")
        private const val MAX_FILE = 1L shl 30

        /** The list is signed, but a mistake in it must not reach outside of our folder either. */
        internal fun of(json: JSONObject): Pack {
            val array = json.getJSONArray("files")
            val files = (0 until array.length()).map { i ->
                val file = array.getJSONObject(i)
                PackFile(file.getString("role"), file.getString("path"), file.getLong("bytes"), file.getString("sha256")).also {
                    if (!PATH.matches(it.path) || !SHA256.matches(it.sha256) || it.bytes !in 1..MAX_FILE) throw JSONException("Bad file")
                }
            }
            val id = json.getString("id")
            if (!ID.matches(id) || files.isEmpty() || files.distinctBy { it.role }.size != files.size) throw JSONException("Bad pack")
            val vectors = json.has("embeddingSpace")
            return Pack(
                id, json.getInt("version"), json.getString("license"),
                if (vectors) json.getString("embeddingSpace") else "",
                if (vectors) json.getInt("dimensions") else 0,
                if (vectors) json.getInt("chunkerVersion") else 0,
                json.getInt("minAppVersion"), json.getLong("minRamMb"), files, json.toString(),
            )
        }

        fun of(manifest: String): Pack = of(JSONObject(manifest))
    }
}

data class Catalog(val sequence: Long, val packs: List<Pack>)

/** @param publicKey as `cortex_ml.packs.catalog` prints it */
class CatalogReader(publicKey: String) {
    private val key: PublicKey =
        KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(Base64.getDecoder().decode(publicKey)))

    /** @param signed the signature on the first line, and the list after it. Nothing of the list is read before it is checked. */
    fun read(signed: ByteArray): Catalog {
        val end = signed.indexOf('\n'.code.toByte())
        if (end !in 1..MAX_SIGNATURE || signed.size > MAX_BYTES) throw PackException(PackFailure.NOT_SIGNED)
        val right = try {
            Signature.getInstance("SHA256withECDSA").run {
                initVerify(key)
                update(signed, end + 1, signed.size - end - 1)
                val bytes = Base64.getDecoder().decode(signed.copyOf(end))
                // Base64 ignores a few bits at the end. Only the one usual way to write it counts.
                verify(bytes) && Base64.getEncoder().encode(bytes).contentEquals(signed.copyOf(end))
            }
        } catch (e: GeneralSecurityException) {
            false
        } catch (e: IllegalArgumentException) { // Not Base64
            false
        }
        if (!right) throw PackException(PackFailure.NOT_SIGNED)
        try {
            val json = JSONObject(String(signed, end + 1, signed.size - end - 1))
            // Signed, but in a form that only a newer app knows.
            if (json.getInt("format") != FORMAT) throw PackException(PackFailure.OLD_APP)
            val array = json.getJSONArray("packs")
            return Catalog(json.getLong("sequence"), (0 until array.length()).map { Pack.of(array.getJSONObject(it)) })
        } catch (e: JSONException) {
            throw PackException(PackFailure.OLD_APP, e)
        }
    }

    companion object {
        const val MAX_BYTES = 1 shl 20
        private const val MAX_SIGNATURE = 200
        private const val FORMAT = 1
    }
}
