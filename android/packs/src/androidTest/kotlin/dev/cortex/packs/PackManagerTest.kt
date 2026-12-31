package dev.cortex.packs

import android.app.ActivityManager
import android.app.Service
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.database.sqlite.SQLiteDatabase
import android.os.Binder
import android.os.IBinder
import android.os.Process
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dev.cortex.data.CortexDatabase
import dev.cortex.data.PackState
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.io.File
import java.security.KeyPairGenerator
import java.security.MessageDigest
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.util.Base64
import java.util.Random
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.zip.CRC32
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

private const val VICTIM = "victim"

/** Only the installation of what the test asked for before. */
class VictimService : Service() {
    override fun onBind(intent: Intent): IBinder {
        val database = CortexDatabase.open(File(cacheDir, "$VICTIM.db"))
        val manager = PackManager(
            applicationContext, database.packs, CatalogReader(intent.getStringExtra("key")!!), intent.getStringExtra("url"),
            { _, _ -> 1 }, File(cacheDir, "$VICTIM-packs"), { NetworkState.FREE },
        )
        Thread { runBlocking { manager.run() } }.start()
        return Binder()
    }
}

@RunWith(AndroidJUnit4::class)
class PackManagerTest {
    private val context: Context = InstrumentationRegistry.getInstrumentation().targetContext
    private val keys = newKeys()
    private val key = Base64.getEncoder().encodeToString(keys.public.encoded)
    private val server = TestServer()
    private var network = NetworkState.FREE
    private var check = PackCheck { _, _ -> 42 }
    private var reserve = 0L
    private val databases = mutableListOf<CortexDatabase>()

    private fun newKeys() = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

    @After
    fun close() {
        server.close()
        databases.forEach { it.close() }
    }

    private fun folder(name: String) = File(context.cacheDir, "$name-packs")

    private fun manager(name: String = "test", keep: Boolean = false, url: String? = server.url): PackManager {
        val file = File(context.cacheDir, "$name.db")
        if (!keep) {
            SQLiteDatabase.deleteDatabase(file)
            folder(name).deleteRecursively()
        }
        val database = CortexDatabase.open(file).also { databases += it }
        return PackManager(
            context, database.packs, CatalogReader(key), url, { pack, files -> check.run(pack, files) }, folder(name), { network }, appVersion = 5, reserveBytes = reserve,
        )
    }

    private fun random(seed: Int, size: Int) = ByteArray(size).also { Random(seed.toLong()).nextBytes(it) }
    private fun sha256(bytes: ByteArray) = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    /** Version 1 and 2 share their second file, as versions often will. */
    private fun content(version: Int) = listOf("search" to random(version, 2_000_000), "answer" to random(99, 500_000))

    private fun signed(sequence: Long, version: Int, minApp: Int = 1, pair: java.security.KeyPair = keys): ByteArray {
        val files = JSONArray(content(version).map { (role, bytes) ->
            JSONObject().put("role", role).put("path", sha256(bytes)).put("bytes", bytes.size).put("sha256", sha256(bytes))
        })
        val pack = JSONObject().put("id", "core").put("version", version).put("license", "MIT").put("embeddingSpace", "x").put("dimensions", 4)
            .put("chunkerVersion", 1).put("minAppVersion", minApp).put("minRamMb", 100).put("files", files)
        val json = JSONObject().put("format", 1).put("sequence", sequence).put("packs", JSONArray(listOf(pack))).toString().toByteArray()
        val signature = Signature.getInstance("SHA256withECDSA").run { initSign(pair.private); update(json); sign() }
        return Base64.getEncoder().encode(signature) + '\n'.code.toByte() + json
    }

    private fun offer(sequence: Long, version: Int) {
        server.files = content(version).associate { (_, bytes) -> sha256(bytes) to bytes } + ("catalog.txt" to signed(sequence, version))
    }

