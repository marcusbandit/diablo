package com.marcusrosado.diablo.core

import com.marcusrosado.diablo.core.room.*
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class GroceriesRoomTest {
    private val milk = Grocery(1, "Oat milk")
    private val pears = Grocery(2, "Pears")
    private val bread = Grocery(3, "Rye bread")
    private val eggs = Grocery(4, "Eggs")
    private val list = Groceries(listOf(milk, pears), listOf(bread), listOf(eggs), listOf(Often("Tofu", 5)))

    @Test
    fun `the panel is read and rows without a name or id are left out`() {
        val raw = """{"section":"groceries","objects":[{"kind":"list"},{"kind":"groceries","need":[{"id":1,"name":"Oat milk"},{"id":9},{"name":"Nothing"},{"id":2,"name":"Pears"}],
            "got":[{"id":3,"name":"Rye bread"}],"home":[{"id":4,"name":"Eggs"}],"often":[{"name":"Tofu","times":5},{"times":2}]}]}"""
        assertEquals(list, readGroceries(parseJson(raw).obj))
        assertNull(readGroceries(parseJson("""{"section":"groceries","objects":[]}""").obj))
        assertNull(readGroceries(null))
    }

    @Test
    fun `words split on commas and new lines but not inside a number`() {
        assertEquals(listOf("Oat milk", "6 eggs", "1,5 l juice", "Rye bread"), groceryNames(" oat   milk, 6 eggs,1,5 l juice\n\nrye bread. ,Oat Milk!"))
        assertEquals(emptyList<String>(), groceryNames(" , \n . "))
        assertEquals(listOf("Milk", "Eggs", "Bread"), groceryNames("Milk, eggs, and bread."))
        assertEquals(listOf("Oat milk", "Eggs"), groceryNames(spokenGroceries("Oat milk.", "Eggs.")))
        assertEquals("Eggs", spokenGroceries("", "Eggs."))
        assertEquals(60, groceryName("a".repeat(90)).length)
    }

    @Test
    fun `a tick moves an item and unticking puts it back in its place`() {
        val ticked = list.after(Errand.Mark(Fate.BOUGHT, milk))
        assertEquals(listOf(pears) to listOf(milk, bread), ticked.need to ticked.got)
        assertEquals(list, ticked.after(Errand.Mark(Fate.UNBOUGHT, milk)))
        assertEquals(ticked, ticked.after(Errand.Mark(Fate.BOUGHT, milk)))
    }

    @Test
    fun `clearing brings the bought ones home and using one takes it away`() {
        val cleared = list.after(Errand.Clear)
        assertEquals(emptyList<Grocery>() to listOf(bread, eggs), cleared.got to cleared.home)
        assertEquals(listOf(bread), cleared.after(Errand.Mark(Fate.USED, eggs)).home)
        assertEquals(listOf(eggs), cleared.after(Errand.Mark(Fate.TOSSED, bread)).home)
        assertEquals(listOf(pears), list.after(Errand.Mark(Fate.REMOVE, milk)).need)
    }

    @Test
    fun `adding never doubles an item and a ticked one goes back to buy`() {
        val tofu = Grocery(-1, "tofu")
        val more = list.after(Errand.Want(listOf(tofu, Grocery(-2, "pears"), Grocery(-3, "rye bread"))))
        assertEquals(listOf(milk, pears, bread, tofu), more.need)
        assertEquals(emptyList<Grocery>() to emptyList<Often>(), more.got to more.often)
    }

    @Test
    fun `an item the hub has not numbered yet is asked for by the number it got`() {
        val draft = Grocery(-1, "Tofu")
        assertNull(list.ask(Errand.Mark(Fate.BOUGHT, draft)))
        val known = list.copy(need = list.need + Grocery(8, "Tofu"))
        val act = known.ask(Errand.Mark(Fate.BOUGHT, draft))!!
        assertEquals("bought" to 8L, act.text("action") to act.obj("args")!!.whole("id"))
        assertEquals(8L, known.after(Errand.Mark(Fate.BOUGHT, draft)).got.first().id)
        assertEquals(listOf("Tofu"), list.ask(Errand.Want(listOf(draft)))!!.obj("args")!!.texts("names"))
    }

    @Test
    fun `rows keep their seats while he is still ticking`() {
        val now = list.after(Errand.Mark(Fate.BOUGHT, milk)).after(Errand.Want(listOf(Grocery(-1, "Tofu"))))
        val (top, low) = now.rows(list)
        assertEquals(listOf("Oat milk" to true, "Pears" to false, "Tofu" to false), top.map { it.item.name to it.on })
        assertEquals(listOf("Rye bread" to true), low.map { it.item.name to it.on })
        val (need, got) = now.rows()
        assertEquals(listOf("Pears", "Tofu") to listOf("Oat milk", "Rye bread"), need.map { it.item.name } to got.map { it.item.name })
    }
}
