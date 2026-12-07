package com.local.mangareader

import android.content.pm.ProviderInfo
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import androidx.room.Room
import androidx.sqlite.db.SupportSQLiteDatabase
import androidx.sqlite.db.SupportSQLiteOpenHelper
import androidx.sqlite.db.framework.FrameworkSQLiteOpenHelperFactory
import androidx.test.core.app.ApplicationProvider
import com.local.mangareader.data.LibraryDatabase
import com.local.mangareader.data.LibraryRepository
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowContentResolver
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class LibraryRepositoryTest {
    private lateinit var base: File
    private lateinit var database: LibraryDatabase
    private lateinit var repository: LibraryRepository
    @Before fun setup() {
        val context = ApplicationProvider.getApplicationContext<MangaApplication>()
        base = File(context.cacheDir, "test-library").apply { mkdirs() }
        val provider = TestDocuments(base)
        provider.attachInfo(context, ProviderInfo().apply { authority = TestDocuments.AUTHORITY })
        ShadowContentResolver.registerProviderInternal(TestDocuments.AUTHORITY, provider)
        database = Room.inMemoryDatabaseBuilder(context, LibraryDatabase::class.java).allowMainThreadQueries().build()
        repository = LibraryRepository(context, database)
    }
    @After fun close() { database.close(); base.deleteRecursively() }
    private fun picture(color: Int): ByteArray {
        val bitmap = Bitmap.createBitmap(80, 120, Bitmap.Config.ARGB_8888)
        bitmap.eraseColor(color)
        return ByteArrayOutputStream().use { out -> bitmap.compress(Bitmap.CompressFormat.WEBP_LOSSLESS, 100, out); bitmap.recycle(); out.toByteArray() }
    }
    private fun archive(path: File) {
        path.parentFile!!.mkdirs()
        ZipOutputStream(path.outputStream()).use { zip ->
            listOf("10.webp" to Color.BLUE, "2.webp" to Color.GREEN, "1.webp" to Color.RED).forEach { (name, color) ->
                zip.putNextEntry(ZipEntry(name)); zip.write(picture(color)); zip.closeEntry()
            }
        }
    }
    @Test fun recursiveFoldersAndZipHaveCoversAndSameNaturalReadingOrder() = runBlocking {
        archive(File(base, "ZIP book.zip"))
        archive(File(base, "Container/Nested.cbz"))
        val folder = File(base, "Image book").apply { mkdirs() }
        File(folder, "10.webp").writeBytes(picture(Color.BLUE))
        File(folder, "1.webp").writeBytes(picture(Color.RED))
        File(base, "Empty folder").mkdirs()
        repository.scan(TestDocuments.TREE.toString()) {}
        val root = repository.scanner.rootDocument(TestDocuments.TREE.toString())
        val books = repository.dao.inRoot(root)
        assertEquals(5, books.size)
        val zip = books.single { it.title == "ZIP book" }
        repository.session(zip).use { session ->
            assertEquals(listOf("1.webp", "2.webp", "10.webp"), session.names)
            assertEquals(Color.RED, session.open(0).use { BitmapFactory.decodeStream(it)!!.getPixel(0, 0) })
        }
        val images = books.single { it.title == "Image book" }
        assertEquals(2, images.pageCount)
        repository.session(images).use { assertEquals(listOf("1.webp", "10.webp"), it.names) }
        for (book in books.filter { it.title != "Empty folder" }) {
            val cover = repository.cover(book)
            assertNotNull("Cover missing: ${book.title}", cover)
            val color = BitmapFactory.decodeFile(cover).getPixel(0, 0)
            assertTrue(Color.red(color) > 240 && Color.green(color) < 12 && Color.blue(color) < 12)
        }
        assertNull(repository.cover(books.single { it.title == "Empty folder" }))
    }
    @Test fun refreshPreservesProgressAndRemovesDeletedItemsAndInvalidatesChangedFolderCover() = runBlocking {
        val folder = File(base, "Images").apply { mkdirs() }
        File(folder, "1.webp").writeBytes(picture(Color.RED))
        File(folder, "2.webp").writeBytes(picture(Color.BLUE))
        val zip = File(base, "Book.zip"); archive(zip)
        val tree = TestDocuments.TREE.toString()
        repository.scan(tree) {}
        val root = repository.scanner.rootDocument(tree)
        val original = repository.dao.inRoot(root).single { it.isFolder }
        repository.saveProgress(original.uri, 1, 25)
        repository.scan(tree) {}
        assertEquals(1, repository.dao.get(original.uri)!!.lastPage)
        assertEquals(25, repository.dao.get(original.uri)!!.pageOffset)
        assertEquals(original.addedAt, repository.dao.get(original.uri)!!.addedAt)
        File(folder, "0.webp").writeBytes(picture(Color.GREEN))
        zip.delete()
        repository.scan(tree) {}
        val changed = repository.dao.inRoot(root).single()
        assertNotEquals(original.fingerprint, changed.fingerprint)
        assertEquals(3, changed.pageCount)
        assertEquals(original.addedAt, changed.addedAt)
    }
    @Test fun versionOneUpgradePreservesLibraryAndReadingPosition() = runBlocking {
        val context = ApplicationProvider.getApplicationContext<MangaApplication>()
        val name = "migration-test.db"
        val helper = FrameworkSQLiteOpenHelperFactory().create(SupportSQLiteOpenHelper.Configuration.builder(context)
            .name(name).callback(object : SupportSQLiteOpenHelper.Callback(1) {
                override fun onCreate(db: SupportSQLiteDatabase) {
                    db.execSQL("CREATE TABLE comics (uri TEXT NOT NULL PRIMARY KEY, root TEXT NOT NULL, title TEXT NOT NULL, relativePath TEXT NOT NULL, bytes INTEGER NOT NULL, modified INTEGER NOT NULL, parent TEXT NOT NULL, kind TEXT NOT NULL, firstImageUri TEXT, nodeVersion TEXT NOT NULL, pageCount INTEGER NOT NULL, coverPath TEXT, error TEXT, lastPage INTEGER NOT NULL, pageOffset INTEGER NOT NULL, lastRead INTEGER NOT NULL)")
                    db.execSQL("INSERT INTO comics VALUES ('saved-book','','Saved','Saved.zip',123,456,'','zip',NULL,'',12,'/saved-cover.jpg',NULL,4,37,999)")
                }
                override fun onUpgrade(db: SupportSQLiteDatabase, oldVersion: Int, newVersion: Int) = Unit
            }).build())
        helper.writableDatabase
        helper.close()
        val upgraded = Room.databaseBuilder(context, LibraryDatabase::class.java, name)
            .addMigrations(LibraryDatabase.MIGRATION_1_2).allowMainThreadQueries().build()
        try {
            val book = upgraded.comics().get("saved-book")!!
            assertEquals(4, book.lastPage)
            assertEquals(37, book.pageOffset)
            assertEquals("/saved-cover.jpg", book.coverPath)
            assertEquals(12, book.pageCount)
            assertTrue(book.addedAt > 0)
        } finally { upgraded.close(); context.deleteDatabase(name) }
    }
}