    private suspend fun PackManager.want(version: Int, anyNetwork: Boolean = false) {
        offer(version.toLong(), version)
        val pack = refresh().packs.single()
        // Without start(), so that a test decides when the work happens.
        databases.last().packs.want(pack.id, pack.version, pack.manifest, anyNetwork)
    }

    private fun assertActive(manager: PackManager, version: Int, name: String = "test") {
        val active = manager.active("core")!!
        assertEquals(version, active.pack.version)
        for ((role, bytes) in content(version)) assertArrayEquals(role, bytes, active.files.getValue(role).readBytes())
        val left = manager.rows().filter { it.state != PackState.FAILED }.size
        if (left == 1) assertEquals("Nothing else is left", 2, folder(name).list()!!.size)
    }

    private suspend fun reason(block: suspend () -> Unit): PackFailure? = try {
        block()
        null
    } catch (e: PackException) {
        e.reason
    }

    @Test
    fun installUpdateRemove() = runBlocking {
        val manager = manager()
        assertNull(manager.catalog())
        manager.want(1)
        assertTrue(manager.run())
        assertActive(manager, 1)
        assertEquals(42L, manager.active("core")!!.speedMillis)
        server.requests.clear()
        manager.want(2)
        assertActive(manager, 1)
        assertTrue(manager.run())
        assertActive(manager, 2)
        assertEquals("The shared file is not loaded again", 2, server.requests.size)
        assertActive(manager(keep = true), 2)
        manager.remove("core")
        assertNull(manager.active("core"))
        assertEquals(0, folder("test").list()!!.size)
    }

    @Test
    fun aBadNetworkOnlyTakesLonger() = runBlocking {
        val manager = manager()
        server.cutAfter = 300_000
        manager.want(1)
        assertTrue(manager.run())
        assertActive(manager, 1)
        val starts = server.requests.map { it.second }
        assertTrue("$starts", starts.count { it > 0 } >= 6)

        // A server that always begins again, and then a whole answer.
        server.canContinue = false
        manager.want(2)
        assertFalse(manager.run())
        assertEquals(PackWork.Waiting("core", WaitReason.NETWORK), manager.work.value)
        assertActive(manager, 1)
        server.cutAfter = Int.MAX_VALUE
        assertTrue(manager.run())
        assertActive(manager, 2)
    }

    @Test
    fun aLostNetwork() = runBlocking {
        val manager = manager()
        manager.want(1)
        assertTrue(manager.run())
        manager.want(2)
        server.status = 503
        assertFalse(manager.run())
        server.status = null
        network = NetworkState.NONE
        assertFalse(manager.run())
        assertEquals(PackWork.Waiting("core", WaitReason.NETWORK), manager.work.value)
        network = NetworkState.COSTS_MONEY
        server.requests.clear()
        assertFalse(manager.run())
        assertEquals(PackWork.Waiting("core", WaitReason.WIFI), manager.work.value)
        assertEquals("Nothing is loaded for money", 0, server.requests.size)
        assertActive(manager, 1)
        manager.want(2, anyNetwork = true)
        assertTrue(manager.run())
        assertActive(manager, 2)
    }

    @Test
    fun damagedFiles() = runBlocking {
        val manager = manager()
        manager.want(1)
        assertTrue(manager.run())
        val (_, right) = content(2).first()
        val name = sha256(right)

        // Damaged for good: one more try, then it stops, and the old one stays.
        manager.want(2)
        server.files += name to right.copyOf().also { it[1_234_567]++ }
        assertTrue(manager.run())
        assertEquals(PackFailure.WRONG_CONTENT.name, manager.rows().last().failure)
        assertEquals(2, server.requests.takeLastWhile { it.first == name }.size)
        assertActive(manager, 1)

        // Longer or shorter than the list says.
        for (wrong in listOf(right + 1, right.copyOf(1_000_000))) {
            manager.want(2)
            server.files += name to wrong
            manager.run()
            assertActive(manager, 1)
            assertNull(manager.active("core")!!.files.values.firstOrNull { it.name == name })
            manager.cancel("core")
        }
        manager.want(2)
        server.files -= name
        assertTrue(manager.run())
        assertEquals(PackFailure.SERVER.name, manager.rows().last().failure)

        // Damaged on the phone while it was half done: the second try is right.
        manager.want(2)
        File(folder("test"), "$name.part").writeBytes(right.copyOf(700_000).also { it[5]++ })
        assertTrue(manager.run())
        assertActive(manager, 2)
    }

