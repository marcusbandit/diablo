package com.marcusrosado.diablo.watch

import org.junit.Assert.assertEquals
import org.junit.Test

class PhoneBridgeTest {
    private val link = "diablo://pair?host=http%3A%2F%2Fhub.example.com&code=ABCD-EFGH"

    private fun parse(json: String) = PhoneBridge.parse(json.toByteArray())

    @Test
    fun aLinkComesWithTheSecretTheHubMade() {
        assertEquals(PhoneBridge.Answer.Link(link, secret = "example"), parse("""{"link":"$link","secret":"example"}"""))
        assertEquals(PhoneBridge.Answer.Link(link, secret = null), parse("""{"link":"$link"}"""))
    }

    @Test
    fun withoutALinkItSaysWhy() {
        assertEquals(PhoneBridge.Answer.Unpaired, parse("""{"error":"unpaired"}"""))
        assertEquals(PhoneBridge.Answer.Away, parse("""{"error":"away"}"""))
        assertEquals(PhoneBridge.Answer.NoPhone, PhoneBridge.parse(null))
    }
}
