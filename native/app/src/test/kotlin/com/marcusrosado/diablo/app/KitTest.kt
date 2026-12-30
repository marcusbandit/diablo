package com.marcusrosado.diablo.app

import java.io.File
import org.junit.Assert.assertEquals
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
    fun everyRowInAListIsTheSharedOne() {
        assertEquals(listOf("List.kt"), using(Regex("""ListItem\(""")))
        assertEquals(emptyList<String>(), using(Regex("""Row\(\s*Modifier\.fillMaxWidth\(\)[^\n]*\.clickable\(""")))
        assertEquals(listOf("Kit.kt", "List.kt"), using(Regex("""\b(Switch|Checkbox|RadioButton)\((?!value)""")).minus("Kit.kt").plus("Kit.kt").sorted())
    }

    @Test
    fun partsAreDrawnOnce() {
        assertEquals(listOf("Kit.kt", "Parts.kt"), using(Regex("""\b(FlowRow|LinearProgressIndicator|FilterChip)\(""")))
        assertEquals(listOf("Charts.kt"), using(Regex("""\bCircularProgressIndicator\(""")))
        assertEquals(listOf("Parts.kt"), using(Regex("""Shape\.tick\b""")))
        assertEquals(listOf("Parts.kt"), using(Regex("""Box\([^\n]*background\([^\n,]+, CircleShape\)[ })]*$""", RegexOption.MULTILINE)))
        assertEquals(emptyList<String>(), using(Regex("""\.selectable\(|height\(1\.dp\)\.background""")))
        assertEquals(listOf("Composer.kt", "Page.kt", "Parts.kt"), using(Regex("""\bDots\(\)""")))
        assertEquals(listOf("Blocks.kt", "Files.kt", "Talk.kt"), using(Regex("""ContentScale\.Crop|rememberPicture\(""")))
    }

    @Test
    fun bigNumbersAreFigures() {
        assertEquals(emptyList<String>(), using(Regex("""\bSay\([^\n]*Type\.number\(""")))
    }

    @Test
    fun faultsAreSaidOneWay() {
        assertEquals(listOf("Pair.kt", "Parts.kt", "Reminders.kt"), using(Regex("""\bSay\([^\n]*Type\.(sub|row|body)[.a-z]*\.ink\(Tint\.attention\)""")))
    }

    @Test
    fun talkLooksTheSameEverywhere() {
        assertEquals(listOf("Speech.kt", "Welcome.kt"), using(Regex("""Shape\.bubble\b""")))
        assertEquals(listOf("Asks.kt", "Reminders.kt"), using(Regex("""\bAskRow\(""")))
        assertEquals(listOf("Blocks.kt", "Japanese.kt", "Speech.kt"), using(Regex("""(?<!\w)Settled\(""")))
        assertEquals(emptyList<String>(), using(Regex("""IntrinsicSize\.Min|width\([345]\.dp\)\.fillMaxHeight""")))
    }
}
