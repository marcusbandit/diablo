package com.marcusrosado.diablo.health

import android.content.Context
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.HealthConnectFeatures
import androidx.health.connect.client.changes.DeletionChange
import androidx.health.connect.client.changes.UpsertionChange
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.ActiveCaloriesBurnedRecord
import androidx.health.connect.client.records.ExerciseSessionRecord
import androidx.health.connect.client.records.Record
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.records.TotalCaloriesBurnedRecord
import androidx.health.connect.client.request.AggregateRequest
import androidx.health.connect.client.request.ChangesTokenRequest
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import org.json.JSONArray
import org.json.JSONObject
import java.time.Duration
import java.time.Instant
import java.time.LocalTime
import java.time.ZonedDateTime
import java.util.concurrent.TimeUnit
import kotlin.math.roundToInt
import kotlin.reflect.KClass

/**
 * Everything Health Connect holds that he allows, and the lines that send it to the hub: today's
 * totals for the day card, and every record as it changes, with a backfill of the past. The day
 * starts at 04:00 local time, the same as the hub's meal log. Meals.kt writes that log the other way.
 */
object Health {
  const val PROVIDER = "com.google.android.apps.healthdata"
  private const val WORK = "diablo-health-report"
  private const val DAY_ROLL_H = 4
  private const val MAX_SESSIONS = 20
  private const val CHUNK_DAYS = 30L
  private const val RECENT_DAYS = 3L
  private const val HISTORY_DAYS = 365L
  private const val PLAIN_DAYS = 30L
  private const val FOOD_DAYS = 3650L
  private const val FOOD_CHUNK_DAYS = 180L
  private const val FOOD = "nutrition"
  private const val PAGE = 500
  private const val BATCH_BYTES = 2_500_000
  private const val BATCH_RECORDS = 900
  private const val BATCH_DELETED = 900

  const val BACKGROUND = HealthPermission.PERMISSION_READ_HEALTH_DATA_IN_BACKGROUND
  const val HISTORY = HealthPermission.PERMISSION_READ_HEALTH_DATA_HISTORY
  const val ROUTES = "android.permission.health.READ_EXERCISE_ROUTES"

  private val TODAY = mapOf(
    "total" to "total_calories",
    "active" to "active_calories",
    "steps" to "steps",
    "exercise" to "exercise",
  )

  class Failure(message: String) : Exception(message)

  fun sdk(context: Context): String = when (HealthConnectClient.getSdkStatus(context, PROVIDER)) {
    HealthConnectClient.SDK_AVAILABLE -> "available"
    HealthConnectClient.SDK_UNAVAILABLE_PROVIDER_UPDATE_REQUIRED -> "update"
    else -> "missing"
  }

  private fun client(context: Context) = HealthConnectClient.getOrCreate(context)

  private fun feature(context: Context, id: Int): Boolean = try {
    client(context).features.getFeatureStatus(id) == HealthConnectFeatures.FEATURE_STATUS_AVAILABLE
  } catch (_: Exception) {
    false
  }

  fun backgroundAvailable(context: Context): Boolean = feature(context, HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_IN_BACKGROUND)

  fun historyAvailable(context: Context): Boolean = feature(context, HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_HISTORY)

  /** The record kinds this phone's Health Connect offers at all. */
  fun offered(context: Context): List<Kind> =
    Records.ALL.filter { it.feature == null || feature(context, it.feature) }

  /** Everything the app asks for: every read this phone offers, routes, history and reading while closed. */
  fun wanted(context: Context): Set<String> = buildSet {
    offered(context).forEach { add(it.permission) }
    add(ROUTES)
    if (backgroundAvailable(context)) add(BACKGROUND)
    if (historyAvailable(context)) add(HISTORY)
  }

  /** What the meal log needs on top: writing meals and water, and reading the food other apps wrote. */
  fun wantedForMeals(context: Context): Set<String> = buildSet {
    add(Meals.READ_FOOD)
    add(Meals.WRITE_FOOD)
    add(Meals.WRITE_WATER)
    if (backgroundAvailable(context)) add(BACKGROUND)
    if (historyAvailable(context)) add(HISTORY)
  }

  private suspend fun granted(context: Context): Set<String> = try {
    client(context).permissionController.getGrantedPermissions()
  } catch (_: Exception) {
    emptySet()
  }

  private suspend fun readable(context: Context): List<Kind> {
    val have = granted(context)
    return offered(context).filter { it.permission in have }
  }

