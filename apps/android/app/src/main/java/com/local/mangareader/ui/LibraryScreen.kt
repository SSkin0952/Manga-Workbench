@file:OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
package com.local.mangareader.ui

import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import coil.compose.SubcomposeAsyncImage
import com.local.mangareader.LibraryViewModel
import com.local.mangareader.data.*
import kotlinx.coroutines.launch
import java.io.File

@Composable
fun LibraryScreen(model: LibraryViewModel) {
    val all by model.books.collectAsStateWithLifecycle()
    val settings by model.settings.collectAsStateWithLifecycle()
    val trail by model.trail.collectAsStateWithLifecycle()
    val scanning by model.scanning.collectAsStateWithLifecycle()
    val scanned by model.scannedCount.collectAsStateWithLifecycle()
    val opening by model.opening.collectAsStateWithLifecycle()
    var query by rememberSaveable { mutableStateOf("") }
    var menu by remember { mutableStateOf<Comic?>(null) }
    var sortMenu by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val selectDirectory = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { it?.let(model::selectDirectory) }
    val openZip = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { it?.let(model::importZip) }
    val activeRoot = settings.directory.takeIf { it.isNotEmpty() }?.let { model.repository.scanner.rootDocument(it) }.orEmpty()
    val currentParent = trail.lastOrNull()?.uri ?: activeRoot
    val visible = remember(all, activeRoot, currentParent, query, trail, settings.sort, settings.descending) {
        sortComics(filterLibrary(all, activeRoot, trail.lastOrNull(), query), settings.sort, settings.descending)
    }
    BackHandler(trail.isNotEmpty()) { model.backDirectory(); query = "" }
    Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Box(Modifier.fillMaxSize().safeDrawingPadding()) {
            Column(Modifier.fillMaxSize()) {
                Column(Modifier.padding(horizontal = 18.dp).padding(top = 14.dp, bottom = 10.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("MANGA READER", fontSize = 11.sp, letterSpacing = 2.sp, color = MaterialTheme.colorScheme.primary)
                            Text(trail.lastOrNull()?.title ?: "我的书架", fontSize = 27.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                        TextButton(onClick = { selectDirectory.launch(null) }) { Text(if (settings.directory.isEmpty()) "选择目录" else "换目录") }
                        TextButton(onClick = model::refresh, enabled = !scanning && settings.directory.isNotEmpty()) { Text("刷新") }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        if (trail.isNotEmpty()) TextButton(onClick = { model.backDirectory(); query = "" }, contentPadding = PaddingValues(end = 12.dp)) { Text("‹ 返回") }
                        Text(if (scanning) "正在扫描 · 已找到 $scanned 项" else "${visible.size} 项 · ZIP / 图片文件夹", fontSize = 12.sp,
                            modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Box {
                            TextButton(onClick = { sortMenu = true }, contentPadding = PaddingValues(horizontal = 7.dp)) {
                                Text(settings.sort.label + if (settings.descending) " ↓" else " ↑", fontSize = 12.sp)
                            }
                            DropdownMenu(expanded = sortMenu, onDismissRequest = { sortMenu = false }) {
                                LibrarySort.entries.forEach { field ->
                                    DropdownMenuItem(text = { Text((if (field == settings.sort) "● " else "○ ") + field.label) },
                                        onClick = { model.sorting(field, settings.descending); sortMenu = false })
                                }
                                HorizontalDivider()
                                listOf(false to "升序 ↑", true to "降序 ↓").forEach { (reverse, label) ->
                                    DropdownMenuItem(text = { Text((if (reverse == settings.descending) "● " else "○ ") + label) },
                                        onClick = { model.sorting(settings.sort, reverse); sortMenu = false })
                                }
                            }
                        }
                        TextButton(onClick = { openZip.launch(arrayOf("*/*")) }, contentPadding = PaddingValues(0.dp)) { Text("打开 ZIP", fontSize = 12.sp) }
                    }
                    OutlinedTextField(query, { query = it }, modifier = Modifier.fillMaxWidth(), singleLine = true,
                        placeholder = { Text("搜索 ZIP / CBZ 文件名或文件夹", fontSize = 14.sp) }, shape = RoundedCornerShape(16.dp))
                }
                if (scanning) LinearProgressIndicator(Modifier.fillMaxWidth())
                if (visible.isEmpty()) {
                    Column(Modifier.fillMaxSize().padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
                        Text(if (query.isNotEmpty()) "没有匹配的漫画" else "把喜欢的故事，放进书架", fontSize = 20.sp, fontWeight = FontWeight.Medium)
                        Spacer(Modifier.height(12.dp))
                        Text(if (settings.directory.isEmpty()) "选择手机中的漫画目录\nZIP 和图片文件夹都会显示封面" else "此处还没有项目，可返回上一级或刷新目录", color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Spacer(Modifier.height(24.dp))
                        Button(onClick = { selectDirectory.launch(null) }) { Text("选择漫画目录") }
                    }
                } else {
                    key(currentParent, query) {
                        LazyVerticalGrid(columns = GridCells.Fixed(3), modifier = Modifier.fillMaxSize(),
                            contentPadding = PaddingValues(start = 12.dp, end = 12.dp, bottom = 20.dp),
                            horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                            items(visible, key = { it.uri }) { comic ->
                                ComicCard(comic, model, onClick = { model.open(comic) }, onLongClick = { menu = comic }, showLocation = query.isNotBlank())
                            }
                        }
                    }
                }
            }
            if (opening) {
                Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.75f))
                    .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) {}, contentAlignment = Alignment.Center) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        CircularProgressIndicator(); Spacer(Modifier.height(18.dp)); Text("正在打开漫画…")
                    }
                }
            }
        }
    }
    menu?.let { comic ->
        AlertDialog(onDismissRequest = { menu = null }, title = { Text(comic.title) },
            text = { Column {
                Text(comic.relativePath.ifEmpty { "当前目录" }, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                comic.error?.let { Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(top = 10.dp)) }
                if (!comic.isFolder || comic.pageCount > 0) TextButton(onClick = { menu = null; model.open(comic, true) }) { Text("从第一页阅读") }
                if (comic.isFolder) TextButton(onClick = { menu = null; model.enter(comic); query = "" }) { Text("浏览文件夹内的项目") }
                TextButton(onClick = { menu = null; scope.launch { model.repository.cover(comic, true) } }) { Text("重试生成封面") }
            } }, confirmButton = { TextButton(onClick = { menu = null }) { Text("关闭") } })
    }
}

