package dev.cortex.packs

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.util.Base64

class CatalogTest {
    private fun resource(name: String) = javaClass.classLoader!!.getResourceAsStream(name)!!.readBytes()
    private val signed = resource("catalog.txt")
    private val reader = CatalogReader(String(resource("public-key.txt")))
    private val keys = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
    private val own = CatalogReader(Base64.getEncoder().encodeToString(keys.public.encoded))

    private fun sign(content: String): ByteArray {
        val signature = Signature.getInstance("SHA256withECDSA").run { initSign(keys.private); update(content.toByteArray()); sign() }
        return Base64.getEncoder().encode(signature) + "\n$content".toByteArray()
    }

    private fun reason(reader: CatalogReader, content: ByteArray) =
        assertThrows(PackException::class.java) { reader.read(content) }.reason

    @Test
    fun `a list from the Python tool is accepted`() {
        val catalog = reader.read(signed)
        assertEquals(7L, catalog.sequence)
        val core = catalog.packs.single()
        assertEquals(listOf("search", "answer"), core.files.map { it.role })
        assertEquals(12L, core.bytes)
        assertEquals("Prüfung", core.license)
        assertEquals(core, Pack.of(core.manifest))
    }

    @Test
    fun `a pack without vectors needs none of their fields`() {
        val text = String(signed).substringAfter('\n')
        fun without(name: String, from: String) = from.replace(Regex("\"$name\": [^,]+,"), "")
        val none = listOf("embeddingSpace", "dimensions", "chunkerVersion").fold(text) { left, name -> without(name, left) }
        val pack = own.read(sign(none)).packs.single()
        assertEquals(listOf("", 0, 0), listOf(pack.embeddingSpace, pack.dimensions, pack.chunkerVersion))
        assertEquals("Only one is missing", PackFailure.OLD_APP, reason(own, sign(without("dimensions", text))))
    }

    @Test
    fun `any changed byte is noticed`() {
        for (i in signed.indices) {
            val changed = signed.copyOf().also { it[i] = (it[i] + 1).toByte() }
            assertEquals("byte $i", PackFailure.NOT_SIGNED, reason(reader, changed))
        }
        assertEquals(PackFailure.NOT_SIGNED, reason(reader, signed + 10))
        assertEquals(PackFailure.NOT_SIGNED, reason(reader, signed.copyOf(signed.size - 1)))
        assertEquals("Another key", PackFailure.NOT_SIGNED, reason(own, signed))
        for (junk in listOf("", "\n", "\n{}", "AAAA\n{}", "<html>\n</html>")) assertEquals(junk, PackFailure.NOT_SIGNED, reason(reader, junk.toByteArray()))
    }

    @Test
    fun `mistakes in a signed list do no harm`() {
        assertEquals(PackFailure.OLD_APP, reason(own, sign("""{"format": 2}""")))
        assertEquals(PackFailure.OLD_APP, reason(own, sign("no json")))
        val text = String(signed).substringAfter('\n')
        assertEquals(7L, own.read(sign(text)).sequence)
        val path = Regex("\"path\": \"[^\"]+\"")
        for (bad in listOf("../x", "/etc/hosts", "a/b", ".hidden", "")) {
            assertEquals(bad, PackFailure.OLD_APP, reason(own, sign(text.replaceFirst(path, "\"path\": \"$bad\""))))
        }
        assertEquals(PackFailure.OLD_APP, reason(own, sign(text.replaceFirst("\"id\": \"core\"", "\"id\": \"../core\""))))
        assertEquals(PackFailure.OLD_APP, reason(own, sign(text.replaceFirst("\"bytes\": 6", "\"bytes\": -6"))))
        assertEquals(PackFailure.OLD_APP, reason(own, sign(text.replaceFirst(Regex("\"sha256\": \"."), "\"sha256\": \"/"))))
    }
}
