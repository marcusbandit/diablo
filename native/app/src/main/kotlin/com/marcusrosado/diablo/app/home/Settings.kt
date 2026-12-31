package com.marcusrosado.diablo.app.home

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.AgentDot
import com.marcusrosado.diablo.app.chat.agentName
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.reminders.rememberAlerts
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.app.welcome.PairSheet
import com.marcusrosado.diablo.core.engine.Link
import kotlinx.coroutines.launch

@Composable
fun SettingsPage(onBack: () -> Unit, onWelcome: () -> Unit) {
    val diablo = LocalDiablo.current
    val context = LocalContext.current
    val sheet = LocalSheet.current
    val scope = rememberCoroutineScope()
    val link = pick { it.link }
    val device = pick { it.device }
    val aloud by diablo.choices.aloud
    val agent by diablo.choices.agent
    val alerts = rememberAlerts()
    val version = remember { context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty() }
    RoomPage(
        S.settings, onBack,
        first = {
            val on = link == Link.ONLINE
            Entries(
                buildList {
                    add(Entry(S.Settings.device, lead = { Spot(if (on) Tint.speaking else Tint.attention, 11.dp) }, trail = { Say(device?.name.orEmpty(), Type.sub.quiet, lines = 1) }))
                    if (device == null) add(Entry(S.Pair.pair) { sheet.open { close -> PairSheet(close) } })
                    else {
                        if (!on) add(Entry(S.Link.reconnect, run = diablo.engine::reconnect))
                        add(Entry(S.Settings.unpair, ink = Tint.trouble) {
                            sheet.open { close ->
                                Confirm(S.Settings.unpairAsk, S.Settings.unpairYes, close) {
                                    scope.launch { diablo.engine.unpair() }
                                    close()
                                }
                            }
                        })
                    }
                },
                title = S.Settings.hub,
            )
            Entries(
                listOf(
                    flip(S.Voice.aloud, aloud) { diablo.choices.setAloud(!aloud) },
                    Entry(body = { Segments(listOf(null, "diablo", "milim").map { it to agentName(it) }, agent, Modifier.fillMaxWidth(), lead = { AgentDot(it) }) { diablo.choices.setAgent(it) } }),
                ),
                title = S.Settings.voice,
            )
            Entries(listOf(flip(S.Alerts.title, alerts.on, Glyph.BELL) { if (alerts.on) alerts.turnOff() else alerts.turnOn() }), title = S.reminders)
        },
        second = { Entries(listOf(Entry(S.Welcome.again, run = onWelcome), Entry(S.Settings.version, trail = { Say(version, Type.sub.quiet) })), title = S.Settings.app) },
    )
}
