package com.marcusrosado.diablo.watch

import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.wear.compose.material3.ColorScheme
import androidx.wear.compose.material3.MaterialTheme

/** The phone app's colours (app/src/tokens.ts) on a black watch face. */
object Ink {
    val text = Color(0xFFECECEE)
    val sub = Color(0xFFB4B8BE)
    val dim = Color(0xFF868B92)
    val raised = Color(0xFF222327)
    val press = Color(0xFF2C2E33)
    val diablo = Color(0xFFA58BF5)
    val milim = Color(0xFFF07FAE)
    val attention = Color(0xFFE8975F)
    val attentionInk = Color(0xFF22140A)
    val onDiablo = Color(0xFF1B1530)
    val listening = Color(0xFF7FB3D4)
    val speaking = Color(0xFF6FC49A)
    val trouble = Color(0xFFF29BA8)
}

private val scheme = ColorScheme(
    primary = Ink.diablo,
    primaryDim = Color(0xFF8A72D6),
    primaryContainer = Color(0xFF3A2F5E),
    onPrimary = Color(0xFF1B1530),
    onPrimaryContainer = Color(0xFFE6DEFF),
    secondary = Ink.listening,
    onSecondary = Color(0xFF0C1E2A),
    secondaryContainer = Color(0xFF23384A),
    onSecondaryContainer = Color(0xFFD5E8F5),
    tertiary = Ink.attention,
    onTertiary = Ink.attentionInk,
    tertiaryContainer = Color(0xFF4A2E1A),
    onTertiaryContainer = Color(0xFFFFDCC4),
    surfaceContainerLow = Color(0xFF191A1D),
    surfaceContainer = Ink.raised,
    surfaceContainerHigh = Ink.press,
    onSurface = Ink.text,
    onSurfaceVariant = Ink.sub,
    outline = Ink.dim,
    outlineVariant = Color(0xFF2A2C30),
    background = Color.Black,
    onBackground = Ink.text,
    error = Ink.trouble,
    onError = Color(0xFF3A0B14),
)

@Composable
fun DiabloTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = scheme, content = content)
}
