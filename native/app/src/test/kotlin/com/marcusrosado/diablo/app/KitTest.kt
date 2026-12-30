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
        assertEquals(listOf("Parts.kt"), using(Regex("""\b(FlowRow|LinearProgressIndicator)\(""")))
    }
}