  /** Where Health Connect stands, what was granted, and how the last report went. */
  suspend fun status(context: Context): Map<String, Any?> {
    val p = Hub.prefs(context)
    val sdk = sdk(context)
    val have = if (sdk == "available") granted(context) else emptySet()
    val offered = if (sdk == "available") offered(context) else emptyList()
    val kinds = offered.filter { it.permission in have }.map { it.key }
    val reads = TODAY.filterValues { it in kinds }.keys.toList()
    return mapOf(
      "sdk" to sdk,
      "granted" to reads,
      "kinds" to kinds,
      "total" to offered.size,
      "all" to (offered.isNotEmpty() && kinds.size == offered.size),
      "background" to (BACKGROUND in have),
      "backgroundAvailable" to (sdk == "available" && backgroundAvailable(context)),
      "history" to (HISTORY in have),
      "historyAvailable" to (sdk == "available" && historyAvailable(context)),
      "lastSync" to p.getLong("last_sync", 0L).toDouble().takeIf { it > 0 }?.div(1000.0),
      "lastError" to p.getString("last_error", null),
      "last" to p.getString("last_report", null),
      "mealsWrite" to (Meals.WRITE_FOOD in have),
      "mealsWater" to (Meals.WRITE_WATER in have),
      "mealsRead" to (Meals.READ_FOOD in have),
      "mealsError" to p.getString("meals_error", null),
    )
  }

  /** The start of today, 04:00 local time, and of tomorrow. */
  fun day(now: ZonedDateTime = ZonedDateTime.now()): Pair<ZonedDateTime, ZonedDateTime> {
    var start = now.toLocalDate().atTime(LocalTime.of(DAY_ROLL_H, 0)).atZone(now.zone)
    if (now.isBefore(start)) start = start.minusDays(1)
    return start to start.plusDays(1)
  }

  private fun epoch(instant: Instant) = instant.toEpochMilli() / 1000.0

  /** Today's totals so far, or null when nothing was granted. */
  suspend fun read(context: Context): Map<String, Any?>? {
    val hc = client(context)
    val kinds = readable(context)
    if (kinds.isEmpty()) return null
    val keys = kinds.map { it.key }.toSet()
    val reads = TODAY.filterValues { it in keys }.keys
    val now = ZonedDateTime.now()
    val (start, end) = day(now)
    val range = TimeRangeFilter.between(start.toInstant(), now.toInstant())
    val metrics = buildSet {
      if ("total" in reads) add(TotalCaloriesBurnedRecord.ENERGY_TOTAL)
      if ("active" in reads) add(ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL)
      if ("steps" in reads) add(StepsRecord.COUNT_TOTAL)
      if ("exercise" in reads) add(ExerciseSessionRecord.EXERCISE_DURATION_TOTAL)
    }
    val totals = if (metrics.isEmpty()) null else hc.aggregate(AggregateRequest(metrics, range))
    val sessions = if ("exercise" in reads) {
      hc.readRecords(ReadRecordsRequest(ExerciseSessionRecord::class, range, pageSize = MAX_SESSIONS)).records.map { s ->
        mapOf(
          "type" to name(ExerciseSessionRecord.EXERCISE_TYPE_INT_TO_STRING_MAP[s.exerciseType]),
          "title" to s.title?.take(60),
          "start" to epoch(s.startTime),
          "end" to epoch(s.endTime),
          "minutes" to ((s.endTime.toEpochMilli() - s.startTime.toEpochMilli()) / 60000.0).roundToInt().toDouble(),
        )
      }
    } else {
      emptyList()
    }
    return mapOf(
      "day" to start.toLocalDate().toString(),
      "since" to epoch(start.toInstant()),
      "until" to epoch(now.toInstant()),
      "day_end" to epoch(end.toInstant()),
      "tz" to now.zone.id,
      "granted" to reads.toList(),
      "kinds" to kinds.map { it.key },
      "total_kcal" to totals?.get(TotalCaloriesBurnedRecord.ENERGY_TOTAL)?.inKilocalories?.roundToInt()?.toDouble(),
      "active_kcal" to totals?.get(ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL)?.inKilocalories?.roundToInt()?.toDouble(),
      "steps" to totals?.get(StepsRecord.COUNT_TOTAL)?.toDouble(),
      "exercise_min" to totals?.get(ExerciseSessionRecord.EXERCISE_DURATION_TOTAL)?.toMinutes()?.toDouble(),
      "exercise" to sessions,
    )
  }

