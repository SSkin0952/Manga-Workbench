package com.local.mangareader.archive

import android.content.ContentResolver
import android.graphics.BitmapFactory
import android.net.Uri
import com.local.mangareader.data.Comic
import java.io.Closeable
import java.io.InputStream
import java.util.concurrent.ConcurrentHashMap
import java.util.zip.ZipFile

abstract class PageSession(val comic: Comic, val names: List<String>) : Closeable {
    private val ratios = ConcurrentHashMap<Int, Float>()
    abstract fun open(index: Int): InputStream
    fun ratio(index: Int): Float = ratios.getOrPut(index) {
        val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        open(index).use { BitmapFactory.decodeStream(it, null, options) }
        if (options.outWidth > 0 && options.outHeight > 0)
            options.outWidth.toFloat() / options.outHeight else 0.7f
    }
}

class ZipSession(comic: Comic, private val zip: ZipFile) : PageSession(comic, ArchiveIndex.entries(zip)) {
    override fun open(index: Int): InputStream {
        val entry = zip.getEntry(names[index]) ?: error("图片不存在")
        require(entry.size <= 128L * 1024 * 1024) { "单张图片过大，无法读取" }
        return zip.getInputStream(entry)
    }
    override fun close() = zip.close()
}

class FolderSession(comic: Comic, private val images: List<ImageDocument>, private val resolver: ContentResolver) :
    PageSession(comic, images.map { it.name }) {
    override fun open(index: Int): InputStream = resolver.openInputStream(Uri.parse(images[index].uri))
        ?: error("无法读取图片，请刷新目录或重新授权")
    override fun close() = Unit
}
