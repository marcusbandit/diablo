package com.marcusrosado.diablo.app.welcome

import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.chat.Field
import com.marcusrosado.diablo.app.pick
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.engine.PairingFault

fun faultWords(fault: PairingFault): String = when (fault) {
    PairingFault.NOT_A_CODE -> S.Pair.notACode
    PairingFault.NO_HUB -> S.Pair.noHub
    PairingFault.SILENT -> S.Pair.silent
    PairingFault.UNKNOWN_CODE -> S.Pair.unknown
    PairingFault.TOO_MANY -> S.Pair.tooMany
    PairingFault.REFUSED -> S.Pair.refused
}

@Composable
fun PairForm(modifier: Modifier = Modifier) {
    val engine = LocalDiablo.current.engine
    val pairing = pick { it.pairing }
    var code by remember { mutableStateOf("") }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(14.dp)) {
        val ask = pairing.confirm
        if (ask != null) {
            Say(S.Pair.ask(ask.host.orEmpty().substringAfter("://")), Type.row.strong)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                BigButton(S.cancel, Modifier.weight(1f), fill = Tint.press, ink = Tint.text) { engine.confirmHost(false) }
                BigButton(S.Pair.pair, Modifier.weight(1f)) { engine.confirmHost(true) }
            }
        } else {
            Field(code, { code = it.trimStart() }, S.Pair.code, style = Type.row.tabular, lines = 2)
            pairing.fault?.let { Say(faultWords(it), Type.sub.ink(Tint.attention)) }
            BigButton(if (pairing.working) S.Pair.working else S.Pair.pair, Modifier.fillMaxWidth(), enabled = code.isNotBlank() && !pairing.working) { engine.pairFrom(code) }
        }
    }
}

@Composable
fun ColumnScope.PairSheet(close: () -> Unit) {
    val before = remember { mutableStateOf<Long?>(-1) }
    val device = pick { it.device?.id }
    LaunchedEffect(device) {
        if (before.value == -1L) before.value = device else if (device != null && device != before.value) close()
    }
    Say(S.Pair.title, Type.title)
    PairForm()
}
