package com.local.mangareader

import com.local.mangareader.archive.ArchiveIndex
import com.local.mangareader.archive.NaturalOrder
import org.junit.Assert.*
import org.junit.Test
import java.nio.file.Files
import java.util.zip.ZipEntry
import java.util.zip.ZipFile
import java.util.zip.ZipOutputStream

class ArchiveIndexTest {
    @Test fun numericOrderingSupportsLongNumbersAndDeterministicTies() {
        val names = listOf("10.webp", "2.webp", "1.webp", "999999999999999999999.webp", "02.webp")
        assertEquals(listOf("1.webp", "02.webp", "2.webp", "10.webp", "999999999999999999999.webp"), names.sortedWith(NaturalOrder))
    }
    @Test fun coverUsesSameFirstEntryAsReaderAndIgnoresMetadata() {
        val file = Files.createTempFile("comic", ".zip").toFile()
        try {
            ZipOutputStream(file.outputStream()).use { out ->
                listOf("10.webp", "__MACOSX/0.webp", ".hidden/0.jpg", "2.WEBP", "1.png", "notes.txt").forEach {
                    out.putNextEntry(ZipEntry(it)); out.write(byteArrayOf(1)); out.closeEntry()
                }
            }
            ZipFile(file).use { assertEquals(listOf("1.png", "2.WEBP", "10.webp"), ArchiveIndex.entries(it)) }
        } finally { file.delete() }
    }
}
