package com.local.mangareader.data

import android.content.Context
import androidx.datastore.preferences.core.*
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.map

private val Context.readerData by preferencesDataStore("reader")

enum class ReadingMode(val label: String) { HORIZONTAL("左右翻页"), VERTICAL("上下逐页"), CONTINUOUS("连续滚动") }
data class ReaderSettings(
    val directory: String = "",
    val mode: ReadingMode = ReadingMode.HORIZONTAL,
    val seconds: Float = 5f,
    val scrollSpeed: Float = 40f,
    val sort: LibrarySort = LibrarySort.NAME,
    val descending: Boolean = false,
)

class ReaderPreferences(private val context: Context) {
    private val directory = stringPreferencesKey("directory")
    private val mode = stringPreferencesKey("mode")
    private val seconds = floatPreferencesKey("seconds")
    private val speed = floatPreferencesKey("scroll_speed")
    private val sort = stringPreferencesKey("library_sort")
    private val descending = booleanPreferencesKey("library_descending")
    val settings = context.readerData.data.map { prefs ->
        ReaderSettings(prefs[directory].orEmpty(),
            runCatching { ReadingMode.valueOf(prefs[mode].orEmpty()) }.getOrDefault(ReadingMode.HORIZONTAL),
            (prefs[seconds] ?: 5f).coerceIn(0.5f, 120f),
            (prefs[speed] ?: 40f).coerceIn(10f, 180f),
            runCatching { LibrarySort.valueOf(prefs[sort].orEmpty()) }.getOrDefault(LibrarySort.NAME),
            prefs[descending] ?: false)
    }
    suspend fun directory(uri: String) { context.readerData.edit { it[directory] = uri } }
    suspend fun readingMode(value: ReadingMode) { context.readerData.edit { it[mode] = value.name } }
    suspend fun seconds(value: Float) { context.readerData.edit { it[seconds] = value.coerceIn(0.5f, 120f) } }
    suspend fun speed(value: Float) { context.readerData.edit { it[speed] = value.coerceIn(10f, 180f) } }
    suspend fun sorting(value: LibrarySort, reverse: Boolean) {
        context.readerData.edit { it[sort] = value.name; it[descending] = reverse }
    }
}
