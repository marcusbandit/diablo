package com.marcusrosado.diablo.watch

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.navigation.NavHostController
import androidx.wear.compose.material3.AppScaffold
import androidx.wear.compose.material3.TimeText
import androidx.wear.compose.navigation.SwipeDismissableNavHost
import androidx.wear.compose.navigation.composable
import androidx.wear.compose.navigation.rememberSwipeDismissableNavController

object Routes {
    const val INTRO = "intro"
    const val INTRO_AGAIN = "intro_again"
    const val HOME = "home"
    const val MENU = "menu"
    const val REPLY = "reply"
    const val WAITING = "waiting"
    const val MESSAGES = "messages"
    const val LINE = "line/{id}"
    const val ASK = "ask/{id}"
    const val REMINDERS = "reminders"
    const val SETTINGS = "settings"
    const val PAIR = "pair"
    fun line(id: Long) = "line/$id"
    fun ask(id: String) = "ask/$id"
}

/** Starts listening when the mic is allowed, asks for it first when it is not. */
@Composable
fun rememberListen(model: WatchModel, nav: NavHostController): () -> Unit {
    val context = LocalContext.current
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) model.listen() else model.noMic()
    }
    return {
        if (nav.currentDestination?.route != Routes.HOME) nav.popBackStack(Routes.HOME, inclusive = false)
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            model.listen()
        } else {
            ask.launch(Manifest.permission.RECORD_AUDIO)
        }
    }
}

@Composable
fun WatchApp(model: WatchModel, talkAsks: Int) {
    val nav = rememberSwipeDismissableNavController()
    val listen = rememberListen(model, nav)
    LaunchedEffect(talkAsks) {
        if (talkAsks > 0 && model.onboarded) listen()
    }
    AppScaffold(timeText = { if (!model.ambient) TimeText() }) {
        SwipeDismissableNavHost(
            navController = nav,
            startDestination = if (model.onboarded) Routes.HOME else Routes.INTRO,
        ) {
            composable(Routes.INTRO) {
                Intro(model, again = false) {
                    model.finishOnboarding()
                    nav.navigate(Routes.HOME) { popUpTo(Routes.INTRO) { inclusive = true } }
                }
            }
            composable(Routes.INTRO_AGAIN) {
                Intro(model, again = true) { nav.popBackStack() }
            }
            composable(Routes.HOME) {
                Home(model, onTalk = listen, open = { nav.navigate(it) })
            }
            composable(Routes.MENU) {
                Menu(model, onTalk = listen) { route ->
                    if (route == Routes.HOME) nav.popBackStack(Routes.HOME, inclusive = false) else nav.navigate(route)
                }
            }
            composable(Routes.REPLY) {
                ReplyScreen(model, onTalk = listen, onAnswered = { nav.popBackStack(Routes.HOME, inclusive = false) })
            }
            composable(Routes.WAITING) {
                Waiting(model) { nav.navigate(it) }
            }
            composable(Routes.MESSAGES) {
                Messages(model) { nav.navigate(Routes.line(it)) }
            }
            composable(Routes.LINE) { entry ->
                val id = entry.arguments?.getString("id")?.toLongOrNull() ?: 0
                LineScreen(model, id)
            }
            composable(Routes.ASK) { entry ->
                val id = entry.arguments?.getString("id") ?: ""
                AskScreen(model, id) { ask, picks, words ->
                    model.answer(ask, picks, words)
                    nav.popBackStack(Routes.HOME, inclusive = false)
                }
            }
            composable(Routes.REMINDERS) {
                Reminders(model)
            }
            composable(Routes.SETTINGS) {
                Settings(model, open = { nav.navigate(it) })
            }
            composable(Routes.PAIR) {
                PairScreen(model) { nav.popBackStack(Routes.HOME, inclusive = false) }
            }
        }
    }
}
