package com.marcusrosado.diablo.app

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.graphics.luminance
import com.marcusrosado.diablo.app.japanese.ink
import com.marcusrosado.diablo.app.japanese.inked
import com.marcusrosado.diablo.app.ui.Tint
import com.marcusrosado.diablo.core.room.Mark
import com.marcusrosado.diablo.core.room.Paint
import com.marcusrosado.diablo.core.room.Ruby
import com.marcusrosado.diablo.core.room.Shade
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class KitTest {
    private val sources = File("src/main/kotlin").walk().filter { it.extension == "kt" }.toList()

    private fun using(what: Regex) = sources.filter { what.containsMatchIn(it.readText()) }.map { it.name }.sorted()

    @Test
    fun textIsOnlyTypedInTheSharedComposerAndFields() {
        assertEquals(listOf("Composer.kt", "Field.kt"), using(Regex("""\b(Basic|Outlined)?(Secure)?TextField\(""")))
    }

    @Test
    fun everyComposerIsTheSharedOne() {
        assertEquals(listOf("ChatComposer.kt", "Composer.kt", "Japanese.kt", "MealComposer.kt"), using(Regex("""(?<![A-Za-z])Composer\(""")))
    }

    @Test
    fun aMarkInsideAReadingColoursOnlyItsOwnLetters() {
        val text = inked("水飲んだ", Paint(listOf(Ruby("水飲", "みずの")), listOf(Mark(0, 1, Shade.RED), Mark(1, 9, Shade.GREEN), Mark(20, 21, Shade.NEW))))
        assertEquals(listOf(Triple(0, 1, Tint.red), Triple(1, 4, Tint.green)), text.spanStyles.map { Triple(it.start, it.end, it.item.color) })
    }

    @Test
    fun everyColourCanBeReadOnEveryCard() {
        fun light(color: Color) = color.luminance() + 0.05f
        for (ink in Shade.entries.map { it.ink }) for (card in Shade.entries.map { it.ink.copy(alpha = 0.16f).compositeOver(Tint.raised) }) assertTrue(light(ink) / light(card) >= 4.5f)
    }
}