    @Test
    fun listsThatAreRefused() = runBlocking {
        val manager = manager()
        offer(7, 1)
        manager.refresh()
        for ((list, expected) in listOf(
            signed(6, 2) to PackFailure.OLD_LIST,
            signed(8, 2, pair = newKeys()) to PackFailure.NOT_SIGNED,
            signed(8, 2).also { it[it.size - 9]++ } to PackFailure.NOT_SIGNED,
            ByteArray(CatalogReader.MAX_BYTES + 1) to PackFailure.SERVER,
        )) {
            server.files = mapOf("catalog.txt" to list)
            assertEquals(expected, reason { manager.refresh() })
            assertEquals(7L, manager.catalog()!!.sequence)
        }
        server.files = mapOf("catalog.txt" to signed(8, 2, minApp = 6))
        val pack = manager.refresh().packs.single()
        assertEquals(PackFailure.OLD_APP, reason { manager.install(pack, false) })
        assertEquals(emptyList<Any>(), manager.rows())
        assertEquals(PackFailure.NO_NETWORK, reason { manager(url = "http://127.0.0.1:9").refresh() })
    }

    @Test
    fun modelsThatDoNotWork() = runBlocking {
        val manager = manager()
        manager.want(1)
        assertTrue(manager.run())
        check = PackCheck { _, _ -> throw IllegalStateException("broken") }
        manager.want(2)
        assertTrue(manager.run())
        assertEquals(PackFailure.CHECK_FAILED.name, manager.rows().last().failure)
        assertActive(manager, 1)
    }

    @Test
    fun fullStorage() = runBlocking {
        reserve = 1L shl 50
        val manager = manager()
        manager.want(1)
        assertTrue(manager.run())
        assertEquals(PackFailure.NO_SPACE.name, manager.rows().single().failure)
        assertEquals(PackFailure.NO_SPACE, reason { manager.importStream(packFile(signed(1, 1), 1).inputStream()) })
        assertEquals(0, folder("test").list()!!.size)
    }

    @Test
    fun aLostFileIsNoticedAtTheStart() = runBlocking {
        val manager = manager()
        manager.want(1)
        assertTrue(manager.run())
        manager.active("core")!!.files.getValue("search").delete()
        val next = manager(keep = true)
        assertNull(next.active("core"))
        assertEquals(PackFailure.FILE_LOST.name, next.rows().single().failure)
    }

    @Test
    fun itRunsByItselfAndCanBeCancelled() = runBlocking {
        val manager = manager()
        server.bytesPerSecond = 1_000_000
        offer(1, 1)
        val pack = manager.refresh().packs.single()
        manager.install(pack, anyNetwork = false)
        withTimeout(10_000) { manager.work.first { it is PackWork.Downloading && it.done > 200_000 } }
        val start = System.nanoTime()
        manager.cancel("core")
        assertTrue("Cancelling takes effect at once", System.nanoTime() - start < 2_000_000_000)
        assertEquals(emptyList<Any>(), manager.rows())
        assertEquals(0, folder("test").list()!!.size)
        assertEquals(PackWork.Idle, manager.work.value)

        server.bytesPerSecond = Int.MAX_VALUE
        manager.install(pack, anyNetwork = false)
        withTimeout(10_000) { while (manager.active("core") == null) delay(50) }
        assertActive(manager, 1)
    }

