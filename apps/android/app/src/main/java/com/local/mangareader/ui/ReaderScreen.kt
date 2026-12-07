@file:OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
package com.local.mangareader.ui

import android.app.Activity
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.progressSemantics
import androidx.compose.foundation.gestures.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.pager.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.*
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.setProgress
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import coil.compose.SubcomposeAsyncImage
import coil.imageLoader
import coil.request.ImageRequest
import coil.request.SuccessResult
import com.local.mangareader.LibraryViewModel
import com.local.mangareader.ReadingPosition
import com.local.mangareader.archive.ComicPage
import com.local.mangareader.archive.PageSession
import com.local.mangareader.data.ReaderSettings
import com.local.mangareader.data.ReadingMode
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlin.math.roundToInt

@Composable
fun ReaderScreen(model: LibraryViewModel, session: PageSession) {
    val settings by model.settings.collectAsStateWithLifecycle()
    val position by model.position.collectAsStateWithLifecycle()
    val activity = LocalContext.current as Activity
    DisposableEffect(session) {
        val controller = WindowCompat.getInsetsController(activity.window, activity.window.decorView)
        controller.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        controller.hide(WindowInsetsCompat.Type.systemBars())
        activity.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        onDispose {
            controller.show(WindowInsetsCompat.Type.systemBars())
            activity.window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }
    key(session, settings.mode) {
        val initial = remember { position }
        ReaderPane(model, session, settings, initial)
    }
}

@Composable
private fun ReaderPane(model: LibraryViewModel, session: PageSession, settings: ReaderSettings, start: ReadingPosition) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val config = LocalConfiguration.current
    val density = LocalDensity.current.density
    val width = (config.screenWidthDp * density).roundToInt().coerceAtLeast(1)
    val height = (config.screenHeightDp * density).roundToInt().coerceAtLeast(1)
    val scope = rememberCoroutineScope()
    val pager = rememberPagerState(initialPage = start.page.coerceIn(session.names.indices)) { session.names.size }
    val list = rememberLazyListState(initialFirstVisibleItemIndex = start.page.coerceIn(session.names.indices), initialFirstVisibleItemScrollOffset = start.offset)
    var controls by rememberSaveable { mutableStateOf(true) }
    var dialog by rememberSaveable { mutableStateOf(false) }
    var playing by remember { mutableStateOf(false) }
    var resumed by remember { mutableStateOf(lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) }
    var current by remember { mutableIntStateOf(start.page) }
    var jump by remember { mutableStateOf("") }
    var failure by remember { mutableStateOf<String?>(null) }
    var scrub by remember { mutableStateOf<Float?>(null) }
    var seekRequest by remember { mutableStateOf<Pair<Int, Boolean>?>(null) }
    var seekRevision by remember { mutableIntStateOf(0) }
    val loaded = remember { mutableStateMapOf<Int, Boolean>() }
    val continuous = settings.mode == ReadingMode.CONTINUOUS
    fun request(index: Int) = ImageRequest.Builder(context).data(ComicPage(session, index)).size(width, height).build()
    suspend fun go(index: Int) {
        val target = index.coerceIn(session.names.indices)
        playing = false
        if (continuous) list.animateScrollToItem(target) else pager.animateScrollToPage(target, animationSpec = tween(480))
    }
    LaunchedEffect(seekRequest, seekRevision) {
        val request = seekRequest ?: return@LaunchedEffect
        if (!request.second) delay(90)
        go(request.first)
        if (request.second) scrub = null
    }
    DisposableEffect(lifecycle, session) {
        val observer = LifecycleEventObserver { _, event ->
            resumed = event == Lifecycle.Event.ON_RESUME || lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)
            if (event == Lifecycle.Event.ON_PAUSE || event == Lifecycle.Event.ON_STOP) {
                playing = false
                model.saveNow()
            }
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer); model.saveNow() }
    }
    LaunchedEffect(continuous) {
        snapshotFlow { if (continuous) {
                           if (list.layoutInfo.totalItemsCount > 0 && !list.canScrollForward)
                               ReadingPosition(session.names.lastIndex, 0)
                           else ReadingPosition(list.firstVisibleItemIndex, list.firstVisibleItemScrollOffset)
                       }
                       else ReadingPosition(pager.settledPage, 0) }
            .distinctUntilChanged().collect { current = it.page; model.capture(it.page, it.offset) }
    }
    DisposableEffect(current, width, height) {
        val requests = listOf(current - 1, current + 1).filter { it in session.names.indices }
            .map { context.imageLoader.enqueue(request(it)) }
        onDispose { requests.forEach { it.dispose() } }
    }
    LaunchedEffect(controls, dialog) {
        if (controls && !dialog) { delay(3500); controls = false }
    }
    LaunchedEffect(playing, resumed, settings.seconds, settings.scrollSpeed) {
        if (!playing || !resumed) return@LaunchedEffect
        try {
            if (continuous) {
                var previous = withFrameNanos { it }
                while (isActive && playing) {
                    if (loaded[list.firstVisibleItemIndex] != true) {
                        delay(40)
                        previous = withFrameNanos { it }
                        continue
                    }
                    val now = withFrameNanos { it }
                    val elapsed = ((now - previous) / 1_000_000_000f).coerceAtMost(0.05f)
                    previous = now
                    if (!list.canScrollForward) { playing = false; controls = true; break }
                    list.scrollBy(settings.scrollSpeed * density * elapsed)
                }
            } else {
                while (isActive && playing) {
                    delay((settings.seconds * 1000).toLong())
                    val next = pager.settledPage + 1
                    if (next >= session.names.size) { playing = false; controls = true; break }
                    if (context.imageLoader.execute(request(next)) !is SuccessResult) {
                        failure = "下一页加载失败，请暂停后重试"; playing = false; break
                    }
                    pager.animateScrollToPage(next, animationSpec = tween(480))
                }
            }
        } catch (cancelled: CancellationException) { throw cancelled }
        catch (error: Exception) { playing = false; failure = error.message ?: "自动阅读失败" }
    }
    BackHandler {
        when { dialog -> dialog = false; controls -> { controls = false; playing = false }; else -> model.closeReader() }
    }
    Box(Modifier.fillMaxSize().background(Color(0xFF080A0E)).pointerInput(Unit) {
        awaitEachGesture { awaitFirstDown(requireUnconsumed = false); playing = false; waitForUpOrCancellation() }
    }) {
        val toggleControls = { controls = !controls }
        when (settings.mode) {
            ReadingMode.HORIZONTAL -> HorizontalPager(state = pager, modifier = Modifier.fillMaxSize(), beyondViewportPageCount = 1) { index ->
                ReaderImage(session, index, false, width, height, toggleControls,
                    { loaded[index] = true }, { if (index == current) playing = false })
            }
            ReadingMode.VERTICAL -> VerticalPager(state = pager, modifier = Modifier.fillMaxSize(), beyondViewportPageCount = 1) { index ->
                ReaderImage(session, index, false, width, height, toggleControls,
                    { loaded[index] = true }, { if (index == current) playing = false })
            }
            ReadingMode.CONTINUOUS -> LazyColumn(state = list, modifier = Modifier.fillMaxSize()) {
                items(session.names.indices.toList(), key = { it }) { index ->
                    ReaderImage(session, index, true, width, height, toggleControls,
                        { loaded[index] = true }, { if (index == current) playing = false })
                }
            }
        }
        if (controls) {
            Surface(color = Color(0xEE191D27), contentColor = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.align(Alignment.TopCenter).fillMaxWidth()) {
                Row(Modifier.safeDrawingPadding().padding(horizontal = 8.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = model::closeReader) { Text("‹ 书架") }
                    Text(session.comic.title, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 14.sp)
                    TextButton(onClick = { playing = false; dialog = true }) { Text("设置") }
                }
            }
            Surface(color = Color(0xEE191D27), contentColor = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.align(Alignment.BottomCenter).fillMaxWidth()) {
                Column(Modifier.navigationBarsPadding().padding(horizontal = 12.dp, vertical = 8.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("${(scrub?.roundToInt() ?: current) + 1} / ${session.names.size}", fontSize = 12.sp, modifier = Modifier.weight(1f))
                        Text(settings.mode.label, color = MaterialTheme.colorScheme.primary, fontSize = 12.sp)
                    }
                    if (session.names.size > 1) ReaderProgressBar(value = scrub ?: current.toFloat(), count = session.names.size,
                        onValueChange = { playing = false; scrub = it; seekRequest = it.roundToInt() to false },
                        onValueChangeFinished = {
                            val target = scrub?.roundToInt()
                            if (target != null) { seekRequest = target to true; seekRevision++ }
                        })
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        TextButton(onClick = { scope.launch { go(current - 1) } }, enabled = current > 0) { Text("上一页") }
                        FilledTonalButton(onClick = { playing = !playing; if (playing) controls = false }) { Text(if (playing) "暂停" else "自动阅读") }
                        TextButton(onClick = { scope.launch { go(current + 1) } }, enabled = current < session.names.lastIndex) { Text("下一页") }
                    }
                }
            }
        }
    }
    if (dialog) {
        var seconds by remember { mutableFloatStateOf(settings.seconds) }
        var speed by remember { mutableFloatStateOf(settings.scrollSpeed) }
        AlertDialog(onDismissRequest = { dialog = false }, title = { Text("阅读设置") }, text = {
            Column {
                ReadingMode.entries.forEach { mode ->
                    TextButton(onClick = { model.mode(mode); dialog = false }) { Text((if (settings.mode == mode) "● " else "○ ") + mode.label) }
                }
                HorizontalDivider(Modifier.padding(vertical = 10.dp))
                Text(if (continuous) "滚动速度：${speed.roundToInt()}" else "翻页间隔：${"%.1f".format(seconds)} 秒")
                if (continuous) Slider(speed, { speed = it }, valueRange = 10f..180f, onValueChangeFinished = { model.speed(speed) })
                else Slider(seconds, { seconds = it }, valueRange = 0.5f..120f, onValueChangeFinished = { model.seconds(seconds) })
                OutlinedTextField(jump, { jump = it.filter(Char::isDigit) }, label = { Text("跳转页码") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                TextButton(onClick = { jump.toIntOrNull()?.let { scope.launch { go(it - 1) } }; dialog = false }) { Text("跳转") }
                Text("点击图片显示工具栏；双击或双指缩放。手指触碰会暂停自动阅读。", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }, confirmButton = { TextButton(onClick = { model.seconds(seconds); model.speed(speed); dialog = false }) { Text("完成") } })
    }
    failure?.let { error ->
        AlertDialog(onDismissRequest = { failure = null }, title = { Text("阅读提示") }, text = { Text(error) },
            confirmButton = { TextButton(onClick = { failure = null }) { Text("知道了") } })
    }
}

@Composable
private fun ReaderProgressBar(value: Float, count: Int, onValueChange: (Float) -> Unit, onValueChangeFinished: () -> Unit) {
    val changed by rememberUpdatedState(onValueChange)
    val finished by rememberUpdatedState(onValueChangeFinished)
    val last = (count - 1).coerceAtLeast(1).toFloat()
    val active = MaterialTheme.colorScheme.primary
    val track = MaterialTheme.colorScheme.surfaceVariant
    Canvas(Modifier.fillMaxWidth().height(48.dp)
        .progressSemantics(value, 0f..last)
        .semantics {
            contentDescription = "阅读进度"
            setProgress { target -> changed(target.coerceIn(0f, last)); finished(); true }
        }.pointerInput(count) {
            fun page(x: Float): Float {
                val margin = 12.dp.toPx()
                return ((x - margin) / (size.width - margin * 2).coerceAtLeast(1f)).coerceIn(0f, 1f) * last
            }
            awaitEachGesture {
                val down = awaitFirstDown(requireUnconsumed = false)
                changed(page(down.position.x))
                down.consume()
                while (true) {
                    val event = awaitPointerEvent()
                    val pointer = event.changes.firstOrNull { it.id == down.id } ?: break
                    changed(page(pointer.position.x))
                    pointer.consume()
                    if (!pointer.pressed) break
                }
                finished()
            }
        }) {
        val margin = 12.dp.toPx()
        val y = size.height / 2
        val x = margin + (size.width - margin * 2) * (value / last).coerceIn(0f, 1f)
        drawLine(track, Offset(margin, y), Offset(size.width - margin, y), 4.dp.toPx(), StrokeCap.Round)
        drawLine(active, Offset(margin, y), Offset(x, y), 4.dp.toPx(), StrokeCap.Round)
        drawCircle(active, 7.dp.toPx(), Offset(x, y))
    }
}

@Composable
private fun ReaderImage(session: PageSession, index: Int, continuous: Boolean, width: Int, height: Int,
                        onTap: () -> Unit, onLoaded: () -> Unit, onFailure: () -> Unit) {
    val context = LocalContext.current
    var zoom by remember { mutableFloatStateOf(1f) }
    var offset by remember { mutableStateOf(Offset.Zero) }
    var retry by remember { mutableIntStateOf(0) }
    var ratio by remember(session, index) { mutableFloatStateOf(0.7f) }
    LaunchedEffect(session, index) {
        ratio = withContext(Dispatchers.IO) { runCatching { session.ratio(index) }.getOrDefault(0.7f) }
    }
    val transform = rememberTransformableState { scale, pan, _ ->
        zoom = (zoom * scale).coerceIn(1f, 4f)
        offset = if (zoom == 1f) Offset.Zero else Offset((offset.x + pan.x).coerceIn(-width * (zoom - 1), width * (zoom - 1)),
            (offset.y + pan.y).coerceIn(-height * (zoom - 1), height * (zoom - 1)))
    }
    val boxModifier = if (continuous) Modifier.fillMaxWidth().aspectRatio(ratio.coerceIn(0.02f, 20f)) else Modifier.fillMaxSize()
    val request = remember(session, index, width, height, ratio, zoom > 1.5f, retry) {
        val multiplier = if (zoom > 1.5f) 2 else 1
        ImageRequest.Builder(context).data(ComicPage(session, index))
            .size((width * multiplier).coerceAtMost(4096), ((if (continuous) width / ratio else height.toFloat()) * multiplier).roundToInt().coerceIn(1, 8192))
            .crossfade(false).build()
    }
    Box(boxModifier.pointerInput(onTap) {
        detectTapGestures(onTap = { onTap() }, onDoubleTap = { zoom = if (zoom > 1) 1f else 2f; offset = Offset.Zero })
    }.transformable(transform, canPan = { zoom > 1f }), contentAlignment = Alignment.Center) {
        key(retry) {
            SubcomposeAsyncImage(model = request, contentDescription = "第 ${index + 1} 页",
                onSuccess = { onLoaded() }, onError = { onFailure() },
                modifier = Modifier.fillMaxSize().graphicsLayer { scaleX = zoom; scaleY = zoom; translationX = offset.x; translationY = offset.y },
                contentScale = ContentScale.Fit,
                loading = { Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator(Modifier.size(26.dp)) } },
                error = { Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("第 ${index + 1} 页读取失败", color = Color.White)
                    TextButton(onClick = { retry++ }) { Text("重新加载") }
                } })
        }
    }
}
