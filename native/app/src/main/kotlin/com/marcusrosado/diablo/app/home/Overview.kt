package com.marcusrosado.diablo.app.home

import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.Composable
import com.marcusrosado.diablo.app.chat.Do
import com.marcusrosado.diablo.app.ui.Glyph
import com.marcusrosado.diablo.app.ui.S

@Composable
fun Overview(shown: Boolean, onOpen: (Place) -> Unit) {
    Column {
        Do(Glyph.CUTLERY, S.meals) { onOpen(Place.MEALS) }
        Do(Glyph.DUMBBELL, S.workout) { onOpen(Place.WORKOUT) }
        Do(Glyph.TORII, S.japanese) { onOpen(Place.JAPANESE) }
        Do(Glyph.SLIDERS, S.settings) { onOpen(Place.SETTINGS) }
    }
}
