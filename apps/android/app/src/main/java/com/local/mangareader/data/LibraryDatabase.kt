package com.local.mangareader.data

import androidx.room.*
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase
import kotlinx.coroutines.flow.Flow
import java.security.MessageDigest

@Entity(tableName = "comics")
data class Comic(
    @PrimaryKey val uri: String,
    val root: String,
    val title: String,
    val relativePath: String,
    val bytes: Long,
    val modified: Long,
    val parent: String = "",
    val kind: String = "zip",
    val firstImageUri: String? = null,
    val nodeVersion: String = "",
    val pageCount: Int = 0,
    val coverPath: String? = null,
    val error: String? = null,
    val lastPage: Int = 0,
    val pageOffset: Int = 0,
    val lastRead: Long = 0,
    @ColumnInfo(defaultValue = "0") val addedAt: Long = System.currentTimeMillis(),
) {
    val fingerprint: String get() = sha256("$uri|$bytes|$modified|$nodeVersion")
    val isFolder: Boolean get() = kind == "folder"
}

fun sha256(value: String): String = MessageDigest.getInstance("SHA-256")
    .digest(value.toByteArray()).joinToString("") { "%02x".format(it) }

@Dao
interface ComicDao {
    @Query("SELECT * FROM comics ORDER BY title COLLATE NOCASE") fun observe(): Flow<List<Comic>>
    @Query("SELECT * FROM comics WHERE uri = :uri") suspend fun get(uri: String): Comic?
    @Query("SELECT * FROM comics WHERE root = :root") suspend fun inRoot(root: String): List<Comic>
    @Query("SELECT * FROM comics WHERE parent = :parent AND uri != :parent") suspend fun children(parent: String): List<Comic>
    @Upsert suspend fun upsert(comics: List<Comic>)
    @Query("DELETE FROM comics WHERE uri = :uri") suspend fun delete(uri: String)
    @Query("UPDATE comics SET pageCount = :pages, coverPath = :cover, error = :error WHERE uri = :uri AND bytes = :bytes AND modified = :modified AND nodeVersion = :version")
    suspend fun info(uri: String, bytes: Long, modified: Long, version: String, pages: Int, cover: String?, error: String?)
    @Query("UPDATE comics SET lastPage = :page, pageOffset = :offset, lastRead = :time WHERE uri = :uri")
    suspend fun progress(uri: String, page: Int, offset: Int, time: Long)
}

@Database(entities = [Comic::class], version = 2, exportSchema = false)
abstract class LibraryDatabase : RoomDatabase() {
    abstract fun comics(): ComicDao
    companion object {
        val MIGRATION_1_2 = object : Migration(1, 2) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE comics ADD COLUMN addedAt INTEGER NOT NULL DEFAULT 0")
                db.execSQL("UPDATE comics SET addedAt = ${System.currentTimeMillis()}")
            }
        }
    }
}
