package com.marcusrosado.diablo.core

import com.marcusrosado.diablo.core.room.*
import java.time.LocalDate
import java.time.LocalDateTime
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RoomTest {
    private fun json(text: String): JsonObject = parseJson(text)!!.obj!!
    private fun day(text: String) = LocalDate.parse(text)

    @Test
    fun `a day of food ends at four and a day of training at seven`() {
        val night = LocalDateTime.parse("2026-03-10T03:59")
        assertEquals(day("2026-03-09"), dayAt(MEAL_ROLL, night))
        assertEquals(day("2026-03-10"), dayAt(MEAL_ROLL, night.plusMinutes(1)))
        assertEquals(day("2026-03-09"), dayAt(TRAIN_ROLL, LocalDateTime.parse("2026-03-10T06:59")))
        assertEquals("Today", dayTitle(day("2026-03-10"), day("2026-03-10")))
        assertEquals("Mon 9 March", dayTitle(day("2026-03-09"), day("2026-03-12")))
    }

    @Test
    fun `an axis has round marks and reaches the highest value`() {
        for (max in listOf(1.0, 7.0, 23.0, 480.0, 2_640.0, 3_050.0)) {
            val s = scaleOf(max)
            assertTrue("$max under ${s.top}", s.top >= max)
            assertTrue("${s.marks}", s.marks.size in 2..4)
            assertTrue(scaleOf(max, whole = true).let { w -> w.top >= max && w.marks.all { it % 1.0 == 0.0 } })
        }
    }

    private val meals = """{"today":"2026-03-10","first":"2026-03-02","days":[
        {"day":"2026-03-08","state":"none","kcal":null,"entries":0,"burned":{"kcal":2300,"until":1,"state":"whole"}},
        {"day":"2026-03-09","state":"whole","kcal":2100,"entries":4,"nutrients":{"protein_g":130,"iron_mg":4},"have":{"protein_g":4,"iron_mg":2},"burned":{"kcal":2500,"until":1,"state":"whole"},"balance":-400},
        {"day":"2026-03-10","state":"running","kcal":600,"entries":1,"burned":{"kcal":900,"until":1,"state":"part"},"balance":-300},{"day":"bad"}],
        "goals":[{"key":"kcal","kind":"range","low":1800,"high":2200},{"key":"protein_g","kind":"floor","unit":"g","low":120}],
        "pace":{"days":1},"detail":{"day":"2026-03-10","meals":[{"id":2,"ts":20,"what":"Soup","kcal":350,"items":[]},{"id":1,"ts":10,"what":"Toast","kcal":250,"items":[{"name":"Toast","grams":60,"kcal":160}]},{"what":"no id"}]}}"""

    @Test
    fun `the food log keeps what is unknown unknown, and never a fixed calorie goal`() {
        val log = readMealLog(json(meals))!!
        assertEquals(3, log.days.size)
        assertNull(log.days[0].kcal)
        assertFalse(log.days[0].known)
        assertEquals(2300, log.days[0].burned!!.kcal)
        assertEquals(listOf("protein_g"), log.goals.map { it.key })
        assertNull(log.pace)
        assertEquals(listOf("Toast", "Soup"), log.meals.map { it.what })
        assertTrue(log.days[1].lacks("iron_mg"))
        assertFalse(log.days[1].lacks("protein_g"))
        assertNull(readMealLog(json("""{"days":[]}""")))
        assertNull(readMealLog(null))
    }

    @Test
    fun `only a finished day with a whole burn counts in the average`() {
        val log = readMealLog(json(meals))!!
        assertEquals(Average(1, 2100, 2500), averageOf(log.days))
        assertEquals(-400, averageOf(log.days)!!.balance)
        assertEquals(2400, usualBurn(log))
        assertNull(usualBurn(log.copy(days = log.days.drop(1))))
        assertNull(averageOf(log.days.filter { it.state != "whole" }))
        assertEquals(listOf(Side.DEFICIT, Side.EVEN, Side.EVEN, Side.SURPLUS), listOf(-50, -49, 49, 50).map(::sideOf))
    }

    @Test
    fun `a meal keeps every photo, and a hub that says nothing still offers photos`() {
        assertEquals(PhotoRule(true, 6), readMealLog(json(meals))!!.photos)
        assertEquals(PhotoRule(false, 10), readMealLog(json(meals.replaceFirst("{", """{"photos":{"on":false,"most":40},""")))!!.photos)
        assertEquals(PhotoRule(true, 3), readPhotoRule(json("""{"most":3}""")))
        assertEquals(PhotoRule(true, 1), readPhotoRule(json("""{"on":true,"most":0}""")))
        assertEquals(listOf("a", "b"), readMeal(json("""{"id":1,"ts":1,"photo":"a","photos":["a","b"]}"""))!!.photos)
        assertEquals(listOf("a"), readMeal(json("""{"id":1,"ts":1,"photo":"a"}"""))!!.photos)
        assertNull(readMeal(json("""{"id":1,"ts":1}"""))!!.photo)
        val rice = listOf(Edit("Rice", "100", null))
        val args = MealActs.items(rice, "Lunch", listOf("a", "b"), "meal-1").obj("args")!!
        assertEquals("a", args.text("photo"))
        assertEquals(listOf("a", "b"), args.texts("photos"))
        val bare = MealActs.items(rice, "Lunch", emptyList(), "meal-2").obj("args")!!
        assertNull(bare["photo"])
        assertNull(bare["photos"])
        val asked = photoAsk(listOf("a", "b"), "  half the rice ")
        assertEquals(listOf("a", "b"), asked.texts("files"))
        assertEquals("a", asked.text("file"))
        assertEquals("half the rice", asked.text("note"))
        assertNull(photoAsk(listOf("a"), " ")["note"])
    }

    @Test
    fun `the energy of a meal splits into macros that add up to it`() {
        val even = sharesOf(500, mapOf("protein_g" to 25.0, "carbs_g" to 55.0, "fat_g" to 20.0))
        assertEquals(500.0, even.sumOf { it.second }, 0.01)
        assertTrue(even.none { it.first == null })
        val loose = sharesOf(500, mapOf("protein_g" to 25.0))
        assertEquals(400.0, loose.single { it.first == null }.second, 0.01)
        val tight = sharesOf(100, mapOf("fat_g" to 20.0))
        assertEquals(100.0, tight.sumOf { it.second }, 0.01)
        assertEquals(listOf(null to 300.0), sharesOf(300, emptyMap()))
    }

    @Test
    fun `an aim is met, missed or passed by its own kind`() {
        val floor = Goal("protein_g", "floor", "g", 120.0, null, "")
        val ceiling = Goal("salt_g", "ceiling", "g", null, 6.0, "")
        assertTrue(reachOf(floor, 130.0, running = true).met)
        assertFalse(reachOf(floor, 90.0, running = false).met)
        assertFalse(reachOf(ceiling, 3.0, running = true).met)
        assertTrue(reachOf(ceiling, 3.0, running = false).met)
        assertTrue(reachOf(ceiling, 7.0, running = false).over)
    }

    @Test
    fun `a new weight scales what was known, and a new name forgets it`() {
        val toast = readFood(json("""{"name":"Toast","grams":60,"kcal":160,"n":{"carbs_g":30}}"""))!!
        val more = foodOf(editOf(toast).copy(grams = "90"))
        assertEquals(240.0, more.kcal!!, 0.0)
        assertEquals(45.0, more.n["carbs_g"]!!, 0.0)
        assertNull(foodOf(editOf(toast).copy(name = "Soup")).kcal)
        assertEquals(1, itemsOf(listOf(editOf(toast), Edit(" ", "", null))).size)
    }

    private fun move(id: String, sets: String, kg: String = "[]", kinds: String = "[]", group: String = "push") = """{"id":"$id","name":"$id","group":"$group","timed":false,"sets":$sets,"kg":$kg,"kinds":$kinds}"""
    private val training = """{"today":"2026-03-18","first":"2026-02-25","days":[
        {"day":"2026-02-25","moves":[${move("dips", "[5,4]")}]},
        {"day":"2026-03-04","moves":[${move("dips", "[6,6,5]", "[null,5,null]", """[null,"total",null]""")},${move("plank", "[30,0]", group = "core")}],"trainings":[{"what":"run","minutes":30},{"what":"x","minutes":0}]},
        {"day":"2026-03-12","moves":[${move("odd", "[3]", group = "unheard")}]}]}"""

    @Test
    fun `sets are counted by group and weeks run Monday to Sunday`() {
        val log = readTrainLog(json(training))!!
        assertEquals(mapOf(Group.PUSH to 5, Group.CORE to 1, Group.OTHER to 1), setsBy(log.days))
        assertEquals(1, log.days[1].trainings.size)
        val weeks = weeksOf(log, 5)
        assertEquals(listOf("2026-02-16", "2026-02-23", "2026-03-02", "2026-03-09", "2026-03-16").map(::day), weeks.map { it.monday })
        assertEquals(listOf(null, 2, 4, 1, 0), weeks.map { it.counts?.values?.sum() })
        assertNull(readTrainLog(json("""{"today":"x"}""")))
    }

    @Test
    fun `the best set of a day carries its own weight`() {
        val log = readTrainLog(json(training))!!
        assertEquals(listOf(Best(day("2026-02-25"), 5, 9, null, ""), Best(day("2026-03-04"), 6, 17, 5.0, "total")), progressOf(log.days, "dips"))
        assertTrue(progressOf(log.days, "squats").isEmpty())
        fun best(sets: String, kg: String, kinds: String) = progressOf(readTrainLog(json("""{"today":"2026-03-18","days":[{"day":"2026-03-01","moves":[${move("a", sets, kg, kinds)}]}]}"""))!!.days, "a").single()
        assertEquals(12 to null, best("[12,5]", "[null,20]", """[null,"added"]""").let { it.best to it.kg })
        assertEquals(6 to null, best("[10,6]", "[25,null]", """["assisted",null]""").let { it.best to it.kg })
        assertEquals(15.0, best("[8,8]", "[30,15]", """["assisted","assisted"]""").kg!!, 0.0)
        assertEquals("dips", practised(log.days).first().id)
    }

    @Test
    fun `the next sets follow the last ones and how they felt`() {
        fun last(effort: String) = listOf(Done("1", "dips", "Dips", false, listOf(8, 6), 5.0, "added", "", effort, false, ""))
        assertEquals(Suggested(2, 9, 5.0, "added"), suggest(last("easy"), false))
        assertEquals(Suggested(2, 6, 5.0, "added"), suggest(last("hard"), false))
        assertEquals(Suggested(2, 8, 5.0, "added"), suggest(last(""), false))
        assertEquals(Suggested(3, 30, null, ""), suggest(null, true))
    }

    @Test
    fun `an exercise is found by its other names`() {
        val library = parseJson(javaClass.getResource("/exercises.json")!!.readText()).objects.map { Exercise(it.text("id"), it.text("name"), Group.of(it.text("group")), it.flag("timed"), it.texts("aliases"), it.text("point")) }
        assertEquals("push-ups", searchExercises(library, "pushup").first().id)
        assertEquals("push-ups", searchExercises(library, "press-ups").first().id)
        assertTrue(searchExercises(library, "zzzz").isEmpty())
        assertTrue(searchExercises(library, " ").isEmpty())
    }

    @Test
    fun `one set and several sets are told apart`() {
        val dips = Exercise("dips", "Dips", Group.PUSH, false, emptyList(), "")
        val one = setsAct(dips, listOf(8), null, "", null)
        assertEquals("set", one.text("action"))
        assertNull(one.obj("args")!!["weight_kg"])
        val three = setsAct(dips, listOf(8, 8, 7), 5.0, "", "easy").obj("args")!!
        assertEquals(listOf(8.0, 8.0, 7.0), three["reps"].list.map { it.number })
        assertEquals("total", three.text("weight_kind"))
    }

    @Test
    fun `a spoken answer is sent on the words that mean so and no others`() {
        for (case in parseJson(javaClass.getResource("/confirm-cases.json")!!.readText()).list) {
            val (said, left, _) = case.list
            assertEquals(said.text, left.text, confirmed(said.text!!))
        }
    }

    @Test
    fun `a line to say never carries its word while it is open`() {
        val open = readCoach(json("""{"on":true,"session":{"status":"asking","size":4,"results":["right","hint","help"],"item":{"id":"a","kind":"say","line":"水","meaning":"water","reading":"mizu","word":"水","colour":"yellow","pitch":[{"moras":[["み",0]]}]},"lines":[{"role":"user","text":"weather","verdict":"right","client_id":"c1"},{"role":"diablo","text":"Just so."},{"role":"diablo","text":"Next."}]}}"""))!!.round!!
        assertEquals("water", open.open!!.big)
        assertEquals("", open.open!!.word)
        assertEquals("", open.open!!.reading)
        assertNull(open.open!!.pitch)
        assertEquals(listOf(Pip.RIGHT, Pip.HELP, Pip.NOW, Pip.LATER), pipsOf(open))
        assertEquals(listOf(Exchange("c1", "weather", Pip.RIGHT, "Just so. Next.", null)), exchangesOf(open.lines))
        assertNull(readCoach(json("""{"session":{}}""")))
        assertNull(readCoach(json("""{"on":true,"session":{"status":"asking","item":{"kind":"else"}}}"""))!!.round!!.open)
    }

    @Test
    fun `a colour lands on its own letters and a reading takes the first colour under it`() {
        val paint = paintOf(parseJson("""{"ruby":[["水飲","みずの"],["茶","ちゃ"]],"marks":[[1,2,"red"],[3,5,"green"],[5,7,"new"],[7,7,"red"],[0,1,"blue"],["0",1,"red"]]}"""))!!
        assertEquals(listOf(Mark(1, 2, Shade.RED), Mark(3, 5, Shade.GREEN), Mark(5, 7, Shade.NEW)), paint.marks)
        assertEquals(listOf(Over(1, 3, "みずの", Shade.RED), Over(6, 7, "ちゃ", Shade.NEW)), paint.over("、水飲んだお茶"))
        assertEquals(listOf(null, Shade.RED, null, Shade.GREEN), (0..3).map { paint.shade(it, it + 1) })
        assertEquals(listOf(Over(0, 1, "ちゃ", null)), Paint(listOf(Ruby("茶", "ちゃ")), emptyList()).over("茶"))
        assertNull(paintOf(parseJson("null")))
    }

    @Test
    fun `the word just answered brings its lesson and an older hub brings none`() {
        val was = readCoach(json("""{"on":true,"session":{"status":"asking","item":{"id":"b","kind":"mean","line":"茶","paint":{"ruby":[["茶","ちゃ"]],"marks":[]}},"was":{"line":"水","meaning":"water","paint":{"ruby":[["水","みず"]],"marks":[[0,1,"red"]]},"card":{"word":"水","reading":"みず","meaning":"water","colour":"red","new":true,"pitch":null,"audio":"/a","slow":"/b","tip":"水 is me zoo.","tip_paint":{"ruby":[["水","みず"]],"marks":[[0,1,"red"]]},"examples":[{"sentence":"水をください","meaning":"water, please","paint":null,"audio":"/c","slow":""},{"sentence":""}]}}}}"""))!!.round!!
        assertEquals(Paint(listOf(Ruby("茶", "ちゃ")), emptyList()), was.open!!.paint)
        assertEquals(Mark(0, 1, Shade.RED), was.was!!.paint!!.marks.single())
        assertEquals(Taught("水", "みず", "water", Shade.RED, true, null, null, "水 is me zoo.", Paint(listOf(Ruby("水", "みず")), listOf(Mark(0, 1, Shade.RED))), Examples(listOf(Example("水をください", "water, please", null, "/c", "")), "/a", "/b")), was.was!!.card)
        val old = readCoach(json("""{"on":true,"session":{"status":"asking","was":{"line":"水","meaning":"water","right":true}}}"""))!!.round!!.was
        assertEquals(Was("水", "water", true, null, null), old)
    }

    @Test
    fun `nothing the hub left out of an open question is filled in`() {
        fun open(kind: String) = readCoach(json("""{"on":true,"session":{"status":"asking","item":{"id":"a","kind":"$kind","line":"水","meaning":"","paint":{"ruby":[["水","みず"]],"marks":[[0,1,"new"]]}}}}"""))!!.round!!
        assertNull(open("say").open)
        assertEquals("", open("mean").open!!.small)
        val say = readCoach(json("""{"on":true,"session":{"status":"asking","item":{"id":"a","kind":"say","line":"水","meaning":"water","paint":{"ruby":[["水","みず"]],"marks":[]}}}}"""))!!.round!!
        assertNull(say.open!!.paint)
        assertNull(say.was)
        assertEquals(listOf(""), readExamples(json("""{"word":"水","examples":[{"sentence":"水です","meaning":""}]}""")).all.map { it.meaning })
        assertEquals(Examples(emptyList(), "", ""), readExamples(json("""{"detail":"Not Found"}""")))
    }

    @Test
    fun `colours follow their words when two lines are read as one`() {
        val lines = listOf(
            Spoken(true, "みず", "right", "c1", null, Paint(emptyList(), listOf(Mark(0, 2, Shade.GREEN)))), Spoken(false, "Just so.", "", null, null),
            Spoken(false, "水 is water.", "", null, null, Paint(listOf(Ruby("水", "みず")), listOf(Mark(0, 1, Shade.GREEN)))), Spoken(false, "お茶?", "", null, null, Paint(listOf(Ruby("茶", "ちゃ")), listOf(Mark(0, 2, Shade.NEW)))),
        )
        val one = exchangesOf(lines).single()
        assertEquals("Just so. 水 is water. お茶?", one.his)
        assertEquals(listOf("水" to Shade.GREEN, "お茶" to Shade.NEW), one.hisPaint!!.marks.map { one.his.substring(it.at, it.end) to it.shade })
        assertEquals(listOf("水" to "みず", "茶" to "ちゃ"), one.hisPaint!!.over(one.his).map { one.his.substring(it.at, it.end) to it.reading })
        assertEquals(Mark(0, 2, Shade.GREEN), one.minePaint!!.marks.single())
        assertNull(exchangesOf(lines.take(2)).single().hisPaint)
    }

    @Test
    fun `words come by colour and readings sit over their own kanji`() {
        val words = readWordList(json("""{"green_days":3,"words":{"yellow":[{"word":"水を飲む","ruby":[["水","みず"],["飲","の"]],"meaning":"drink water","days":2}]},"said":{"水":{"last":"off","problem":"flat"},"駅":{"last":"right"}}}"""))!!
        assertEquals(1, words.of(Shade.YELLOW).size)
        assertTrue(words.of(Shade.GREEN).isEmpty())
        assertEquals(mapOf("水" to "flat"), words.off)
        assertEquals(listOf("水" to "みず", "を" to null, "飲" to "の", "む" to null), spelled("水を飲む", words.words[0].ruby))
        assertNull(readWordList(json("""{"on":true}""")))
    }

    private val skyr = Product(1, "5700000000011", "Vanilla skyr", "Example Dairy", "g", Size(150.0, "g"), Size(450.0, "g"), 63.0, mapOf("protein_g" to 10.6, "salt_g" to 0.0), listOf("serving", "g", "pack"), emptyList())
    private val bar = Product(2, null, "Oat bar", "", "serving", Size(40.0, "g"), null, 180.0, emptyMap(), listOf("serving", "g"), emptyList())

    @Test
    fun `an amount scales from a hundred, a serving or a pack`() {
        assertEquals(Eaten(95.0, mapOf("protein_g" to 15.9, "salt_g" to 0.0), Size(150.0, "g")), eaten(skyr, "1", "serving"))
        assertEquals(126.0, eaten(skyr, "200", "g")!!.kcal!!, 0.0)
        assertEquals(Size(225.0, "g"), eaten(skyr, "0,5", "pack")!!.size)
        assertEquals(360.0, eaten(bar, "2", "serving")!!.kcal!!, 0.0)
        assertEquals(90.0, eaten(bar, "20", "g")!!.kcal!!, 0.0)
        assertNull(eaten(bar.copy(serving = null), "20", "g"))
        assertNull(eaten(skyr, "100", "ml"))
        for (bad in listOf("", "0", "abc", "1.2.3", "9000")) assertNull(bad, eaten(skyr, bad, "g"))
        assertNull(eaten(skyr, "51", "serving"))
        assertNull(eaten(skyr.copy(kcal = null), "100", "g")!!.kcal)
        assertEquals(listOf("1", "150", "100"), listOf(startAmount(skyr, "serving"), startAmount(skyr, "g"), startAmount(skyr.copy(serving = null), "g")))
    }

    @Test
    fun `numbers take a comma or a point`() {
        assertEquals(listOf(0.5, 12.0, 0.5, 0.0, null, null, null), listOf("0,5", "12.", ".5", "0", "", "1,2,3", "-1").map(::typed))
    }

    @Test
    fun `a scan finds a product or says why not`() {
        assertEquals("missing", (readScan(json("""{"state":"missing","code":"5700000000028","own":false}""")) as Scanned.Trouble).why)
        assertEquals("own", (readScan(json("""{"state":"missing","code":"2412345001501","own":true}""")) as Scanned.Trouble).why)
        assertNull((readScan(json("""{"state":"no_code"}""")) as Scanned.Trouble).code)
        assertNull(readScan(json("""{"state":"else"}""")))
        assertTrue(scansOn(json("""{"components":[{"id":"products","on":true}]}""")))
        assertFalse(scansOn(json("""{"components":[]}""")))
    }

    @Test
    fun `the same package has to leave the picture before it counts again`() {
        val gate = Gate()
        assertEquals(listOf(true, false, false), listOf(0L, 100L, 200L).map { gate.take("A", it) })
        assertFalse(gate.take("B", 300))
        gate.open(10_000)
        assertFalse(gate.take("A", 10_100))
        assertFalse(gate.take("A", 12_000))
        assertFalse(gate.take("A", 14_000))
        assertTrue(gate.take("B", 14_100))
    }

    private fun label(name: String = "", belongs: String = "ask") = readLabel(json("""{"state":"label","belongs":"$belongs","choices":[{"id":1,"name":"Vanilla skyr","brand":"Example Dairy"},{"id":"x"}],
        "draft":{"name":"$name","brand":"","basis":"g","values":{"kcal":402,"fat_g":9.4},"doubts":["fat_g"],"photo":"file-1"}}"""))!!

    @Test
    fun `a label asks whose it is only when the hub cannot tell`() {
        assertEquals(listOf(Owner(1, "Vanilla skyr", "Example Dairy")), label().owners)
        assertNull(label(belongs = "scan").owners)
        assertEquals("5700000000011", codeOn(json("""{"state":"code","code":"5700000000011"}""")))
        assertEquals(2L, labelFrom(label(), bar).id)
        val other = labelFrom(label("Rye crackers", "name"), bar)
        assertNull(other.id)
        assertEquals(listOf(2L), other.owners!!.map { it.id })
        assertEquals(listOf(2L, 1L), labelFrom(label("Vanilla skyr"), bar).owners!!.map { it.id })
        val renamed = renamed(label().copy(id = 1, brand = "Example Dairy"), "Rye crackers")
        assertNull(renamed.id)
        assertEquals("", renamed.brand)
    }

    @Test
    fun `a label is kept with a name, a number and nothing that is no number`() {
        val d = label("Rye crackers")
        assertTrue(d.ready)
        assertFalse(label().ready)
        assertFalse(d.copy(values = d.values + ("fat_g" to "1.2.3")).ready)
        assertFalse(blankDraft("5700000000028").copy(name = "Rye crackers").ready)
        assertEquals(setOf("kcal", "fat_g"), bodyOf(d).obj("values")!!.keys)
        val faint = skyr.copy(n = mapOf("salt_g" to 0.04, "protein_g" to 10.6))
        assertEquals(0.04, bodyOf(draftOf(faint)).obj("values")!!.number("salt_g")!!, 0.0)
        assertEquals("10.6", draftOf(faint).values["protein_g"])
        assertEquals(0.0, bodyOf(d.copy(values = d.values + ("salt_g" to "0,0"))).obj("values")!!.number("salt_g")!!, 0.0)
    }
}
