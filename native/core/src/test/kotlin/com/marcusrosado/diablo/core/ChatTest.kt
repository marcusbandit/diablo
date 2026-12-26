package com.marcusrosado.diablo.core

import com.marcusrosado.diablo.core.chat.Md
import com.marcusrosado.diablo.core.chat.Sender
import com.marcusrosado.diablo.core.chat.Span
import com.marcusrosado.diablo.core.chat.answerText
import com.marcusrosado.diablo.core.chat.arrange
import com.marcusrosado.diablo.core.chat.asked
import com.marcusrosado.diablo.core.chat.collect
import com.marcusrosado.diablo.core.chat.countdown
import com.marcusrosado.diablo.core.chat.elapsed
import com.marcusrosado.diablo.core.chat.firstUnread
import com.marcusrosado.diablo.core.chat.inline
import com.marcusrosado.diablo.core.chat.linkTo
import com.marcusrosado.diablo.core.chat.liveLine
import com.marcusrosado.diablo.core.chat.parse
import com.marcusrosado.diablo.core.chat.plain
import com.marcusrosado.diablo.core.chat.receiptFor
import com.marcusrosado.diablo.core.chat.settledLine
import com.marcusrosado.diablo.core.chat.steady
import com.marcusrosado.diablo.core.chat.stepWords
import com.marcusrosado.diablo.core.chat.toggle
import com.marcusrosado.diablo.core.engine.Arrival
import com.marcusrosado.diablo.core.engine.From
import com.marcusrosado.diablo.core.engine.Shown
import com.marcusrosado.diablo.core.engine.ShownState
import com.marcusrosado.diablo.core.engine.Turn
import com.marcusrosado.diablo.core.engine.Verdict
import com.marcusrosado.diablo.core.engine.arrived
import com.marcusrosado.diablo.core.engine.elsewhere
import com.marcusrosado.diablo.core.engine.readPairing
import com.marcusrosado.diablo.core.engine.seenTo
import com.marcusrosado.diablo.core.engine.startAt
import com.marcusrosado.diablo.core.engine.verdict
import com.marcusrosado.diablo.core.hub.BusyTurn
import com.marcusrosado.diablo.core.hub.Need
import com.marcusrosado.diablo.core.hub.Question
import com.marcusrosado.diablo.core.hub.Task
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ChatTest {
    private val noon = 1_800_014_400.0

    private fun line(id: Long, role: String, ts: Double, state: ShownState = ShownState.SENT) = Shown("m$id", id, role, "line $id", ts, state = state)

    @Test
    fun groupsRunsOfOneSenderWithinSevenMinutes() {
        val rows = arrange(listOf(line(1, "assistant", noon), line(2, "assistant", noon + 60), line(3, "assistant", noon + 480), line(4, "user", noon + 490)))
        assertEquals(listOf(true, false, true, true), rows.map { it.head })
        assertEquals(listOf(false, true, true, true), rows.map { it.last })
        assertEquals(Sender.YOU, rows.last().sender)
        assertEquals(listOf(noon, null, null, null), rows.map { it.day })
    }

    @Test
    fun findsTheFirstUnreadReply() {
        val lines = listOf(line(1, "assistant", noon), line(2, "user", noon), line(3, "assistant", noon))
        assertEquals(2, firstUnread(lines, 2))
        assertNull(firstUnread(lines, 4))
        assertTrue(arrange(lines, 2)[2].unread)
    }

    @Test
    fun saysWhatHeDoes() {
        assertEquals("Checking mail · 40 s", liveLine(listOf(BusyTurn("main", 100.0, "checking mail", "")), emptyMap(), 140.0))
        assertEquals("Reading files · 2 min", liveLine(emptyList(), mapOf("diablo" to Turn("doing", "Read: notes.md", "", 0.0)), 120.0, "diablo"))
        assertNull(liveLine(emptyList(), emptyMap(), 0.0))
        assertEquals("on example-host", stepWords("Bash: ssh -p 22 alex@example-host uptime"))
        assertEquals("launching on example-host", stepWords("delegate_task on example-host: build"))
    }

    @Test
    fun receiptSitsUnderALineSentIntoARunningTurn() {
        val lines = listOf(line(1, "user", 10.0), line(2, "user", 20.0))
        assertEquals("m2", receiptFor(lines, 10.0))
        assertNull(receiptFor(lines, 20.0))
        assertNull(receiptFor(lines + line(3, "assistant", 30.0), 10.0))
    }

    @Test
    fun tellsTime() {
        assertEquals(listOf("", "40 s", "4 min", "2 h"), listOf(0.4, 40.0, 250.0, 7300.0).map(::elapsed))
        assertEquals(listOf("40 s", "12 min", "5 h 12 min", "2 d 4 h"), listOf(40.0, 725.0, 18720.0, 187200.0).map { countdown(it, 0.0) })
    }

    @Test
    fun readsMarkdown() {
        val md = parse("# Plan\n\nDo **this** and `that`\n\n- one\n  - [x] two\n3. three\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```kt\nval x = 1\n```\n> said\n\n---")
        assertEquals(Md.Heading(1, listOf(Span("Plan"))), md[0])
        assertEquals(listOf(Span("Do "), Span("this", bold = true), Span(" and "), Span("that", code = true)), (md[1] as Md.Paragraph).spans)
        assertEquals(1, (md[3] as Md.Item).depth)
        assertEquals(true, (md[3] as Md.Item).checked)
        assertEquals(3, (md[4] as Md.Item).n)
        assertEquals(1, (md[5] as Md.Table).rows.size)
        assertEquals(Md.Code("kt", "val x = 1"), md[6])
        assertTrue((md[7] as Md.Paragraph).quote)
        assertEquals(Md.Rule, md[8])
    }

    @Test
    fun readsInlineMarks() {
        assertEquals(listOf(Span("site", link = "https://example.com/a")), inline("[site](https://example.com/a)"))
        assertEquals(listOf(Span("https://example.com", link = "https://example.com"), Span(".")), inline("https://example.com."))
        assertEquals(listOf(Span("snake_case_name")), inline("snake_case_name"))
        assertEquals(listOf(Span("2 * 3 * 4")), inline("2 * 3 * 4"))
        assertEquals("Plan\nbold words", plain("# Plan\n\n**bold** words"))
    }

    @Test
    fun halfWrittenMarkdownStaysCalm() {
        assertEquals("A **bold**", steady("A **bold"))
        assertEquals("Run `ls`", steady("Run `ls"))
        assertEquals("See site", steady("See [site](https://exa"))
    }

    @Test
    fun collectsWhatNeedsYou() {
        val q = Question(jsonOf("id" to "q", "question" to "Rice?", "options" to listOf(jsonOf("label" to "Yes"), jsonOf("label" to "No")), "recommended" to 0, "created" to 5))
        val t = Task(jsonOf("id" to "t", "title" to "Build", "state" to "waiting", "ask" to jsonOf("id" to "r", "question" to "Ship?"), "updated_at" to 9))
        val needs = listOf(Need(jsonOf("id" to "q", "kind" to "question")), Need(jsonOf("id" to "t", "kind" to "task")))
        assertEquals(listOf("t:t:r", "q:q"), collect(needs, listOf(q), listOf(t), emptySet()).map { it.key })
        assertEquals(listOf("q:q"), collect(null, listOf(q), listOf(t), setOf("t:t:r")).map { it.key })
        assertEquals(0, asked(q).recommended)
        assertEquals("Yes. and quickly", answerText(asked(q), listOf(0), " and quickly "))
        assertEquals(listOf(0, 2), toggle(listOf(2), 0, multi = true))
        assertEquals("You said Yes", settledLine(Question(jsonOf("id" to "q", "state" to "answered", "answer" to jsonOf("labels" to listOf("Yes"))))))
    }

    @Test
    fun approvalWithABodyOpensItsPage() {
        val q = Question(jsonOf("id" to "m", "question" to "Send it?", "paired" to true, "options" to listOf(jsonOf("label" to "Send")), "approval" to jsonOf("body" to "Hello Alex", "fields" to emptyList<Any>())))
        assertFalse(asked(q).simple)
    }

    @Test
    fun readsPairingCodes() {
        assertEquals("ABCD-EFGH", readPairing("abcd efgh")?.code)
        assertNull(readPairing("abcd"))
        val link = readPairing("diablo-native://pair?host=http%3A%2F%2F198.51.100.7%3A8765&code=ABCD-EFGH")
        assertEquals("http://198.51.100.7:8765", link?.host)
        assertNull(readPairing("other://pair?code=ABCD-EFGH"))
        assertNull(readPairing("diablo://pair?host=notaurl&code=ABCD-EFGH"))
        assertNull(readPairing("diablo://pair?host=http://hub:99999&code=ABCD-EFGH"))
        assertNull(readPairing("http://hub:abc/pair?code=ABCD-EFGH"))
        assertEquals("http://198.51.100.7:8765", readPairing("http://198.51.100.7:8765/pair?code=ABCD-EFGH")?.host)
    }

    @Test
    fun knowsWhichAnswersAreWorthAnotherTry() {
        assertEquals(Verdict.WAIT, verdict(0))
        assertEquals(Verdict.WAIT, verdict(502, "bad gateway"))
        assertEquals(Verdict.FAIL, verdict(502, "the agent failed: x"))
        assertEquals(Verdict.UNPAIRED, verdict(401))
        assertEquals(Verdict.FAIL, verdict(422))
    }

    @Test
    fun marksMoveWithReadingAndOtherDevices() {
        val m = arrived(startAt(5), listOf(Arrival(6, From.THEIRS, seen = false, open = false), Arrival(8, From.THEIRS, seen = false, open = false)))
        assertEquals(6L, m.line)
        assertTrue(m.waiting)
        assertEquals(8L, elsewhere(m, 6, listOf(6, 8)).line)
        assertFalse(seenTo(m, 8).waiting)
    }

    @Test
    fun aReplyQuotesPlainWords() {
        assertEquals("line 3", linkTo(line(3, "assistant", noon))?.excerpt)
        assertNull(linkTo(Shown("o1", null, "user", "x", noon)))
    }
}
