package com.marcusrosado.diablo.app.chat

import android.Manifest
import android.net.Uri
import androidx.activity.compose.PredictiveBackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.material3.IconButton
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.home.LocalNav
import com.marcusrosado.diablo.app.home.LocalSplit
import com.marcusrosado.diablo.app.home.Place
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.hub.MAIN
import com.marcusrosado.diablo.core.chat.Words
import java.io.File
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

fun agentName(who: String?) = if (who == null) S.Agent.auto else Words.name(who)

@Composable
fun AgentDot(who: String?, modifier: Modifier = Modifier) {
    Row(modifier, horizontalArrangement = Arrangement.spacedBy((-4).dp)) {
        if (who != "milim") Spot(Tint.diablo, 13.dp)
        if (who != "diablo") Spot(Tint.milim, 13.dp)
    }
}

@Composable
fun ChatComposer(section: String, hint: String, modifier: Modifier = Modifier, where: List<String> = emptyList(), working: Boolean = false, onFocus: (Boolean) -> Unit = {}, onSent: () -> Unit = {}) {
    val diablo = LocalDiablo.current
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val draft = diablo.drafts[section]
    val agent by diablo.choices.agent
    val aloud by diablo.choices.aloud
    var fault by remember { mutableStateOf<String?>(null) }
    val focus = remember { FocusRequester() }
    LaunchedEffect(fault) {
        if (fault != null) {
            delay(4_000)
            fault = null
        }
    }
    DisposableEffect(section) { onDispose { diablo.ear.drop(section) } }

    val attach = { uris: List<Uri>, from: File? ->
        if (uris.isNotEmpty()) scope.launch {
            fault = when (diablo.drafts.add(section, uris)) {
                Refused.TOO_BIG -> S.Attach.tooBig
                Refused.EMPTY -> S.Attach.empty
                Refused.TOO_MANY -> S.Attach.tooMany
                null -> null
            }
            from?.delete()
        }
        Unit
    }
    var shot by rememberSaveable { mutableStateOf<String?>(null) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { took ->
        val at = shot
        if (took && at != null) attach(listOf(FileProvider.getUriForFile(context, "${context.packageName}.files", File(at))), File(at))
    }
    val shoot = {
        val at = diablo.engine.copyFor("photo.jpg")
        shot = at.path
        runCatching { camera.launch(FileProvider.getUriForFile(context, "${context.packageName}.files", at)) }.onFailure { fault = S.Attach.cameraFailed }
        Unit
    }
    val mayShoot = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { if (it) shoot() else fault = S.Attach.cameraFailed }
    val photos = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(Drafts.MOST)) { attach(it, null) }
    val files = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { attach(it, null) }
    val mike = rememberMike(section, { fault = S.Voice.mic }) {
        diablo.ear.open(section) { heard ->
            if (heard.text.isNotEmpty()) diablo.drafts.change(section) { it.copy(text = joined(it.text, heard.text)) } else if (!heard.why.isNullOrEmpty()) fault = heard.why
        }
    }

    val reply = draft.reply
    val unquote = { diablo.drafts.change(section) { it.copy(reply = null) } }
    LaunchedEffect(reply?.id) { if (reply != null) runCatching { focus.requestFocus() } }
    PredictiveBackHandler(reply != null) { progress ->
        progress.collect {}
        unquote()
    }

    key(section) {
        Composer(
            draft.text, { next -> diablo.drafts.change(section) { it.copy(text = next) } }, hint,
            onSend = {
                val out = diablo.drafts.take(section)
                if (!out.empty) {
                    diablo.engine.send(out.text, section, out.files, where, out.reply, agent)
                    onSent()
                }
            },
            modifier, ready = !draft.empty, sendKey = false, busy = working, onStop = { scope.launch { diablo.engine.stopTurn(section) } }, mike = mike,
            add = listOf(
                Item(Glyph.CAMERA, S.Attach.camera) { mayShoot.launch(Manifest.permission.CAMERA) },
                Item(Glyph.PICTURE, S.Attach.photos) { photos.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                Item(Glyph.FOLDER, S.Attach.files) { files.launch(arrayOf("*/*")) },
                Item(Glyph.SPEAKER, S.Voice.aloud, on = aloud) { diablo.choices.setAloud(!aloud) },
            ),
            tray = Tray(draft.files, { S.Attach.remove(draft.files[it].name) }) { diablo.drafts.drop(section, draft.files[it]) },
            fault = fault, onFault = { fault = null }, focus = focus, onFocus = onFocus,
            above = reply?.let { { Quote(it, onClose = unquote) } },
        ) {
            var open by remember { mutableStateOf(false) }
            Box {
                IconButton({ open = true }, Modifier.semantics { contentDescription = S.Agent.who(agentName(agent)) }) { AgentDot(agent) }
                Menu(open, { open = false }, listOf(null, "diablo", "milim").map { who ->
                    Item(null, agentName(who), on = who == agent, art = { Box(Modifier.width(24.dp), contentAlignment = Alignment.Center) { AgentDot(who) } }) { diablo.choices.setAgent(who) }
                })
            }
        }
    }
}

@Composable
fun TalkFoot(place: Place): (@Composable () -> Unit)? {
    val nav = LocalNav.current
    return if (LocalSplit.current) null else ({ ChatComposer(MAIN, place.hint, where = nav.where) { nav.home() } })
}
