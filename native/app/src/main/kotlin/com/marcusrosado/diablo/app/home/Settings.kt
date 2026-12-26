package com.marcusrosado.diablo.app.home

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.AgentDot
import com.marcusrosado.diablo.app.chat.agentName
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.app.welcome.PairSheet
import com.marcusrosado.diablo.core.engine.Link
import kotlinx.coroutines.launch

@Composable
fun SettingsPage(onBack: () -> Unit, onWelcome: () -> Unit) {
    val diablo = LocalDiablo.current
    val context = LocalContext.current
    val edges = LocalEdges.current
    val sheet = LocalSheet.current
    val scope = rememberCoroutineScope()
    val link = pick { it.link }
    val device = pick { it.device }
    val aloud by diablo.choices.aloud
    val agent by diablo.choices.agent
    val version = remember { context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty() }
    Column(Modifier.fillMaxSize().background(Tint.bg)) {
        Bar(S.settings, onBack)
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(start = 16.dp + edges.left, end = 16.dp + edges.right, top = 8.dp, bottom = 24.dp + edges.bottom).widthIn(max = 640.dp),
            verticalArrangement = Arrangement.spacedBy(22.dp),
        ) {
            Group(S.Settings.hub) {
                val on = link == Link.ONLINE
                Setting(S.Settings.device, device?.name.orEmpty(), leading = { Box(Modifier.size(11.dp).background(if (on) Tint.speaking else Tint.attention, CircleShape)) })
                if (device == null) Setting(S.Pair.pair, onClick = { sheet.open { close -> PairSheet(close) } })
                else {
                    if (!on) Setting(S.Link.reconnect, onClick = diablo.engine::reconnect)
                    Setting(S.Settings.unpair, ink = Tint.trouble) {
                        sheet.open { close ->
                            Say(S.Settings.unpairAsk, Type.title)
                            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                                BigButton(S.cancel, Modifier.weight(1f), fill = Tint.press, ink = Tint.text, onClick = close)
                                BigButton(S.Settings.unpairYes, Modifier.weight(1f), fill = Tint.trouble, ink = Tint.bg) {
                                    scope.launch {
                                        diablo.engine.unpair()
                                        diablo.rooms.clear()
                                    }
                                    close()
                                }
                            }
                        }
                    }
                }
            }
            Group(S.Settings.voice) {
                Setting(S.Voice.aloud, onClick = { diablo.choices.setAloud(!aloud) }) {
                    Switch(aloud, null, colors = SwitchDefaults.colors(checkedTrackColor = Tint.listening, checkedThumbColor = Tint.bg))
                }
                Row(Modifier.fillMaxWidth().padding(12.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (who in listOf(null, "diablo", "milim")) Column(
                        Modifier.weight(1f).clip(Shape.field).background(if (who == agent) Tint.press else Color.Transparent).clickable(role = Role.RadioButton) { diablo.choices.setAgent(who) }.padding(vertical = 12.dp),
                        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        AgentDot(who)
                        Say(agentName(who), Type.sub.strong.ink(if (who == agent) Tint.text else Tint.dim), lines = 1)
                    }
                }
            }
            Group(S.Settings.app) {
                Setting(S.Welcome.again, onClick = onWelcome)
                Setting(S.Settings.version, version)
            }
        }
    }
}

@Composable
private fun Group(title: String, content: @Composable ColumnScope.() -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Say(title, Type.sub.strong.dim, Modifier.padding(horizontal = 4.dp))
        Column(Modifier.fillMaxWidth().clip(Shape.card).background(Tint.raised), content = content)
    }
}

@Composable
private fun Setting(label: String, value: String = "", ink: Color = Tint.text, leading: (@Composable () -> Unit)? = null, onClick: (() -> Unit)? = null, trailing: @Composable () -> Unit = {}) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp).clickable(enabled = onClick != null, role = Role.Button) { onClick?.invoke() }.padding(horizontal = 16.dp, vertical = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        leading?.invoke()
        Say(label, Type.row.ink(ink), Modifier.weight(1f))
        if (value.isNotEmpty()) Say(value, Type.sub.quiet, lines = 1)
        trailing()
    }
}