  private fun name(raw: String?): String = (raw ?: "exercise").replace('_', ' ')

  fun save(context: Context, hubs: List<String>, token: String?) = Hub.save(context, hubs, token)

  private class Batch(val kinds: List<String>) {
    var records = JSONArray()
    var deleted = JSONArray()
    var bytes = 0
    fun full() = records.length() >= BATCH_RECORDS || bytes >= BATCH_BYTES || deleted.length() >= BATCH_DELETED
    fun empty() = records.length() == 0 && deleted.length() == 0
  }

  private fun flush(context: Context, batch: Batch) {
    if (batch.empty()) return
    val body = JSONObject().put("records", batch.records).put("deleted", batch.deleted).put("kinds", JSONArray(batch.kinds))
    Hub.post(context, "/v1/health/records", body)
    batch.records = JSONArray()
    batch.deleted = JSONArray()
    batch.bytes = 0
  }

  private fun add(context: Context, batch: Batch, record: Record) {
    if (Meals.own(record, context.packageName)) return
    val kind = Records.BY_TYPE[record::class] ?: return
    val json = Records.encode(kind, record) ?: return
    val size = json.toString().length
    if (batch.bytes + size > BATCH_BYTES && !batch.empty()) flush(context, batch)
    batch.records.put(json)
    batch.bytes += size
    if (batch.full()) flush(context, batch)
  }

  @Suppress("UNCHECKED_CAST")
  private suspend fun readWindow(context: Context, kind: Kind, from: Instant, to: Instant, batch: Batch) {
    val hc = client(context)
    var token: String? = null
    do {
      val page = hc.readRecords(
        ReadRecordsRequest(
          kind.type as KClass<Record>,
          TimeRangeFilter.between(from, to),
          ascendingOrder = false,
          pageSize = PAGE,
          pageToken = token,
        ),
      )
      page.records.forEach { add(context, batch, it) }
      token = page.pageToken
    } while (token != null)
  }

  private fun types(kinds: List<Kind>): Set<KClass<out Record>> = kinds.map { it.type }.toSet()

  private fun same(raw: String?, kinds: List<Kind>): Boolean =
    raw != null && raw.split(',').filter { it.isNotEmpty() }.toSet() == kinds.map { it.key }.toSet()

  private fun covers(raw: String?, kinds: List<Kind>): Boolean =
    raw != null && raw.split(',').filter { it.isNotEmpty() }.toSet().isNotEmpty() &&
      kinds.map { it.key }.toSet().containsAll(raw.split(',').filter { it.isNotEmpty() })

  private suspend fun drain(context: Context, start: String, batch: Batch): String? {
    val hc = client(context)
    val p = Hub.prefs(context)
    var token = start
    while (true) {
      val response = hc.getChanges(token)
      if (response.changesTokenExpired) return null
      for (change in response.changes) {
        when (change) {
          is UpsertionChange -> add(context, batch, change.record)
          is DeletionChange -> {
            batch.deleted.put(change.recordId)
            if (batch.full()) flush(context, batch)
          }
        }
      }
      flush(context, batch)
      token = response.nextChangesToken
      p.edit().putString("chg_token", token).apply()
      if (!response.hasMore) return token
    }
  }

  private fun cursorKey(kind: Kind) = "back_${kind.key}"

  private fun quota(e: Exception): Boolean = generateSequence<Throwable>(e) { it.cause }.any { it.message?.contains("quota", ignoreCase = true) == true }

