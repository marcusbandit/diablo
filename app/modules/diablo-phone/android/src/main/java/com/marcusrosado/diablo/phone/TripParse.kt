package com.marcusrosado.diablo.phone

import java.time.Instant
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

/**
 * What a navigation notification says, read from its text: arrival time, time and distance left,
 * the next turn and how far off it is. Maps words it by locale and version, so this reads numbers
 * and units rather than fixed phrases, and the raw lines always go along for Diablo to read.
 */
object TripParse {
  data class Trip(
    val eta: String?,
    val etaTs: Long?,
    val remainingTime: String?,
    val remainingS: Int?,
    val remainingDistance: String?,
    val next: String?,
    val nextDistance: String?,
    val lines: List<String>,
  )

  private val CLOCK = Regex("(?<![\\d:.])([01]?\\d|2[0-3])[:.]([0-5]\\d)(?:\\s*([AaPp])\\.?\\s*[Mm]\\.?)?(?![\\d:])(?!\\s*(?:km|mi|ft|yd|m(?![\\p{L}])))")
  private val HOURS = Regex("(\\d+)\\s*(?:h|hr|hrs|hours?|t|timer?|std|Std)\\.?(?![\\p{L}])", RegexOption.IGNORE_CASE)
  private val MINUTES = Regex("(\\d+)\\s*(?:min|mins|minutes?|minut|minutter|Min)\\.?(?![\\p{L}])", RegexOption.IGNORE_CASE)
  private val DISTANCE = Regex("(\\d+(?:[.,]\\d+)?)\\s*(km|mi|m|ft|yd)(?![\\p{L}])", RegexOption.IGNORE_CASE)
  private val ETA_WORD = Regex("\\b(eta|arriv\\w*|ankomst|ank\\.?|ankunft|llegada|aankomst|arrivo)\\b", RegexOption.IGNORE_CASE)
  private val SPLIT = Regex("\\s*[·•|\\n]\\s*|\\s+-\\s+")
  private val HHMM = DateTimeFormatter.ofPattern("HH:mm")

  private fun clean(s: String) = s.replace(' ', ' ').replace(' ', ' ').replace(Regex("\\s+"), " ").trim()

  /**
   * title, text and sub are the notification's own fields; extra holds the rest it carried (big
   * text, info, text lines, words drawn in a custom view), in order.
   */
  fun parse(title: String?, text: String?, sub: String?, extra: List<String>, now: ZonedDateTime): Trip? {
    val fields = listOfNotNull(title, text, sub).map(::clean).filter { it.isNotEmpty() }
    val lines = (fields + extra.map(::clean)).filter { it.isNotEmpty() }.distinct().take(8).map { it.take(200) }
    if (lines.isEmpty()) return null
    val summary = lines.firstOrNull { line -> CLOCK.containsMatchIn(line) || MINUTES.containsMatchIn(line) || HOURS.containsMatchIn(line) }
    val segments = summary?.split(SPLIT)?.map(String::trim)?.filter { it.isNotEmpty() } ?: emptyList()

    var etaSeg = segments.firstOrNull { CLOCK.containsMatchIn(it) && ETA_WORD.containsMatchIn(it) }
      ?: segments.firstOrNull { CLOCK.containsMatchIn(it) }
    val clock = etaSeg?.let { CLOCK.find(it) }
    var eta = clock?.let { m -> normal(m) }

    val timeSeg = segments.firstOrNull { (MINUTES.containsMatchIn(it) || HOURS.containsMatchIn(it)) && it != etaSeg }
    val remainingS = timeSeg?.let(::seconds)
    val distSeg = segments.firstOrNull { DISTANCE.containsMatchIn(it) }

    var etaTs: Long? = null
    if (eta != null) {
      val t = LocalTime.parse(eta, HHMM)
      var at = now.with(t).withSecond(0).withNano(0)
      if (at.isBefore(now.minusHours(1))) at = at.plusDays(1)
      etaTs = at.toEpochSecond()
    } else if (remainingS != null) {
      val at = now.plusSeconds(remainingS.toLong())
      eta = at.format(HHMM)
      etaTs = at.toEpochSecond()
      etaSeg = null
    }

    val rest = lines.filter { it != summary }
    val nextDistance = rest.firstNotNullOfOrNull { line -> DISTANCE.find(line)?.value }
    val next = rest.map { line -> clean(DISTANCE.replace(line, "")).trim(' ', '-', '·', ',') }
      .filter { it.length > 2 && !CLOCK.containsMatchIn(it) }
      .maxByOrNull { it.length }

    return Trip(
      eta = eta,
      etaTs = etaTs,
      remainingTime = timeSeg?.let { clean(it) }?.take(40),
      remainingS = remainingS,
      remainingDistance = distSeg?.let { DISTANCE.find(it)?.value },
      next = next?.take(160),
      nextDistance = nextDistance,
      lines = lines,
    )
  }

  private fun normal(m: MatchResult): String {
    var h = m.groupValues[1].toInt()
    val min = m.groupValues[2].toInt()
    when (m.groupValues[3].lowercase()) {
      "p" -> if (h < 12) h += 12
      "a" -> if (h == 12) h = 0
    }
    return "%02d:%02d".format(h, min)
  }

  fun seconds(text: String): Int? {
    val h = HOURS.find(text)?.groupValues?.get(1)?.toIntOrNull()
    val m = MINUTES.find(text)?.groupValues?.get(1)?.toIntOrNull()
    if (h == null && m == null) return null
    return (h ?: 0) * 3600 + (m ?: 0) * 60
  }

  fun at(epochS: Long, zone: ZoneId): ZonedDateTime = Instant.ofEpochSecond(epochS).atZone(zone)
}
