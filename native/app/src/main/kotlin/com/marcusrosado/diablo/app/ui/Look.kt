package com.marcusrosado.diablo.app.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.PlatformTextStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.marcusrosado.diablo.assist.R as Shared

object Tint {
    val bg = Color(0xFF131416)
    val surface = Color(0xFF191A1D)
    val raised = Color(0xFF222327)
    val press = Color(0xFF2C2E33)
    val line = Color(0xFF2A2C30)
    val text = Color(0xFFECECEE)
    val sub = Color(0xFFB4B8BE)
    val dim = Color(0xFF868B92)
    val hisLine = Color(0xFF3A3D42)
    val mine = Color(0xFF2C2E33)
    val scrim = Color(0x8C000000)
    val attention = Color(0xFFE8975F)
    val attentionInk = Color(0xFF22140A)

    val resting = Color(0xFF545D67)
    val listening = Color(0xFF7FB3D4)
    val thinking = Color(0xFFE0915A)
    val speaking = Color(0xFF6FC49A)
    val trouble = Color(0xFFF29BA8)

    val green = speaking
    val yellow = Color(0xFFE6C55C)
    val red = trouble

    val push = Color(0xFF338CED)
    val pull = Color(0xFF00A888)
    val legs = Color(0xFFD28E05)
    val core = Color(0xFF9887EF)

    val deficit = Color(0xFF2FA7B5)
    val surplus = Color(0xFFE0708C)

    val diablo = Color(0xFFA58BF5)
    val milim = Color(0xFFF07FAE)
}

private val display = FontFamily(Font(Shared.font.diablo_bricolage_medium, FontWeight.Medium), Font(Shared.font.diablo_bricolage_extrabold, FontWeight.ExtraBold))

private fun style(size: Double, line: Int, weight: FontWeight = FontWeight.Normal, family: FontFamily = FontFamily.Default) = TextStyle(
    fontFamily = family, fontWeight = weight, fontSize = size.sp, lineHeight = line.sp, color = Tint.text,
    lineHeightStyle = LineHeightStyle(LineHeightStyle.Alignment.Center, LineHeightStyle.Trim.None),
    platformStyle = PlatformTextStyle(includeFontPadding = false),
)

object Type {
    val small = style(12.0, 16)
    val sub = style(13.5, 19)
    val body = style(15.0, 21)
    val chat = style(16.0, 25)
    val row = style(16.0, 22)
    val title = style(20.0, 26, FontWeight.Medium, display)
    val head = style(28.0, 34, FontWeight.Medium, display)
    val big = style(52.0, 56, FontWeight.ExtraBold, display)

    fun number(size: Int, weight: FontWeight = FontWeight.ExtraBold) = style(size.toDouble(), (size * 1.1).toInt(), weight, display).copy(fontFeatureSettings = "tnum")
}

val TextStyle.strong: TextStyle get() = copy(fontWeight = FontWeight.Medium)
val TextStyle.quiet: TextStyle get() = copy(color = Tint.sub)
val TextStyle.dim: TextStyle get() = copy(color = Tint.dim)
val TextStyle.tabular: TextStyle get() = copy(fontFeatureSettings = "tnum")
fun TextStyle.ink(color: Color): TextStyle = copy(color = color)

object Shape {
    val tick = RoundedCornerShape(5.dp)
    val field = RoundedCornerShape(14.dp)
    val control = RoundedCornerShape(18.dp)
    val card = RoundedCornerShape(20.dp)
    val bubble = RoundedCornerShape(22.dp)
    val composer = RoundedCornerShape(26.dp)
    val sheet = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp)
}

@Composable
fun DiabloTheme(content: @Composable () -> Unit) {
    val scheme = darkColorScheme(
        primary = Tint.text, onPrimary = Tint.bg, secondary = Tint.sub, background = Tint.bg, onBackground = Tint.text, surface = Tint.bg, onSurface = Tint.text,
        surfaceContainer = Tint.raised, surfaceContainerLow = Tint.surface, surfaceContainerHigh = Tint.raised, surfaceContainerHighest = Tint.press,
        surfaceVariant = Tint.raised, onSurfaceVariant = Tint.sub, outline = Tint.hisLine, outlineVariant = Tint.line, error = Tint.trouble, scrim = Color.Black,
    )
    MaterialTheme(colorScheme = scheme) {
        CompositionLocalProvider(LocalContentColor provides Tint.text, content = content)
    }
}