    /** As `cortex_ml.packs.catalog` writes it: not compressed, the list first. */
    private fun packFile(list: ByteArray, version: Int, change: (ByteArray) -> ByteArray = { it }): ByteArray {
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { zip ->
            for ((name, bytes) in listOf("catalog.txt" to list) + content(version).map { sha256(it.second) to change(it.second) }) {
                zip.putNextEntry(ZipEntry(name).apply {
                    method = ZipEntry.STORED
                    size = bytes.size.toLong()
                    crc = CRC32().apply { update(bytes) }.value
                })
                zip.write(bytes)
            }
        }
        return out.toByteArray()
    }

    @Test
    fun fromAFileWithoutANetwork() = runBlocking {
        network = NetworkState.NONE
        val manager = manager(url = null)
        manager.importStream(packFile(signed(1, 1), 1).inputStream())
        assertActive(manager, 1)

        val good = packFile(signed(2, 2), 2)
        for ((file, expected) in listOf(
            "no pack".toByteArray() to PackFailure.NOT_A_PACK,
            ByteArray(0) to PackFailure.NOT_A_PACK,
            good.copyOf(1_500_000) to PackFailure.NOT_A_PACK,
            good.copyOf().also { it[1_500_000]++ } to PackFailure.NOT_A_PACK, // The zip itself has a checksum too.
            packFile(signed(2, 2), 2) { bytes -> bytes.copyOf().also { it[7]++ } } to PackFailure.WRONG_CONTENT,
            packFile(signed(2, 2, pair = newKeys()), 2) to PackFailure.NOT_SIGNED,
            packFile(signed(2, 2, minApp = 6), 2) to PackFailure.OLD_APP,
        )) {
            assertEquals(expected, reason { manager.importStream(file.inputStream()) })
            assertActive(manager, 1)
        }
        manager.importStream(good.inputStream())
        assertActive(manager, 2)
        assertEquals(PackFailure.OLD_LIST, reason { manager.importStream(packFile(signed(1, 1), 1).inputStream()) })
        assertActive(manager, 2)
    }

    private fun victimPid() = context.getSystemService(ActivityManager::class.java).runningAppProcesses
        .firstOrNull { it.processName.endsWith(":victim") }?.pid

    @Test
    fun twentyKillsDuringADownload() = runBlocking {
        val manager = manager(VICTIM)
        manager.want(1)
        assertTrue(manager.run())
        manager.want(2)
        databases.removeAt(databases.lastIndex).close()
        server.requests.clear()
        val (_, bytes) = content(2).first()
        val part = File(folder(VICTIM), "${sha256(bytes)}.part")
        val intent = Intent(context, VictimService::class.java).putExtra("key", key).putExtra("url", server.url)
        val random = Random(7)
        // Slow enough that twenty stops fit into one download, also on a fast phone, and stops late enough for a phone that needs half a second
        // for a new process.
        server.bytesPerSecond = 100_000
        val sizes = mutableListOf<Long>()
        repeat(20) {
            val connected = CountDownLatch(1)
            val connection = object : ServiceConnection {
                override fun onServiceConnected(name: ComponentName, service: IBinder) = connected.countDown()
                override fun onServiceDisconnected(name: ComponentName) = Unit
            }
            context.bindService(intent, connection, Context.BIND_AUTO_CREATE)
            assertTrue("The process starts", connected.await(20, TimeUnit.SECONDS))
            val pid = victimPid()!!
            delay(random.nextInt(1_200).toLong())
            Process.killProcess(pid)
            context.unbindService(connection)
            while (victimPid() == pid) delay(20)
            sizes += part.length()
        }
        Log.i("CortexPacksTest", "Sizes after each kill: $sizes")
        assertTrue("The download was over before the last kill", !File(folder(VICTIM), sha256(bytes)).exists())
        assertEquals("No kill loses what was loaded", sizes.sorted(), sizes)
        assertTrue("$sizes", sizes.toSet().size >= 8 && sizes.last() < bytes.size)
        assertTrue(server.requests.count { it.second > 0 } >= 8)

        server.bytesPerSecond = Int.MAX_VALUE
        val last = manager(VICTIM, keep = true)
        assertActive(last, 1, VICTIM)
        assertTrue(last.run())
        assertActive(last, 2, VICTIM)
    }
}
