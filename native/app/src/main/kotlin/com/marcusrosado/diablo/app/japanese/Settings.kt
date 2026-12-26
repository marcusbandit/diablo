package com.marcusrosado.diablo.app.japanese

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.engine.Said
import com.marcusrosado.diablo.core.jsonOf
import com.marcusrosado.diablo.core.list
import com.marcusrosado.diablo.core.obj
import com.marcusrosado.diablo.core.objects
import com.marcusrosado.diablo.core.text
import com.marcusrosado.diablo.core.texts
import com.marcusrosado.diablo.core.whole
import kotlinx.coroutines.launch

private const val KEY = "coach-settings"

@Composable
fun ColumnScope.SettingsSheet() {
    val diablo = LocalDiablo.current
    val scope = rememberCoroutineScope()
    val io by diablo.choices.io
    val now = room(KEY, "/v1/coach/settings", "coach-settings").data
    var fault by remember { mutableStateOf<String?>(null) }
    val change = { what: Pair<String, Any> ->
        scope.launch {
            when (val said = diablo.engine.tell { it.send("PUT", "/v1/coach/settings", jsonOf(what)) }) {
                is Said.Ok -> {
                    diablo.rooms.put(KEY, said.value)
                    diablo.rooms.again("coach")
                }
                is Said.No -> fault = S.offline
            }
        }
        Unit
    }
    val may = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { if (it) diablo.choices.setIo(io.copy(speaking = true)) else fault = S.Voice.mic }
    Column(Modifier.fillMaxWidth().clip(Shape.card).background(Tint.raised)) {
        Flip(Glyph.SPEAKER, S.Learn.listening, io.listening) {
            if (io.listening) diablo.lesson.voice.hush()
            diablo.choices.setIo(io.copy(listening = !io.listening))
        }
        Flip(Glyph.MIC, S.Learn.speaking, io.speaking) { if (!io.speaking && !diablo.ear.allowed) may.launch(Manifest.permission.RECORD_AUDIO) else diablo.choices.setIo(io.copy(speaking = !io.speaking)) }
        if (io.speaking) Flip(Glyph.FLASH, S.Learn.handsFree, io.handsFree) { diablo.choices.setIo(io.copy(handsFree = !io.handsFree)) }
    }
    fault?.let { Say(it, Type.sub.strong.ink(Tint.attention)) }
    if (now == null) return
    now.obj("language")?.let { l ->
        val options = l.objects("options").map { it.text("code") to it.text("name") }
        if (options.size > 1) Choice(S.Learn.language) { Segments(options, l.text("value"), Modifier.fillMaxWidth()) { change("language" to it) } }
    }
    now.obj("length")?.let { l ->
        val options = l["options"].list.mapNotNull { it.whole?.toInt() }.map { it to if (it == 0) "∞" else "$it" }
        Choice(S.Learn.length) { Segments(options, l.whole("value")?.toInt() ?: 0, Modifier.fillMaxWidth()) { change("length" to it) } }
    }
    now.obj("level")?.let { l ->
        val value = l.whole("value")?.toInt() ?: 0
        val max = l.whole("max")?.toInt() ?: 0
        Choice(S.Learn.level) {
            Row(Modifier.fillMaxWidth().height(44.dp), horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.Bottom) {
                for (i in 0..max) Box(Modifier.weight(1f).fillMaxHeight().clickable(onClickLabel = "$i", role = Role.RadioButton) { change("level" to i) }, contentAlignment = Alignment.BottomCenter) {
                    Box(Modifier.fillMaxWidth().fillMaxHeight(0.3f + 0.7f * i / max.coerceAtLeast(1)).clip(Shape.tick).background(if (i <= value) Tint.listening else Tint.press))
                }
            }
            l.texts("samples").getOrNull(value)?.let { Say(it, Type.row) }
        }
    }
    now.obj("kinds")?.let { k ->
        val on = k.texts("value")
        Choice(S.Learn.kinds) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (o in k.objects("options")) {
                    val id = o.text("id")
                    Chip(o.text("name"), glyph = if (id in on) Glyph.CHECK else null, fill = if (id in on) Tint.listening.copy(alpha = 0.26f) else Tint.raised) {
                        val next = if (id in on) on - id else on + id
                        if (next.isNotEmpty()) change("kinds" to next)
                    }
                }
            }
        }
    }
}

@Composable
private fun Choice(title: String, content: @Composable ColumnScope.() -> Unit) = Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
    Say(title, Type.sub.strong.quiet)
    content()
}

@Composable
private fun Flip(glyph: Glyph, label: String, on: Boolean, onFlip: () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 58.dp).clickable(role = Role.Switch, onClick = onFlip).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
        Icon(glyph, tint = if (on) Tint.listening else Tint.dim)
        Say(label, Type.row, Modifier.weight(1f))
        Switch(on, null, colors = SwitchDefaults.colors(checkedTrackColor = Tint.listening, checkedThumbColor = Tint.bg))
    }
}
