package com.local.mangareader

import android.app.Application
import android.content.Intent
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.local.mangareader.archive.PageSession
import com.local.mangareader.data.*
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.*

data class ReadingPosition(val page: Int = 0, val offset: Int = 0)

class LibraryViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as MangaApplication
    val repository = app.repository
    val books = repository.books.stateIn(viewModelScope, SharingStarted.Eagerly, emptyList())
    val settings = app.preferences.settings.stateIn(viewModelScope, SharingStarted.Eagerly, ReaderSettings())
    val trail = MutableStateFlow<List<Comic>>(emptyList())
    val scanning = MutableStateFlow(false)
    val scannedCount = MutableStateFlow(0)
    val opening = MutableStateFlow(false)
    val message = MutableStateFlow<String?>(null)
    val reader = MutableStateFlow<PageSession?>(null)
    val position = MutableStateFlow(ReadingPosition())
    private var scanJob: Job? = null
    private var openJob: Job? = null
    private var saveJob: Job? = null
    private val recentPositions = mutableMapOf<String, ReadingPosition>()

    init {
        viewModelScope.launch {
            settings.map { it.directory }.distinctUntilChanged().filter { it.isNotEmpty() }.collect {
                trail.value = emptyList()
                refresh()
            }
        }
    }

    fun selectDirectory(uri: Uri) {
        try {
            app.contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            viewModelScope.launch { app.preferences.directory(uri.toString()) }
        } catch (error: Exception) { message.value = "目录授权失败：${error.message}" }
    }

    fun refresh() {
        val tree = settings.value.directory
        if (tree.isEmpty()) return
        scanJob?.cancel()
        scanJob = viewModelScope.launch {
            scanning.value = true
            scannedCount.value = 0
            try { repository.scan(tree) { scannedCount.value = it } }
            catch (cancelled: CancellationException) { throw cancelled }
            catch (error: Exception) { message.value = "扫描失败，请重新选择目录：${error.message}" }
            finally { scanning.value = false }
        }
    }

    fun importZip(uri: Uri) {
        viewModelScope.launch {
            try {
                runCatching { app.contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) }
                open(repository.importZip(uri))
            } catch (error: Exception) { message.value = error.message }
        }
    }

    fun open(comic: Comic, fromStart: Boolean = false) {
        if (comic.isFolder && comic.pageCount == 0) { enter(comic); return }
        openJob?.cancel()
        openJob = viewModelScope.launch {
            opening.value = true
            try {
                val latest = repository.dao.get(comic.uri) ?: comic
                val session = repository.session(latest)
                val remembered = recentPositions[latest.uri] ?: ReadingPosition(latest.lastPage, latest.pageOffset)
                val page = if (fromStart) 0 else remembered.page.coerceIn(0, session.names.lastIndex)
                position.value = ReadingPosition(page, if (fromStart) 0 else remembered.offset)
                reader.value = session
                repository.dao.info(latest.uri, latest.bytes, latest.modified, latest.nodeVersion,
                    session.names.size, latest.coverPath, null)
                capture(page, position.value.offset)
            } catch (cancelled: CancellationException) { throw cancelled }
            catch (error: Exception) { message.value = "打开失败：${error.message}" }
            finally { opening.value = false }
        }
    }

    fun enter(comic: Comic) { trail.value = trail.value + comic }
    fun backDirectory() { trail.value = trail.value.dropLast(1) }
    fun capture(page: Int, offset: Int) {
        position.value = ReadingPosition(page, offset)
        val session = reader.value ?: return
        recentPositions[session.comic.uri] = position.value
        saveJob?.cancel()
        saveJob = viewModelScope.launch {
            delay(220)
            repository.saveProgress(session.comic.uri, page, offset)
        }
    }
    fun saveNow() {
        val session = reader.value ?: return
        val current = position.value
        saveJob?.cancel()
        viewModelScope.launch { repository.saveProgress(session.comic.uri, current.page, current.offset) }
    }
    fun closeReader() {
        saveNow()
        val session = reader.value ?: return
        reader.value = null
        viewModelScope.launch(Dispatchers.IO) { delay(300); session.close() }
    }
    fun mode(value: ReadingMode) { viewModelScope.launch { app.preferences.readingMode(value) } }
    fun seconds(value: Float) { viewModelScope.launch { app.preferences.seconds(value) } }
    fun speed(value: Float) { viewModelScope.launch { app.preferences.speed(value) } }
    fun sorting(field: LibrarySort, descending: Boolean) {
        viewModelScope.launch { app.preferences.sorting(field, descending) }
    }
    override fun onCleared() { reader.value?.close(); super.onCleared() }
}
