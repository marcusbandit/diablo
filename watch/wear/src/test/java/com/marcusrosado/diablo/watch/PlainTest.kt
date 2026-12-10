package com.marcusrosado.diablo.watch

import org.junit.Assert.assertEquals
import org.junit.Test

class PlainTest {
    @Test
    fun markdownBecomesPlainLines() {
        val md = "## Today\n\n- **Gym** at 6\n- see [the plan](http://example.com)\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```\ncode\n```"
        assertEquals("Today\n\n• Gym at 6\n• see the plan\n\n[table]\n\n[code]", Plain.of(md))
    }

    @Test
    fun underscoresInsideWordsStay() {
        assertEquals("open snake_case_name.py now", Plain.of("open snake_case_name.py _now_"))
    }
}
