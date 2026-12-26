package com.marcusrosado.diablo.app.workout

import androidx.compose.runtime.Composable
import com.marcusrosado.diablo.app.ui.Bar
import com.marcusrosado.diablo.app.ui.S

@Composable
fun Workout(onBack: () -> Unit) = Bar(S.workout, onBack)
