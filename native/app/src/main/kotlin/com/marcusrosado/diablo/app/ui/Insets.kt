package com.marcusrosado.diablo.app.ui

import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.systemBars
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.unit.IntRect

val WindowInsets.Companion.bars: IntRect
    @Composable get() {
        val density = LocalDensity.current
        val way = LocalLayoutDirection.current
        val system = systemBars
        val hole = displayCutout
        return IntRect(
            maxOf(system.getLeft(density, way), hole.getLeft(density, way)),
            maxOf(system.getTop(density), hole.getTop(density)),
            maxOf(system.getRight(density, way), hole.getRight(density, way)),
            maxOf(system.getBottom(density), hole.getBottom(density)),
        )
    }
