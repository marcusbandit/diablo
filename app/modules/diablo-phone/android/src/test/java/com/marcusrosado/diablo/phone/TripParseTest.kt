package com.marcusrosado.diablo.phone

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

class TripParseTest {
  private val zone = ZoneId.of("Europe/Berlin")
  private val now = ZonedDateTime.of(2026, 3, 4, 14, 0, 0, 0, zone)

  @Test
  fun englishSummary() {
    val t = TripParse.parse("200 m", "Turn right onto Example Road", "14 min · 5.3 km · 14:14 ETA", emptyList(), now)!!
    assertEquals("14:14", t.eta)
    assertEquals(840, t.remainingS)
    assertEquals("5.3 km", t.remainingDistance)
    assertEquals("200 m", t.nextDistance)
    assertEquals("Turn right onto Example Road", t.next)
    assertEquals(now.withHour(14).withMinute(14).toEpochSecond(), t.etaTs)
  }

  @Test
  fun danishSummaryWithHours() {
    val t = TripParse.parse("Drej til venstre ad Eksempelvej", "1,2 km", "1 t 5 min · 98 km · Ankomst 15.05", emptyList(), now)!!
    assertEquals("15:05", t.eta)
    assertEquals(3900, t.remainingS)
    assertEquals("98 km", t.remainingDistance)
    assertEquals("1,2 km", t.nextDistance)
    assertEquals("Drej til venstre ad Eksempelvej", t.next)
  }

  @Test
  fun twelveHourClockAfterMidnight() {
    val late = ZonedDateTime.of(2026, 3, 4, 23, 50, 0, 0, zone)
    val t = TripParse.parse("Head north", null, "25 min · 12 mi · 12:15 AM ETA", emptyList(), late)!!
    assertEquals("00:15", t.eta)
    assertEquals(late.plusDays(1).withHour(0).withMinute(15).withSecond(0).toEpochSecond(), t.etaTs)
  }

  @Test
  fun etaFromTimeLeftWhenNoClock() {
    val t = TripParse.parse("Continue on Sample Street", null, "20 min · 8 km", emptyList(), now)!!
    assertEquals("14:20", t.eta)
    assertEquals(1200, t.remainingS)
  }

  @Test
  fun minutesAreNotMeters() {
    assertEquals(300, TripParse.seconds("5 min"))
    assertNull(TripParse.seconds("500 m"))
  }

  @Test
  fun nothingToRead() {
    assertNull(TripParse.parse(null, " ", null, emptyList(), now))
  }
}
