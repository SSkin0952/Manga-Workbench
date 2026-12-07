package com.local.mangareader

import android.app.Application
import androidx.room.Room
import coil.ImageLoader
import coil.ImageLoaderFactory
import coil.memory.MemoryCache
import com.local.mangareader.archive.ComicPageFetcher
import com.local.mangareader.archive.ComicPageKeyer
import com.local.mangareader.data.*

class MangaApplication : Application(), ImageLoaderFactory {
    val database by lazy { Room.databaseBuilder(this, LibraryDatabase::class.java, "library.db")
        .addMigrations(LibraryDatabase.MIGRATION_1_2).build() }
    val repository by lazy { LibraryRepository(this, database) }
    val preferences by lazy { ReaderPreferences(this) }
    override fun newImageLoader() = ImageLoader.Builder(this)
        .components { add(ComicPageKeyer()); add(ComicPageFetcher.Factory()) }
        .memoryCache { MemoryCache.Builder(this).maxSizePercent(0.20).build() }
        .diskCache(null)
        .crossfade(120)
        .build()
}
