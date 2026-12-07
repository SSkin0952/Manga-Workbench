package com.local.mangareader.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.provider.OpenableColumns
import androidx.room.withTransaction
import com.local.mangareader.archive.*
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.sync.withPermit
import java.io.File
import java.util.concurrent.ConcurrentHashMap

class LibraryRepository(private val context: Context, private val database: LibraryDatabase) {
    val dao = database.comics()
    val books = dao.observe()
    val scanner = DocumentScanner(context.contentResolver)
    private val archiveCache = ArchiveCache(context)
    private val covers = File(context.filesDir, "covers").apply { mkdirs() }
    private val coverSlots = Semaphore(2)
    private val locks = ConcurrentHashMap<String, Mutex>()

    suspend fun scan(tree: String, count: (Int) -> Unit) = withContext(Dispatchers.IO) {
        val discovered = scanner.scan(Uri.parse(tree), count)
        val root = scanner.rootDocument(tree)
        database.withTransaction {
            val old = dao.inRoot(root).associateBy { it.uri }
            dao.upsert(discovered.map { fresh ->
                val existing = old[fresh.uri]
                existing?.takeIf { it.fingerprint == fresh.fingerprint }?.let {
                    fresh.copy(pageCount = if (fresh.isFolder) fresh.pageCount else it.pageCount,
                        coverPath = it.coverPath, error = it.error, lastPage = it.lastPage,
                        pageOffset = it.pageOffset, lastRead = it.lastRead, addedAt = it.addedAt)
                } ?: fresh.copy(addedAt = existing?.addedAt ?: fresh.addedAt)
            })
            val existing = discovered.map { it.uri }.toSet()
            old.keys.filter { it !in existing }.forEach { dao.delete(it) }
        }
    }

    suspend fun importZip(uri: Uri): Comic = withContext(Dispatchers.IO) {
        var title = "漫画.zip"; var bytes = 0L
        context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use {
            if (it.moveToFirst()) { title = it.getString(0) ?: title; bytes = it.getLong(1) }
        }
        require(title.endsWith(".zip", true) || title.endsWith(".cbz", true)) { "请选择 ZIP 或 CBZ 文件" }
        dao.get(uri.toString()) ?: Comic(uri.toString(), "", title.substringBeforeLast('.'), title, bytes, 0).also { dao.upsert(listOf(it)) }
    }

    suspend fun session(comic: Comic): PageSession {
        var opened: PageSession? = null
        try {
            return withContext(Dispatchers.IO) {
                val session = if (comic.isFolder) FolderSession(comic, scanner.folderImages(comic.uri), context.contentResolver)
                    else archiveCache.open(comic)
                opened = session
                check(session.names.isNotEmpty()) { "没有可以阅读的图片" }
                session
            }
        } catch (error: Throwable) { opened?.close(); throw error }
    }

    private suspend fun coverSource(comic: Comic, visited: MutableSet<String>): Comic? {
        if (!visited.add(comic.uri)) return null
        if (!comic.isFolder || comic.firstImageUri != null) return comic
        val children = dao.children(comic.uri).sortedWith { a, b -> NaturalOrder.compare(a.title, b.title) }
        for (child in children) { coverSource(child, visited)?.let { return it } }
        return null
    }

    suspend fun cover(comic: Comic, retry: Boolean = false): String? = withContext(Dispatchers.IO) {
        val file = File(covers, "${comic.fingerprint}.jpg")
        if (file.exists()) return@withContext file.absolutePath
        if (comic.error != null && !retry) return@withContext null
        locks.getOrPut(comic.fingerprint) { Mutex() }.withLock {
            if (file.exists()) return@withLock file.absolutePath
            coverSlots.withPermit {
                try {
                    val source = coverSource(comic, mutableSetOf()) ?: return@withPermit null
                    var pages = comic.pageCount
                    val bitmap = session(source).use { opened ->
                        if (source.uri == comic.uri) pages = opened.names.size
                        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                        opened.open(0).use { BitmapFactory.decodeStream(it, null, bounds) }
                        require(bounds.outWidth > 0 && bounds.outHeight > 0) { "无法识别封面图片" }
                        var sample = 1
                        while (bounds.outWidth / sample > 960 || bounds.outHeight / sample > 1440) sample *= 2
                        val options = BitmapFactory.Options().apply { inSampleSize = sample }
                        opened.open(0).use { BitmapFactory.decodeStream(it, null, options) } ?: error("封面读取失败")
                    }
                    try {
                        val factor = minOf(480f / bitmap.width, 720f / bitmap.height, 1f)
                        val thumbnail = Bitmap.createScaledBitmap(bitmap, maxOf(1, (bitmap.width * factor).toInt()), maxOf(1, (bitmap.height * factor).toInt()), true)
                        val temp = File.createTempFile("cover-", ".part", covers)
                        try {
                            temp.outputStream().use { thumbnail.compress(Bitmap.CompressFormat.JPEG, 85, it) }
                            check(temp.renameTo(file)) { "封面保存失败" }
                        } finally { temp.delete(); if (thumbnail !== bitmap) thumbnail.recycle() }
                    } finally { bitmap.recycle() }
                    dao.info(comic.uri, comic.bytes, comic.modified, comic.nodeVersion, pages, file.absolutePath, null)
                    file.absolutePath
                } catch (cancelled: CancellationException) { throw cancelled }
                catch (error: Exception) {
                    dao.info(comic.uri, comic.bytes, comic.modified, comic.nodeVersion, comic.pageCount, null, error.message ?: "无法读取")
                    null
                }
            }
        }
    }

    suspend fun saveProgress(uri: String, page: Int, offset: Int) = dao.progress(uri, page, offset, System.currentTimeMillis())
}
