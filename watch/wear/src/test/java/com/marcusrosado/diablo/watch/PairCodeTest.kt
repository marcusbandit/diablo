package com.marcusrosado.diablo.watch

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PairCodeTest {
    @Test
    fun typedCodes() {
        assertEquals("ABCD-EFGH", PairCode.normalize("abcd efgh"))
        assertEquals("ABCD-EFGH", PairCode.parse("ABCD-EFGH")?.code)
        assertNull(PairCode.parse("ABC"))
    }

    @Test
    fun spokenCodes() {
        assertEquals("AB4D-EF5H", PairCode.parse("A B four D dash E F five H")?.code)
    }

    @Test
    fun links() {
        val link = PairCode.parse("diablo://pair?host=http%3A%2F%2F100.64.0.1%3A8755&code=abcd-efgh")
        assertEquals("http://100.64.0.1:8755", link?.host)
        assertEquals("ABCD-EFGH", link?.code)
        val page = PairCode.parse("http://hub.example.com:8755/app/pair.html?code=ABCDEFGH")
        assertEquals("http://hub.example.com:8755", page?.host)
        assertNull(PairCode.parse("diablo://pair?host=javascript:x&code=ABCDEFGH"))
    }

    @Test
    fun hubsAHubNames() {
        assertEquals(
            listOf("http://100.64.0.1:8755", "https://hub.example.com"),
            PairCode.hubs(listOf("http://100.64.0.1:8755/", "http://100.64.0.1:8755", "javascript:x", null, "https://hub.example.com/app", "https://hub.example.com")),
        )
    }
}
