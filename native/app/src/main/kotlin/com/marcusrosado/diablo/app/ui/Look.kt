package com.marcusrosado.diablo.app.ui

import android.content.Context
import android.os.Build
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialExpressiveTheme
import androidx.compose.material3.MotionScheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

object Tint {
    var scheme by mutableStateOf(darkColorScheme())
        private set

    fun follow(context: Context) {
        scheme = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) dynamicDarkColorScheme(context) else darkColorScheme()
    }

    val bg get() = scheme.surface
    val surface get() = scheme.surfaceContainerLow
    val raised get() = scheme.surfaceContainer
    val press get() = scheme.surfaceContainerHighest
    val line get() = scheme.outlineVariant
    val text get() = scheme.onSurface
    val sub get() = scheme.onSurfaceVariant
    val dim get() = scheme.outline
    val hisLine get() = scheme.outlineVariant
    val mine get() = scheme.secondaryContainer
    val accent get() = scheme.primary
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

private val base = Typography()

object Type {
    val small get() = base.bodySmall.ink(Tint.text)
    val sub get() = base.bodyMedium.ink(Tint.text)
    val body get() = base.bodyLarge.ink(Tint.text)
    val chat get() = base.bodyLarge.ink(Tint.text)
    val row get() = base.bodyLarge.ink(Tint.text)
    val title get() = base.titleLarge.ink(Tint.text)
    val head get() = base.headlineMediumEmphasized.ink(Tint.text)
    val big get() = base.displayLargeEmphasized.ink(Tint.text)

    fun number(size: Int) = base.displaySmallEmphasized.copy(color = Tint.text, fontSize = size.sp, lineHeight = (size * 1.1).sp, fontFeatureSettings = "tnum")
}

val TextStyle.strong: TextStyle get() = copy(fontWeight = FontWeight.Medium)
val TextStyle.quiet: TextStyle get() = copy(color = Tint.sub)
val TextStyle.dim: TextStyle get() = copy(color = Tint.dim)
val TextStyle.tabular: TextStyle get() = copy(fontFeatureSettings = "tnum")
fun TextStyle.ink(color: Color): TextStyle = copy(color = color)
val Color.wash: Color get() = copy(alpha = 0.16f)

object Shape {
    val tick = RoundedCornerShape(4.dp)
    val field = RoundedCornerShape(12.dp)
    val control = RoundedCornerShape(16.dp)
    val card = RoundedCornerShape(20.dp)
    val bubble = RoundedCornerShape(20.dp)
}

@Composable
fun DiabloTheme(content: @Composable () -> Unit) {
    MaterialExpressiveTheme(colorScheme = Tint.scheme, motionScheme = MotionScheme.expressive()) {
        CompositionLocalProvider(LocalContentColor provides Tint.text, content = content)
    }
}
