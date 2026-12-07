package com.local.mangareader

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.graphics.Color
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.local.mangareader.ui.LibraryScreen
import com.local.mangareader.ui.ReaderScreen

class MainActivity : ComponentActivity() {
    private val model: LibraryViewModel by viewModels()
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(
                primary = Color(0xFFFFB099), onPrimary = Color(0xFF45251C),
                secondary = Color(0xFFB9C9B2), background = Color(0xFF11131A),
                surface = Color(0xFF191D27), surfaceVariant = Color(0xFF252A36),
                onBackground = Color(0xFFF4F0ED), onSurface = Color(0xFFF4F0ED))) {
                val reader by model.reader.collectAsStateWithLifecycle()
                val message by model.message.collectAsStateWithLifecycle()
                if (reader == null) LibraryScreen(model)
                else ReaderScreen(model, reader!!)
                message?.let {
                    AlertDialog(onDismissRequest = { model.message.value = null },
                        title = { Text("提示") }, text = { Text(it) },
                        confirmButton = { TextButton(onClick = { model.message.value = null }) { Text("知道了") } })
                }
            }
        }
    }
}