  /**
   * Sends what changed in Health Connect since the last time, and then as much of the past as the
   * time allows, newest first. Returns how many kinds still have past left to send.
   */
  private suspend fun sendRecords(context: Context, kinds: List<Kind>, budgetMs: Long): Int {
    val hc = client(context)
    val p = Hub.prefs(context)
    val started = System.currentTimeMillis()
    val batch = Batch(kinds.map { it.key })
    val now = Instant.now()
    val storedKinds = p.getString("chg_kinds", null)
    var token = p.getString("chg_token", null)
    var gap = false
    if (token != null && covers(storedKinds, kinds)) {
      token = try {
        drain(context, token, batch)
      } catch (_: SecurityException) {
        null
      }
      if (token == null) gap = true
    } else if (token != null) {
      gap = true
      token = null
    }
    if (token == null || !same(storedKinds, kinds)) {
      val fresh = hc.getChangesToken(ChangesTokenRequest(types(kinds)))
      p.edit().putString("chg_token", fresh).putString("chg_kinds", kinds.joinToString(",") { it.key }).apply()
      if (gap) {
        val lastMs = p.getLong("last_sync", 0L)
        val away = if (lastMs > 0) Duration.ofMillis(System.currentTimeMillis() - lastMs) else Duration.ofDays(RECENT_DAYS)
        val from = now.minus(away.coerceIn(Duration.ofDays(RECENT_DAYS), Duration.ofDays(PLAIN_DAYS)))
        try {
          for (kind in kinds) readWindow(context, kind, from, now, batch)
          flush(context, batch)
        } catch (e: Exception) {
          if (!quota(e)) throw e
        }
      }
    }
    val history = granted(context).contains(HISTORY)
    fun floor(kind: Kind): Instant =
      now.minus(Duration.ofDays(if (!history) PLAIN_DAYS else if (kind.key == FOOD) FOOD_DAYS else HISTORY_DAYS))
    for (kind in kinds) {
      if (!p.contains(cursorKey(kind))) p.edit().putLong(cursorKey(kind), now.epochSecond).apply()
    }
    while (System.currentTimeMillis() - started < budgetMs) {
      val next = kinds.filter { p.getLong(cursorKey(it), 0L) > floor(it).epochSecond }.maxByOrNull { p.getLong(cursorKey(it), 0L) } ?: break
      val to = Instant.ofEpochSecond(p.getLong(cursorKey(next), 0L))
      val from = maxOf(floor(next), to.minus(Duration.ofDays(if (next.key == FOOD) FOOD_CHUNK_DAYS else CHUNK_DAYS)))
      try {
        readWindow(context, next, from, to, batch)
        flush(context, batch)
      } catch (e: Exception) {
        if (!quota(e)) throw e
        break
      }
      p.edit().putLong(cursorKey(next), from.epochSecond).apply()
    }
    return kinds.count { p.getLong(cursorKey(it), 0L) > floor(it).epochSecond }
  }

  /**
   * Reads today and sends it to the hub, then the records. Returns the numbers with what the hub says
   * he ate, or null when nothing was granted. The numbers come back even when the hub could not be reached.
   */
  suspend fun sync(context: Context, budgetMs: Long = 20_000): Map<String, Any?>? {
    if (sdk(context) != "available") return null
    val p = Hub.prefs(context)
    syncMeals(context, budgetMs)
    val report = try {
      read(context)
    } catch (e: SecurityException) {
      p.edit().putString("last_error", "not allowed to read").apply()
      return null
    } catch (e: Exception) {
      p.edit().putString("last_error", e.message ?: "Health Connect could not be read").apply()
      return null
    } ?: return null
    val out = report.toMutableMap()
    try {
      val answer = Hub.post(context, "/v1/activity", JSONObject(report))
      if (answer.has("eaten_kcal") && !answer.isNull("eaten_kcal")) out["eaten_kcal"] = answer.getDouble("eaten_kcal")
      out["sent"] = true
      val kinds = readable(context)
      val left = try {
        sendRecords(context, kinds, budgetMs)
      } catch (e: Exception) {
        p.edit().putString("last_error", e.message ?: "the records did not go")
          .putString("last_report", JSONObject(out).toString()).apply()
        return out
      }
      out["backfill_left"] = left
      p.edit().putLong("last_sync", System.currentTimeMillis()).remove("last_error")
        .putString("last_report", JSONObject(out).toString()).apply()
    } catch (e: Exception) {
      out["sent"] = false
      p.edit().putString("last_error", e.message ?: "the hub did not answer")
        .putString("last_report", JSONObject(out).toString()).apply()
    }
    return out
  }

  /** Writes the hub's newest meals to Health Connect, when he allowed that. */
  suspend fun syncMeals(context: Context, budgetMs: Long = 20_000): Boolean =
    sdk(context) == "available" && Meals.sync(context, granted(context), budgetMs)

  /** Reports every quarter hour while paired; stops when the phone is unpaired. */
  fun schedule(context: Context) {
    val work = WorkManager.getInstance(context)
    if (!Hub.paired(context)) {
      work.cancelUniqueWork(WORK)
      return
    }
    val request = PeriodicWorkRequestBuilder<HealthWorker>(15, TimeUnit.MINUTES)
      .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
      .build()
    work.enqueueUniquePeriodicWork(WORK, ExistingPeriodicWorkPolicy.UPDATE, request)
  }
}
