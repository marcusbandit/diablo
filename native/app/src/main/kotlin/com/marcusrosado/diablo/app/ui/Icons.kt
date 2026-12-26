package com.marcusrosado.diablo.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Fill
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

private fun ring(cx: Double, cy: Double, r: Double) = "M${cx - r} ${cy}a$r $r 0 1 0 ${2 * r} 0a$r $r 0 1 0 ${-2 * r} 0Z"

enum class Glyph(val line: String, val solid: String = "") {
    MENU("M4 8h16M4 16h10"),
    BACK("M20 12H4.500M11 5.500 4.500 12l6.500 6.500"),
    CLOSE("M6 6l12 12M18 6 6 18"),
    PLUS("M12 5v14M5 12h14"),
    MINUS("M5 12h14"),
    CHECK("M5 12.500l4.500 4.500L19 7.500"),
    CHEVRON("M9 5.500l6.500 6.500L9 18.500"),
    CHEVRON_LEFT("M15 5.500 8.500 12l6.500 6.500"),
    DOWN("M12 5v14M5.500 12.500 12 19l6.500-6.500"),
    UP("M12 19V5M5.500 11.500 12 5l6.500 6.500"),
    SEND("M12 19.500V4.500M5.500 11 12 4.500 18.500 11"),
    STOP("", "M8 6h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2Z"),
    PLAY("M8 5.500v13l10.500-6.500Z", "M8 5.500v13l10.500-6.500Z"),
    MIC("M12 2.500a3.200 3.200 0 0 1 3.200 3.200v5.600a3.200 3.200 0 0 1-6.400 0V5.700A3.200 3.200 0 0 1 12 2.500ZM5.200 11.200a6.800 6.800 0 0 0 13.600 0M12 18v3.500"),
    SPEAKER("M4 9.500h3.500L12 5.500v13l-4.500-4H4ZM15.500 9a4.200 4.200 0 0 1 0 6M18 6.500a7.800 7.800 0 0 1 0 11"),
    SPEAKER_OFF("M4 9.500h3.500L12 5.500v13l-4.500-4H4ZM16 9.500l5 5M21 9.500l-5 5"),
    CAMERA("M8.500 6 10 3.800h4L15.500 6H19a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2Z" + ring(12.0, 12.8, 3.6)),
    PICTURE("M5 4.500h14a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-11a2 2 0 0 1 2-2ZM3.500 17l5-5 4 4 3-3 5 4.500" + ring(15.8, 8.8, 1.2)),
    FOLDER("M3 18V6a1.500 1.500 0 0 1 1.500-1.500H9l2.500 3h8A1.500 1.500 0 0 1 21 9v9a1.500 1.500 0 0 1-1.500 1.500h-15A1.500 1.500 0 0 1 3 18Z"),
    FILE("M6 3h8l4.500 4.500V19a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM13.500 3.500V8h4.500"),
    ALERT("M12 7.500v5M12 16.400v.1" + ring(12.0, 12.0, 9.0)),
    QUESTION("M9.500 9.500a2.600 2.600 0 1 1 3.600 2.400c-.700.300-1.100.900-1.100 1.600v.500M12 16.900v.1" + ring(12.0, 12.0, 9.0)),
    BELL("M6 10a6 6 0 0 1 12 0c0 4.500 2 5.500 2 7H4c0-1.500 2-2.500 2-7ZM10 20.500a2.300 2.300 0 0 0 4 0"),
    BRIEFCASE("M5 8h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2ZM8.500 8V6a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v2M3 13h18"),
    CUTLERY("M7 3v18M4 3v4.500a3 3 0 0 0 6 0V3M17 21v-7M17 14h-2.500V8c0-3 1-5 2.500-5Z"),
    DUMBBELL("M7 12h10M7 6.500v11M17 6.500v11M3 9.500v5M21 9.500v5"),
    TORII("M3 4.500c6 1.500 12 1.500 18 0M5 10h14M7.500 5.500V20.500M16.500 5.500V20.500"),
    SLIDERS("M4 7.500h8M17 7.500h3M4 16.500h3M12 16.500h8" + ring(14.5, 7.5, 2.5) + ring(9.5, 16.5, 2.5)),
    BARCODE("M3 8V5.500A1.500 1.500 0 0 1 4.500 4H7M17 4h2.500A1.500 1.500 0 0 1 21 5.500V8M21 16v2.500a1.500 1.500 0 0 1-1.500 1.500H17M7 20H4.500A1.500 1.500 0 0 1 3 18.500V16M8 8.500v7M11 8.500v7M13.500 8.500v7M16 8.500v7"),
    REPLY("M10 6 4.500 11.500 10 17M4.500 11.500H14a5.500 5.500 0 0 1 5.500 5.500v1.500"),
    COPY("M9 8.500h9a1.500 1.500 0 0 1 1.500 1.500v9a1.500 1.500 0 0 1-1.500 1.500H9A1.500 1.500 0 0 1 7.500 19v-9A1.500 1.500 0 0 1 9 8.500ZM4.500 15.500V5A1.500 1.500 0 0 1 6 3.500h9.500"),
    AGAIN("M19.500 12a7.500 7.500 0 1 1-2.200-5.300L19.500 9M19.500 4v5h-5"),
    TRASH("M4.500 6.500h15M9.500 6.500V4h5v2.500M6.500 6.500l.8 13h9.400l.8-13M10 10.500v5.500M14 10.500v5.500"),
    EDIT("M4 20l1-4.500L16.500 4l3.500 3.500L8.500 19ZM14 6.500 17.500 10"),
    FLAME("M12 3c.500 3.500 5.500 5.500 5.500 11a5.500 5.500 0 0 1-11 0c0-2 1-3.500 2-4.500.3 1.500 1 2.300 2 2.500-.500-3.500 0-6.500 1.500-9Z"),
    CLOCK("M12 7v5.200l3.500 2" + ring(12.0, 12.0, 9.0)),
    FLASH("M13 2.500 5 13.500h6L10 21.500l8.500-11.500h-6Z"),
    BULB("M9 18h6M10 21h4M8.500 14.500A6 6 0 1 1 15.500 14.500c-.700.600-1 1.300-1 2v1h-5v-1c0-.700-.300-1.400-1-2Z"),
}

private const val BOX = 24f

@Composable
fun Icon(glyph: Glyph, modifier: Modifier = Modifier, tint: Color = Tint.text, size: Dp = 22.dp, weight: Float = 2f) {
    val line = remember(glyph) { glyph.line.ifEmpty { null }?.let { PathParser().parsePathString(it).toPath() } }
    val solid = remember(glyph) { glyph.solid.ifEmpty { null }?.let { PathParser().parsePathString(it).toPath() } }
    Canvas(modifier.size(size)) {
        scale(this.size.width / BOX, pivot = androidx.compose.ui.geometry.Offset.Zero) {
            solid?.let { drawPath(it, tint, style = Fill) }
            line?.let { drawPath(it, tint, style = Stroke(weight, cap = StrokeCap.Round, join = StrokeJoin.Round)) }
        }
    }
}
