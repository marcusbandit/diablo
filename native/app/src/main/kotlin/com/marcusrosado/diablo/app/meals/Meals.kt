package com.marcusrosado.diablo.app.meals

import androidx.compose.runtime.Composable
import com.marcusrosado.diablo.app.ui.Bar
import com.marcusrosado.diablo.app.ui.S

@Composable
fun Meals(onBack: () -> Unit, onScan: () -> Unit) = Bar(S.meals, onBack)
