package com.marcusrosado.diablo.watch

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.wear.compose.material3.AlertDialog
import androidx.wear.compose.material3.AlertDialogDefaults
import androidx.wear.compose.material3.Button
import androidx.wear.compose.material3.ButtonDefaults
import androidx.wear.compose.material3.EdgeButton
import androidx.wear.compose.material3.FilledTonalButton
import androidx.wear.compose.material3.ListHeader
import androidx.wear.compose.material3.MaterialTheme
import androidx.wear.compose.material3.SwitchButton
import androidx.wear.compose.material3.Text

@Composable
fun Settings(model: WatchModel, open: (String) -> Unit) {
    var confirm by remember { mutableStateOf(false) }
    ListScreen {
        item { ListHeader { Text(stringResource(R.string.home_settings)) } }
        if (model.paired) {
            item { Body(stringResource(R.string.settings_paired_as, model.hub.store.deviceName), color = MaterialTheme.colorScheme.onSurface) }
            item {
                val route = when (model.route) {
                    null -> if (model.away) R.string.settings_route_none else null
                    "phone", "vpn" -> R.string.settings_route_phone
                    "wifi" -> R.string.settings_route_wifi
                    else -> R.string.settings_route_other
                }
                if (route != null) Body(stringResource(route))
            }
        } else {
            item {
                Button(
                    onClick = { open(Routes.PAIR) },
                    modifier = Modifier.fillMaxWidth(),
                    icon = { Glyph(R.drawable.ic_link) },
                    label = { Text(stringResource(R.string.settings_pair)) },
                )
            }
        }
        item {
            SwitchButton(
                checked = model.speak,
                onCheckedChange = model::speakReplies,
                modifier = Modifier.fillMaxWidth(),
                label = { Text(stringResource(R.string.settings_speak)) },
            )
        }
        item {
            FilledTonalButton(
                onClick = { open(Routes.INTRO_AGAIN) },
                modifier = Modifier.fillMaxWidth(),
                label = { Text(stringResource(R.string.settings_intro)) },
            )
        }
        if (model.paired) {
            item {
                FilledTonalButton(
                    onClick = { confirm = true },
                    modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.filledTonalButtonColors(contentColor = Ink.trouble),
                    label = { Text(stringResource(R.string.settings_unpair)) },
                )
            }
        }
        item { Body(stringResource(R.string.settings_version, BuildConfig.VERSION_NAME), color = MaterialTheme.colorScheme.outline) }
    }
    AlertDialog(
        visible = confirm,
        onDismissRequest = { confirm = false },
        title = { Text(stringResource(R.string.settings_unpair_confirm)) },
        confirmButton = {
            AlertDialogDefaults.ConfirmButton(onClick = {
                confirm = false
                model.unpair()
            })
        },
        dismissButton = { AlertDialogDefaults.DismissButton(onClick = { confirm = false }) },
    )
}

@Composable
fun PairScreen(model: WatchModel, onDone: () -> Unit) {
    val enter = rememberTextInput(stringResource(R.string.pair_code_label)) { model.pair(it) }
    LaunchedEffect(Unit) { model.clearPairing() }
    ListScreen(edge = if (model.paired) {
        { EdgeButton(onClick = onDone) { Text(stringResource(R.string.done)) } }
    } else null) {
        pairItems(model, enter)
    }
}
