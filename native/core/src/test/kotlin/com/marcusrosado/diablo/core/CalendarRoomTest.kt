package com.marcusrosado.diablo.core

import com.marcusrosado.diablo.core.room.*
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.YearMonth
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CalendarRoomTest {
    private fun json(text: String): JsonObject = parseJson(text)!!.obj!!
    private fun day(text: String) = LocalDate.parse(text)

    private val agenda = json("""{"today":"2026-03-10","entries":[
        {"kind":"event","title":"Swim","day":"2026-03-12","until":"","at":"17:00","end":"18:00","source":"Home","color":"#7986CB","note":"","unconfirmed":false},
        {"kind":"exam","title":"Example exam","day":"2026-03-12","until":"","at":"","end":"","source":"","color":"red","note":"Room 1","unconfirmed":true},
        {"kind":"event","title":"Fair","day":"2026-03-07","until":"2026-03-17","at":"","end":"","source":"Home"},
        {"kind":"event","title":"","day":"2026-03-12"},{"kind":"event","title":"No day","day":"soon"}]}""")

    private val panel = json("""{"section":"calendar","objects":[{"kind":"list"},{"kind":"calendar","today":"2026-03-10","entries":[
        {"id":1,"kind":"exam","title":"Example exam","day":"2026-03-12","until":"","at":""},
        {"id":2,"kind":"exam","title":"Old exam","day":"2026-01-08","until":"","at":"09:00"},
        {"id":3,"kind":"deadline","title":"Far deadline","day":"2026-08-20","until":"","at":""},
        {"id":-1,"kind":"event","title":"Far swim","day":"2026-08-21","until":"","at":"","source":"Home"}],
        "study":{"plans":[
          {"id":1,"name":"Plan","real":true,"degree":"Example","totals":{"total":60,"passed":12.5,"enrolled":10,"planned":5,"unplaced":5,"optional":0,"short":32.5},
           "terms":[{"key":"2025-autumn","name":"Autumn 2025","now":false,"ects":12.5,"courses":[{"key":"a","name":"A","ects":12.5,"state":"passed","grade":"7"}]},
                    {"key":"2026-spring","name":"Spring 2026","now":true,"ects":15,"courses":[{"key":"b","name":"B","ects":10,"state":"enrolled","tries":[{"grade":"00"}]},{"key":"c","name":"C","ects":5,"state":"planned"},{"name":"no key"}]}],
           "loose":[],"owed":[{"key":"d","name":"D","ects":5,"state":"other"}],"optional":[]},
          {"id":2,"name":"What if","real":false,"totals":{"total":60,"passed":12.5}},
          {"id":3,"name":"Empty","real":false,"totals":{}}]}}]}""")

    private val dates = readDates(agenda, panel, day("2026-03-10"))!!

    @Test
    fun `the agenda is joined by what the hub keeps outside its days`() {
        assertEquals(listOf("Old exam", "Fair", "Example exam", "Swim", "Far deadline"), dates.entries.map { it.title })
        assertEquals(0x7986CBL, dates.entries[3].color)
        assertNull(dates.entries[2].color)
        assertTrue(dates.entries[2].unconfirmed)
        assertEquals(YearMonth.of(2026, 1) to YearMonth.of(2026, 8), dates.first to dates.last)
    }

    @Test
    fun `without the agenda the panel stands in, and without both there is no calendar`() {
        val own = readDates(null, panel, day("2026-03-11"))!!
        assertEquals(listOf("Old exam", "Example exam", "Far deadline", "Far swim"), own.entries.map { it.title })
        assertEquals(day("2026-03-11"), own.today)
        assertTrue(readDates(agenda, null, day("2026-03-10"))!!.plans.isEmpty())
        assertNull(readDates(null, json("""{"section":"calendar","objects":[]}"""), day("2026-03-10")))
        assertNull(readDates(null, null, day("2026-03-10")))
    }

    @Test
    fun `it knows how far ahead was asked`() {
        assertEquals(day("2026-05-10"), dates.seen)
        assertEquals(day("2026-03-16"), readDates(null, panel, day("2026-03-11"))!!.seen)
    }

    @Test
    fun `an empty real plan does not hide a filled what-if`() {
        fun plans(vararg totals: Int) = json("""{"objects":[{"kind":"calendar","today":"2026-03-10","entries":[],"study":{"plans":[${totals.withIndex().joinToString { (i, n) -> """{"id":$i,"name":"$i","real":${i == 0},"totals":{"total":$n}}""" }}]}}]}""")
        assertEquals(listOf(0L, 1L), readDates(null, plans(0, 60), day("2026-03-10"))!!.plans.map { it.id })
        assertTrue(readDates(null, plans(0, 0), day("2026-03-10"))!!.plans.isEmpty())
    }

    @Test
    fun `a night out is over once its end has passed`() {
        val night = json("""{"today":"2026-03-10","entries":[{"kind":"event","title":"Party","day":"2026-03-09","until":"2026-03-10","at":"22:00","end":"02:00"}]}""")
        val party = readDates(night, null, day("2026-03-10"))!!.entries.single()
        assertEquals(listOf(false, false, true), listOf("2026-03-09T23:00", "2026-03-10T01:00", "2026-03-10T12:00").map { party.over(java.time.LocalDateTime.parse(it)) })
    }

    @Test
    fun `this month runs from today, another month is whole`() {
        assertEquals(listOf(day("2026-03-10") to listOf("Fair"), day("2026-03-12") to listOf("Example exam", "Swim")), agendaFor(dates, YearMonth.of(2026, 3)).map { (d, e) -> d to e.map { it.title } })
        assertEquals(listOf(day("2026-01-08")), agendaFor(dates, YearMonth.of(2026, 1)).map { it.first })
        assertTrue(agendaFor(dates, YearMonth.of(2026, 5)).isEmpty())
        assertEquals(listOf(day("2026-08-20")), agendaFor(dates.copy(today = day("2026-04-01")), YearMonth.of(2026, 4)).map { it.first })
    }

    @Test
    fun `a month is whole weeks from Monday, and days in a row are one span`() {
        val weeks = monthWeeks(YearMonth.of(2026, 3), dates.entries)
        assertEquals(6, weeks.size)
        assertEquals(day("2026-02-23") to day("2026-04-05"), weeks.first().days.first() to weeks.last().days.last())
        assertEquals(listOf(null, Triple(5, 6, true to false), Triple(0, 6, false to false), Triple(0, 1, false to true), null, null), weeks.map { w -> w.spans.firstOrNull()?.let { Triple(it.from, it.to, it.starts to it.ends) } })
        assertEquals(listOf("exam", "event"), weeks[2].marks[3])
    }

    @Test
    fun `spans side by side take their own lane, and one too many becomes a mark`() {
        fun long(from: String, to: String) = Dated("event", "$from $to", day(from), day(to), null, null, "", null, "", false)
        val week = monthWeeks(YearMonth.of(2026, 3), listOf(long("2026-03-09", "2026-03-11"), long("2026-03-10", "2026-03-12"), long("2026-03-11", "2026-03-12"), long("2026-03-12", "2026-03-13")))[2]
        assertEquals(listOf(0, 1, 0), week.spans.map { it.lane })
        assertEquals(2, week.lanes)
        assertEquals(listOf(2, 3), week.marks.indices.filter { week.marks[it].isNotEmpty() })
    }

    @Test
    fun `what has ended today is over`() {
        val swim = dates.entries.first { it.title == "Swim" }
        assertFalse(swim.over(LocalDateTime.parse("2026-03-12T17:30")))
        assertTrue(swim.over(LocalDateTime.parse("2026-03-12T18:01")))
        assertFalse(swim.copy(end = swim.at!!.minusHours(16)).over(LocalDateTime.parse("2026-03-12T23:00")))
        assertFalse(dates.entries.first { it.title == "Example exam" }.over(LocalDateTime.parse("2026-03-12T23:00")))
    }

    @Test
    fun `the plan shows the running term and what it lacks`() {
        assertEquals(listOf(1L, 2L, 3L), dates.plans.map { it.id })
        val plan = dates.plan(9)!!
        assertTrue(plan.real)
        assertEquals("Spr 26", plan.running!!.short)
        assertEquals(listOf(10.0, 5.0), listOf(Stand.ENROLLED, Stand.PLANNED).map(plan.running!!::of))
        assertEquals(listOf("B", "C"), plan.running!!.courses.map { it.name })
        assertTrue(plan.running!!.courses[0].retake)
        assertEquals(Stand.UNPLACED, plan.owed[0].stand)
        assertEquals(32.5, plan.credits.missing, 0.0)
    }
}
