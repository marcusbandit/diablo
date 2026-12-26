package com.marcusrosado.diablo.app.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import com.marcusrosado.diablo.core.room.Counts
import com.marcusrosado.diablo.core.room.Group

val Group.ink: Color
    get() = when (this) {
        Group.PUSH -> Tint.push
        Group.PULL -> Tint.pull
        Group.LEGS -> Tint.legs
        Group.CORE -> Tint.core
        Group.CARDIO -> Color(0xFFD9668C)
        Group.OTHER -> Color(0xFF8A9099)
    }

private const val BICEPS = "M74.5 58.5C77.5 56 79.5 57 80.5 62C82 69 81.5 75 79.5 80C76.5 80.5 74.5 78 73.5 73C72.5 67.5 72.5 62 74.5 58.5Z"
private const val FOREARM = "M75 81C78 83 81 82 82 79.500C85 88 86.500 97 86 106C84.500 108 82 108 80.500 106C78 98 75.500 90 75 81Z"
private const val HAND = "M80.500 108C83 110 85.500 110 86.500 108C89 112 89 118 86.500 122C83.500 123 81 120 80.500 116Z"
private const val FOOT = "M61.500 204L67.500 204C69 208 72.500 211 71.500 214L60.500 214C60 210 61 207 61.500 204Z"
private const val NECK = "M50 27.500L55.500 26.500C55.500 31 58 33.500 63 35.500L50 38Z"

private val FRONT: List<Pair<Group?, String>> = listOf(
    null to NECK, null to HAND, null to FOOT,
    Group.PUSH to "M64 37C71 35.500 77 40 77.500 48C77.500 52 76 55 74 57C72 51 68 46 62.500 43C62 40 62 38 64 37Z",
    Group.PUSH to "M51 41C55 38 60 39 63 44.500C69 48 71.500 53 70.500 57C67 64 57 65.500 51 61Z",
    Group.PULL to BICEPS, Group.PULL to FOREARM,
    Group.CORE to "M51 64.500C55 67 58.500 66.500 61 65C62 75 61.500 88 59 100C57 106 54 110 51 112Z",
    Group.CORE to "M63 64.500C66 63.500 68.500 61.500 70 60C70 70 67.500 78 68.500 88C69 93 70.500 97 71 100C67 103 63.500 104 61 104C63.500 90 64.500 77 63 64.500Z",
    Group.LEGS to "M52 115C58 111 66 106 71.500 103.500C75.500 113 76 128 73 142C71.500 149 69.500 153 66.500 155C62 156 59 153 57.500 148C54 137 51.500 126 52 115Z",
    Group.LEGS to "M58.500 158C62 160 66.500 160 70 157C73.500 166 73 178 69.500 190C68.500 195 68 199 67.500 202L61.500 202C61.500 190 57.500 174 58.500 158Z",
)

private val BACK: List<Pair<Group?, String>> = listOf(
    null to HAND, null to FOOT,
    Group.PULL to "M50.600 28L55 27C55.500 32 59 35 64 36.500C60 43 54.500 52 50.600 62Z",
    Group.PULL to "M66 37.500C72 36 77.500 41 77.500 49C77 53 76 55 74.500 56.500C71 51 66.500 47.500 61.500 46C63 43 65 40 66 37.500Z",
    Group.PULL to "M61 48C66 49.500 70 53 72 57.500C70.500 66 68.500 74 66 82C61 82 56 80 51 76L51 65C54.500 58 57.500 52.500 61 48Z",
    Group.PUSH to BICEPS, Group.PULL to FOREARM,
    Group.CORE to "M51 78.500C56 82 61 84 66 84C66 90 67.500 95 69.500 99C63 98 56 100 51 104Z",
    Group.LEGS to "M51 107C57 101.500 65 100.500 70.500 102C74 108 74.500 116 72.500 122C66 127 57 126 51 121Z",
    Group.LEGS to "M52 125C59 129 67 129 73.500 125C74.500 135 72.500 146 69.500 154C66 152 62 152 59 155C55.500 146 52.500 136 52 125Z",
    Group.LEGS to "M58.500 158C62 154.500 66.500 154.500 70 157.500C74 166 73.500 178 69.500 189C68.500 194 68 198 67.500 202L61.500 202C61.500 190 57 174 58.500 158Z",
)

private const val WIDE_BOX = 184f
private const val TALL_BOX = 218f
private const val SKIP = 92f
private const val ENOUGH = 14f

private class Part(val group: Group?, val path: Path, val box: Rect)

private fun parts(of: List<Pair<Group?, String>>) = of.map { (g, d) -> PathParser().parsePathString(d).toPath().let { Part(g, it, it.getBounds()) } }

@Composable
fun BodyMap(counts: Counts, modifier: Modifier = Modifier, chosen: Group? = null, onPick: (Group) -> Unit = {}) {
    val front = remember { parts(FRONT) }
    val back = remember { parts(BACK) }
    val levels = Group.entries.associateWith { g ->
        val sets = counts[g] ?: 0
        val to by animateFloatAsState(if (sets == 0) 0f else 0.35f + 0.65f * (sets / ENOUGH).coerceAtMost(1f), tween(600), label = "level")
        to
    }
    val dim = Color(0xFF34373D)
    Canvas(
        modifier.aspectRatio(WIDE_BOX / TALL_BOX).semantics { contentDescription = Group.entries.filter { (counts[it] ?: 0) > 0 }.joinToString { "${S.Train.groups[it]} ${counts[it]}" } }.pointerInput(Unit) {
            detectTapGestures { at ->
                val k = WIDE_BOX / size.width
                val x = at.x * k + 4
                val y = at.y * k
                val turned = x > SKIP + 4
                val local = (if (turned) x - SKIP else x).let { if (it < 50) 100 - it else it }
                val hit = (if (turned) back else front).filter { it.group != null && it.box.inflate(3f).contains(Offset(local, y)) }.minByOrNull { (it.box.center - Offset(local, y)).getDistance() }
                hit?.group?.let(onPick)
            }
        },
    ) {
        fun DrawScope.figure(parts: List<Part>) {
            drawOval(dim, Offset(41f, 3f), androidx.compose.ui.geometry.Size(18f, 23f))
            for (side in listOf(1f, -1f)) scale(side, 1f, Offset(50f, 0f)) {
                for (p in parts) {
                    val g = p.group
                    val level = g?.let(levels::get) ?: 0f
                    val ink = if (g == null || level == 0f) dim else lerp(dim, g.ink, level)
                    drawPath(p.path, if (chosen != null && g != chosen) lerp(ink, Tint.raised, 0.72f) else ink)
                }
            }
        }
        scale(size.width / WIDE_BOX, Offset.Zero) {
            translate(-4f, 1f) { figure(front) }
            translate(SKIP - 4f, 1f) { figure(back) }
        }
    }
}