@Composable
private fun ComicCard(comic: Comic, model: LibraryViewModel, onClick: () -> Unit, onLongClick: () -> Unit, showLocation: Boolean = false) {
    var cover by remember(comic.fingerprint) { mutableStateOf(comic.coverPath?.takeIf { File(it).exists() }) }
    LaunchedEffect(comic.fingerprint, comic.error, comic.coverPath) {
        cover = model.repository.cover(comic)
    }
    Column(Modifier.combinedClickable(onClick = onClick, onLongClick = onLongClick)) {
        Box(Modifier.fillMaxWidth().aspectRatio(0.78f).clip(RoundedCornerShape(10.dp)).background(MaterialTheme.colorScheme.surfaceVariant)) {
            if (cover != null) SubcomposeAsyncImage(model = File(cover!!), contentDescription = comic.title,
                modifier = Modifier.fillMaxSize(), contentScale = ContentScale.Crop,
                loading = { Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp) } },
                error = { CoverPlaceholder(comic) })
            else CoverPlaceholder(comic)
            Box(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color.Transparent, Color.Black.copy(alpha = 0.65f)), startY = 180f)))
            Text(if (comic.isFolder) "文件夹" else "ZIP", modifier = Modifier.align(Alignment.TopStart).padding(6.dp).background(Color.Black.copy(alpha = 0.65f), RoundedCornerShape(5.dp)).padding(horizontal = 5.dp, vertical = 3.dp), fontSize = 9.sp, color = Color.White)
            val progress = when {
                comic.error != null -> "读取失败"
                comic.isFolder && comic.pageCount == 0 -> "打开目录 ›"
                comic.lastRead > 0 && comic.pageCount > 0 -> "${comic.lastPage + 1} / ${comic.pageCount}"
                comic.pageCount > 0 -> "${comic.pageCount} 页"
                else -> "未读"
            }
            Text(progress, modifier = Modifier.align(Alignment.BottomStart).padding(7.dp), color = Color.White, fontSize = 10.sp)
        }
        Text(comic.title, modifier = Modifier.padding(top = 6.dp), maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 12.sp, lineHeight = 16.sp)
        if (showLocation && '/' in comic.relativePath) {
            Text(comic.relativePath.substringBeforeLast('/'), maxLines = 1, overflow = TextOverflow.Ellipsis,
                fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun CoverPlaceholder(comic: Comic) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Text(if (comic.error != null) "!" else if (comic.isFolder) "▱" else "▤", fontSize = 42.sp, color = MaterialTheme.colorScheme.primary.copy(alpha = 0.55f))
    }
}
