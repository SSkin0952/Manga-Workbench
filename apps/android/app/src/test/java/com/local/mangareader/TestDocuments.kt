package com.local.mangareader

import android.content.ContentProvider
import android.content.ContentValues
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import java.io.File

/** Local provider fixture exercises actual SAF URI handling, without granting phone-wide access. */
class TestDocuments(private val base: File) : ContentProvider() {
    companion object {
        const val AUTHORITY = "com.local.mangareader.fixture"
        val TREE: Uri = DocumentsContract.buildTreeDocumentUri(AUTHORITY, "root")
    }
    private fun file(uri: Uri): File {
        val id = DocumentsContract.getDocumentId(uri)
        val result = if (id == "root") base else File(base, id.removePrefix("root/"))
        check(result.canonicalFile.toPath().startsWith(base.canonicalFile.toPath()))
        return result
    }
    override fun onCreate() = true
    override fun query(uri: Uri, projection: Array<out String>?, selection: String?, selectionArgs: Array<out String>?, sortOrder: String?): Cursor {
        val columns = projection ?: arrayOf("document_id", "_display_name", "mime_type", "_size", "last_modified")
        val result = MatrixCursor(columns)
        val selected = file(uri)
        val files = if (uri.lastPathSegment == "children") selected.listFiles()?.toList().orEmpty() else listOf(selected)
        files.forEach { child ->
            val id = if (child == base) "root" else "root/" + child.relativeTo(base).invariantSeparatorsPath
            result.addRow(columns.map { column -> when (column) {
                "document_id" -> id
                "_display_name" -> child.name
                "mime_type" -> if (child.isDirectory) DocumentsContract.Document.MIME_TYPE_DIR else "application/octet-stream"
                "_size" -> child.length()
                "last_modified" -> child.lastModified()
                else -> null
            } }.toTypedArray())
        }
        return result
    }
    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor = ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.MODE_READ_ONLY)
    override fun getType(uri: Uri) = if (file(uri).isDirectory) DocumentsContract.Document.MIME_TYPE_DIR else "application/octet-stream"
    override fun insert(uri: Uri, values: ContentValues?): Uri? = throw UnsupportedOperationException()
    override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?) = throw UnsupportedOperationException()
    override fun update(uri: Uri, values: ContentValues?, selection: String?, selectionArgs: Array<out String>?) = throw UnsupportedOperationException()
}
