package com.local.mangareader.archive

import android.content.ContentResolver
import android.net.Uri
import android.provider.DocumentsContract
import com.local.mangareader.data.Comic
import com.local.mangareader.data.sha256
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive

data class ImageDocument(val uri: String, val name: String, val bytes: Long, val modified: Long)
private data class Node(val uri: Uri, val name: String, val mime: String, val bytes: Long, val modified: Long)

class DocumentScanner(private val resolver: ContentResolver) {
    private val imageExtensions = setOf("webp", "jpg", "jpeg", "png", "gif", "bmp")
    private val directoryMime = DocumentsContract.Document.MIME_TYPE_DIR
    private fun isImage(name: String) = name.substringAfterLast('.', "").lowercase() in imageExtensions

    private fun children(directory: Uri): List<Node> {
        val id = DocumentsContract.getDocumentId(directory)
        val childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(directory, id)
        val projection = arrayOf(DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME, DocumentsContract.Document.COLUMN_MIME_TYPE,
            DocumentsContract.Document.COLUMN_SIZE, DocumentsContract.Document.COLUMN_LAST_MODIFIED)
        val nodes = mutableListOf<Node>()
        val cursor = resolver.query(childrenUri, projection, null, null, null)
            ?: error("无法读取目录，请重新选择文件夹")
        cursor.use {
            while (it.moveToNext()) {
                val name = it.getString(1) ?: continue
                if (name.startsWith('.') || name == "__MACOSX") continue
                nodes += Node(DocumentsContract.buildDocumentUriUsingTree(directory, it.getString(0)),
                    name, it.getString(2).orEmpty(), it.getLong(3), it.getLong(4))
            }
        }
        return nodes.sortedWith { a, b -> NaturalOrder.compare(a.name, b.name) }
    }

    fun folderImages(uri: String): List<ImageDocument> = children(Uri.parse(uri)).filter { isImage(it.name) }
        .map { ImageDocument(it.uri.toString(), it.name, it.bytes, it.modified) }

    suspend fun scan(tree: Uri, onCount: (Int) -> Unit): List<Comic> {
        val root = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))
        val books = mutableListOf<Comic>()
        val visited = mutableSetOf<String>()
        suspend fun visit(directory: Uri, parent: String, relative: String, isRoot: Boolean): Comic? {
            currentCoroutineContext().ensureActive()
            if (!visited.add(directory.toString())) return null
            val nodes = children(directory)
            val images = nodes.filter { isImage(it.name) }
            val descendants = mutableListOf<Comic>()
            for (node in nodes) {
                currentCoroutineContext().ensureActive()
                val path = if (relative.isEmpty()) node.name else "$relative/${node.name}"
                if (node.mime == directoryMime) {
                    visit(node.uri, directory.toString(), path, false)?.let { descendants += it }
                } else if (node.name.endsWith(".zip", true) || node.name.endsWith(".cbz", true)) {
                    val book = Comic(node.uri.toString(), root.toString(), node.name.substringBeforeLast('.'),
                        path, node.bytes, node.modified, parent = directory.toString())
                    books += book
                    descendants += book
                    onCount(books.size)
                }
            }
            if (isRoot && images.isEmpty()) return null
            val version = sha256(nodes.joinToString { "${it.uri}|${it.bytes}|${it.modified}" } + descendants.joinToString { it.fingerprint })
            val title = relative.substringAfterLast('/').ifEmpty { "此目录的图片" }
            val book = Comic(directory.toString(), root.toString(), title, relative, 0, 0,
                parent = if (isRoot) root.toString() else parent, kind = "folder",
                firstImageUri = images.firstOrNull()?.uri?.toString(), nodeVersion = version, pageCount = images.size)
            books += book
            onCount(books.size)
            return book
        }
        visit(root, root.toString(), "", true)
        return books
    }

    fun rootDocument(tree: String): String = DocumentsContract.buildDocumentUriUsingTree(
        Uri.parse(tree), DocumentsContract.getTreeDocumentId(Uri.parse(tree))).toString()
}
