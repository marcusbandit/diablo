package com.marcusrosado.diablo.watch

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NetTest {
    @Test
    fun nearIsThePhoneAVpnOrHttps() {
        for (via in listOf(Net.PHONE, Net.VPN)) assertTrue(Net.Route("http://hub.example.com", null, via).near)
        for (via in listOf("wifi", "mobile", "default", "other", "gone")) {
            assertFalse(Net.Route("http://hub.example.com", null, via).near)
            assertTrue(Net.Route("https://hub.example.com", null, via).near)
        }
    }
}
