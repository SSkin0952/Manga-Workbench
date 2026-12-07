package com.local.mangareader.archive

import android.content.Context
import android.net.Uri
import com.local.mangareader.data.Comic
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.File
import java.nio.charset.Charset
import java.util.zip.ZipFile

/** Only compressed archives are copied. Page images are read on demand, never bulk-extracted. */
class ArchiveCache(private val context: Context) {
    private val mutex = Mutex()
    private val directory = File(context.cacheDir, "archives").apply { mkdirs() }
    suspend fun open(comic: Comic): ZipSession = mutex.withLock {
        val file = File(directory, "${comic.fingerprint}.zip")
        if (!file.exists()) {
            require(comic.bytes < directory.usableSpace - 32L * 1024 * 1024) { "手机剩余空间不足以缓存这个 ZIP" }
            val temporary = File.createTempFile("import-", ".part", directory)
            try {
                val input = context.contentResolver.openInputStream(Uri.parse(comic.uri)) ?: error("无法打开 ZIP，请重新授权")
                input.use { source ->
                    temporary.outputStream().use { output ->
                        val buffer = ByteArray(256 * 1024)
                        while (true) {
                            currentCoroutineContext().ensureActive()
                            val count = source.read(buffer)
                            if (count < 0) break
                            output.write(buffer, 0, count)
                        }
                    }
                }
                check(temporary.renameTo(file)) { "无法创建 ZIP 缓存" }
            } finally { temporary.delete() }
        }
        file.setLastModified(System.currentTimeMillis())
        val zip = try { ZipFile(file) } catch (first: IllegalArgumentException) {
            ZipFile(file, Charset.forName("GB18030"))
        }
        val session = try { ZipSession(comic, zip) } catch (error: Exception) { zip.close(); throw error }
        // An open ZipFile keeps its descriptor valid even if an older cache file is removed.
        var total = directory.listFiles()?.sumOf { it.length() } ?: 0
        directory.listFiles()?.filter { it != file && it.extension == "zip" }?.sortedBy { it.lastModified() }?.forEach {
            if (total > 512L * 1024 * 1024) { val bytes = it.length(); if (it.delete()) total -= bytes }
        }
        session
    }
}
