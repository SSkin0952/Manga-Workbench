package com.local.mangareader

import android.content.pm.ProviderInfo
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Canvas
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.core.app.ApplicationProvider
import coil.Coil
import kotlinx.coroutines.flow.first
import com.local.mangareader.data.LibrarySort
import androidx.compose.ui.geometry.Offset
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Rule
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
@Config(sdk = [35], qualifiers = "w393dp-h873dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ReaderFlowTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    // Robolectric #8460: explicit width qualifiers loop for Dialog + TextField.
    // Keep its default window width for the dialog flow; height/density are safe.
    @Config(qualifiers = "h873dp-xhdpi")
    @Test fun threeColumnShelfOpensBookRestoresProgressAndSearchesFilenames() {
        val app = ApplicationProvider.getApplicationContext<MangaApplication>()
        // Software snapshots start Coil crossfades on their first draw; render final bitmaps directly.
        Coil.setImageLoader(app.newImageLoader().newBuilder().crossfade(false).allowHardware(false).build())
        val base = File(app.cacheDir, "ui-library").apply { mkdirs() }
        val provider = TestDocuments(base)
        provider.attachInfo(app, ProviderInfo().apply { authority = TestDocuments.AUTHORITY })
        ShadowContentResolver.registerProviderInternal(TestDocuments.AUTHORITY, provider)
        val bitmap = Bitmap.createBitmap(240, 340, Bitmap.Config.ARGB_8888)
        bitmap.eraseColor(Color.rgb(82, 118, 132))
        val bytes = ByteArrayOutputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it); it.toByteArray() }
        bitmap.recycle()
        for (index in 1..12) {
            ZipOutputStream(File(base, "Book %02d.zip".format(index)).outputStream()).use { zip ->
                for (page in 1..3) { zip.putNextEntry(ZipEntry("$page.png")); zip.write(bytes); zip.closeEntry() }
            }
        }
        val folder = File(base, "Image folder").apply { mkdirs() }
        File(folder, "1.png").writeBytes(bytes)
        runBlocking { app.preferences.directory(TestDocuments.TREE.toString()) }
        compose.waitUntil(30000) { compose.onAllNodesWithText("Book 01").fetchSemanticsNodes().isNotEmpty() }
        compose.waitUntil(30000) { compose.onAllNodesWithContentDescription("Book 01").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("名称 ↑").performClick()
        compose.onNodeWithText("○ 文件大小").performClick()
        compose.waitUntil(10000) { compose.onAllNodesWithText("文件大小 ↑").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("文件大小 ↑").performClick()
        compose.onNodeWithText("○ 降序 ↓").performClick()
        compose.waitUntil(10000) { compose.onAllNodesWithText("文件大小 ↓").fetchSemanticsNodes().isNotEmpty() }
        val saved = runBlocking { app.preferences.settings.first() }
        assertEquals(LibrarySort.SIZE, saved.sort)
        assertTrue(saved.descending)
        compose.onNodeWithText("文件大小 ↓").performClick()
        compose.onNodeWithText("○ 名称").performClick()
        compose.waitUntil(10000) { compose.onAllNodesWithText("名称 ↓").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("名称 ↓").performClick()
        compose.onNodeWithText("○ 升序 ↑").performClick()
        compose.waitUntil(10000) { compose.onAllNodesWithText("名称 ↑").fetchSemanticsNodes().isNotEmpty() }
        val bounds = listOf("Image folder", "Book 01", "Book 02").map {
            compose.onNodeWithText(it, useUnmergedTree = true).fetchSemanticsNode().boundsInRoot }
        assertTrue(bounds[0].left < bounds[1].left && bounds[1].left < bounds[2].left)
        // Grid column widths round to whole pixels; portrait cover heights may differ by 2 px.
        assertEquals(bounds[0].top, bounds[2].top, 4f)
        screenshot("shelf")
        compose.onNodeWithText("Book 01").performClick()
        compose.waitUntil(30000) { compose.onAllNodesWithText("1 / 3").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithContentDescription("阅读进度").performTouchInput { click(Offset(width * 0.9f, centerY)) }
        compose.mainClock.advanceTimeBy(700)
        screenshot("progress-tap")
        compose.waitUntil(10000) { compose.onAllNodesWithText("3 / 3").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithContentDescription("阅读进度").performTouchInput {
            swipe(Offset(width * 0.9f, centerY), center, durationMillis = 300)
        }
        compose.mainClock.advanceTimeBy(700)
        compose.waitUntil(10000) { compose.onAllNodesWithText("2 / 3").fetchSemanticsNodes().isNotEmpty() &&
            compose.onAllNodesWithText("‹ 书架").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("设置").performClick()
        compose.onNodeWithText("○ 上下逐页").performClick()
        compose.waitUntil(10000) { compose.onAllNodesWithText("上下逐页").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("2 / 3").assertExists()
        screenshot("reader")
        compose.onNodeWithText("‹ 书架").performClick()
        compose.waitUntil(10000) { compose.onAllNodesWithText("我的书架").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("Book 01").performClick()
        compose.waitUntil(10000) { compose.onAllNodesWithText("2 / 3").fetchSemanticsNodes().isNotEmpty() &&
            compose.onAllNodesWithText("‹ 书架").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("设置").performClick()
        compose.onNodeWithText("○ 连续滚动").performClick()
        compose.waitUntil(10000) { compose.onAllNodesWithText("连续滚动").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("2 / 3").assertExists()
        compose.onNodeWithContentDescription("阅读进度").performTouchInput { click(Offset(width * 0.9f, centerY)) }
        compose.mainClock.advanceTimeBy(700)
        compose.waitUntil(10000) { compose.onAllNodesWithText("3 / 3").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("‹ 书架").performClick()
        for (name in listOf("Root Book.ZIP", "分类/Nested Target.cbz")) {
            val file = File(base, name).apply { parentFile!!.mkdirs() }
            ZipOutputStream(file.outputStream()).use { zip ->
                zip.putNextEntry(ZipEntry("1.png")); zip.write(bytes); zip.closeEntry()
            }
        }
        runBlocking { app.repository.scan(TestDocuments.TREE.toString()) {} }
        compose.onNode(hasSetTextAction()).performTextInput("  root book.zip  ")
        compose.waitUntil(30000) { compose.onAllNodesWithText("Root Book").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("分类").assertDoesNotExist()
        compose.onNode(hasSetTextAction()).performTextReplacement("nested target.CBZ")
        compose.onNodeWithText("Nested Target").assertExists()
        compose.onNodeWithText("Root Book").assertDoesNotExist()
        screenshot("filename-search")
        compose.onNodeWithText("Nested Target").performClick()
        compose.waitUntil(30000) { compose.onAllNodesWithText("1 / 1").fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText("‹ 书架").performClick()
        compose.onNode(hasSetTextAction()).performTextClearance()
        compose.onNodeWithText("Image folder").assertExists()
        compose.onNodeWithText("分类").assertExists()
        compose.onNodeWithText("Nested Target").assertDoesNotExist()
        base.deleteRecursively()
    }

    private fun screenshot(name: String) {
        val file = File("build/reports/ui/$name.png")
        file.parentFile!!.mkdirs()
        compose.mainClock.advanceTimeBy(240)
        compose.waitForIdle()
        compose.runOnIdle {
            val view = compose.activity.window.decorView
            val bitmap = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
            view.draw(Canvas(bitmap))
            file.outputStream().buffered().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
            bitmap.recycle()
        }
    }
}
