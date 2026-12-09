package com.marcusrosado.diablo.health

import android.content.Context
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.HealthConnectFeatures
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.ActiveCaloriesBurnedRecord
import androidx.health.connect.client.records.ExerciseSessionRecord
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.records.TotalCaloriesBurnedRecord
import androidx.health.connect.client.request.AggregateRequest
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.time.LocalTime
import java.time.ZonedDateTime
import java.util.concurrent.TimeUnit
import kotlin.math.roundToInt

/**
 * Today's burned calories, steps and exercise from Health Connect, read only, and the line that
 * sends them to the hub. The day starts at 04:00 local time, the same as the hub's meal log, so a
 * late walk counts for the evening it belongs to.
 */
object Health {
  const val PROVIDER = "com.google.android.apps.healthdata"
  private const val PREFS = "diablo-health"
  private const val WORK = "diablo-health-report"
  private const val DAY_ROLL_H = 4
  private const val MAX_SESSIONS = 20

  val READ: Map<String, String> = mapOf(
    "total" to HealthPermission.getReadPermission(TotalCaloriesBurnedRecord::class),
    "active" to HealthPermission.getReadPermission(ActiveCaloriesBurnedRecord::class),
    "steps" to HealthPermission.getReadPermission(StepsRecord::class),
    "exercise" to HealthPermission.getReadPermission(ExerciseSessionRecord::class),
  )
  const val BACKGROUND = HealthPermission.PERMISSION_READ_HEALTH_DATA_IN_BACKGROUND

  private val TYPES = mapOf(
    ExerciseSessionRecord.EXERCISE_TYPE_RUNNING to "running",
    ExerciseSessionRecord.EXERCISE_TYPE_RUNNING_TREADMILL to "treadmill running",
    ExerciseSessionRecord.EXERCISE_TYPE_WALKING to "walking",
    ExerciseSessionRecord.EXERCISE_TYPE_HIKING to "hiking",
    ExerciseSessionRecord.EXERCISE_TYPE_BIKING to "cycling",
    ExerciseSessionRecord.EXERCISE_TYPE_BIKING_STATIONARY to "stationary cycling",
    ExerciseSessionRecord.EXERCISE_TYPE_STRENGTH_TRAINING to "strength training",
    ExerciseSessionRecord.EXERCISE_TYPE_WEIGHTLIFTING to "weightlifting",
    ExerciseSessionRecord.EXERCISE_TYPE_CALISTHENICS to "calisthenics",
    ExerciseSessionRecord.EXERCISE_TYPE_HIGH_INTENSITY_INTERVAL_TRAINING to "interval training",
    ExerciseSessionRecord.EXERCISE_TYPE_SWIMMING_POOL to "pool swimming",
    ExerciseSessionRecord.EXERCISE_TYPE_SWIMMING_OPEN_WATER to "open water swimming",
    ExerciseSessionRecord.EXERCISE_TYPE_YOGA to "yoga",
    ExerciseSessionRecord.EXERCISE_TYPE_PILATES to "pilates",
    ExerciseSessionRecord.EXERCISE_TYPE_ELLIPTICAL to "elliptical",
    ExerciseSessionRecord.EXERCISE_TYPE_ROWING_MACHINE to "rowing machine",
    ExerciseSessionRecord.EXERCISE_TYPE_STAIR_CLIMBING to "stair climbing",
    ExerciseSessionRecord.EXERCISE_TYPE_SOCCER to "football",
    ExerciseSessionRecord.EXERCISE_TYPE_BADMINTON to "badminton",
    ExerciseSessionRecord.EXERCISE_TYPE_DANCING to "dancing",
    ExerciseSessionRecord.EXERCISE_TYPE_MARTIAL_ARTS to "martial arts",
    ExerciseSessionRecord.EXERCISE_TYPE_OTHER_WORKOUT to "workout",
  )

  class Failure(message: String) : Exception(message)

  /** The hub answered and said no: the next hub would only say the same, or that it is a standby. */
  class Refused(message: String) : Exception(message)

  fun sdk(context: Context): String = when (HealthConnectClient.getSdkStatus(context, PROVIDER)) {
    HealthConnectClient.SDK_AVAILABLE -> "available"
    HealthConnectClient.SDK_UNAVAILABLE_PROVIDER_UPDATE_REQUIRED -> "update"
    else -> "missing"
  }

  private fun client(context: Context) = HealthConnectClient.getOrCreate(context)

  suspend fun backgroundAvailable(context: Context): Boolean = try {
    client(context).features.getFeatureStatus(HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_IN_BACKGROUND) ==
      HealthConnectFeatures.FEATURE_STATUS_AVAILABLE
  } catch (_: Exception) {
    false
  }

  /** Everything the app asks for: the four reads, and reading while closed where Health Connect has it. */
  suspend fun wanted(context: Context): Set<String> =
    READ.values.toSet() + if (backgroundAvailable(context)) setOf(BACKGROUND) else emptySet()

  private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

  /** Where Health Connect stands, what was granted, and how the last report went. */
  suspend fun status(context: Context): Map<String, Any?> {
    val p = prefs(context)
    val sdk = sdk(context)
    val granted = if (sdk == "available") {
      try {
        client(context).permissionController.getGrantedPermissions()
      } catch (_: Exception) {
        emptySet()
      }
    } else {
      emptySet()
    }
    val reads = READ.filterValues { it in granted }.keys.toList()
    return mapOf(
      "sdk" to sdk,
      "granted" to reads,
      "all" to (reads.size == READ.size),
      "background" to (BACKGROUND in granted),
      "backgroundAvailable" to (sdk == "available" && backgroundAvailable(context)),
      "lastSync" to p.getLong("last_sync", 0L).toDouble().takeIf { it > 0 }?.div(1000.0),
      "lastError" to p.getString("last_error", null),
      "last" to p.getString("last_report", null),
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
    val granted = hc.permissionController.getGrantedPermissions()
    val reads = READ.filterValues { it in granted }.keys
    if (reads.isEmpty()) return null
    val now = ZonedDateTime.now()
    val (start, end) = day(now)
    val range = TimeRangeFilter.between(start.toInstant(), now.toInstant())
    val metrics = buildSet {
      if ("total" in reads) add(TotalCaloriesBurnedRecord.ENERGY_TOTAL)
      if ("active" in reads) add(ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL)
      if ("steps" in reads) add(StepsRecord.COUNT_TOTAL)
      if ("exercise" in reads) add(ExerciseSessionRecord.EXERCISE_DURATION_TOTAL)
    }
    val totals = hc.aggregate(AggregateRequest(metrics, range))
    val sessions = if ("exercise" in reads) {
      hc.readRecords(ReadRecordsRequest(ExerciseSessionRecord::class, range, pageSize = MAX_SESSIONS)).records.map { s ->
        mapOf(
          "type" to (TYPES[s.exerciseType] ?: "exercise"),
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
      "total_kcal" to totals[TotalCaloriesBurnedRecord.ENERGY_TOTAL]?.inKilocalories?.roundToInt()?.toDouble(),
      "active_kcal" to totals[ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL]?.inKilocalories?.roundToInt()?.toDouble(),
      "steps" to totals[StepsRecord.COUNT_TOTAL]?.toDouble(),
      "exercise_min" to totals[ExerciseSessionRecord.EXERCISE_DURATION_TOTAL]?.toMinutes()?.toDouble(),
      "exercise" to sessions,
    )
  }

  fun save(context: Context, hubs: List<String>, token: String?) {
    prefs(context).edit()
      .putString("hubs", JSONArray(hubs).toString())
      .putString("token", token)
      .apply()
  }

  private fun hubs(context: Context): List<String> {
    val raw = prefs(context).getString("hubs", null) ?: return emptyList()
    val list = JSONArray(raw)
    return (0 until list.length()).map { list.getString(it).trimEnd('/') }.filter { it.isNotEmpty() }
  }

  private fun token(context: Context): String? = prefs(context).getString("token", null)

  /** Sends the day's totals to the first hub that answers, the Pi and then the standby. */
  private fun post(context: Context, body: JSONObject): JSONObject {
    val token = token(context) ?: throw Failure("not paired")
    val list = hubs(context).ifEmpty { throw Failure("no hub") }
    val data = body.toString().toByteArray()
    var last: Exception? = null
    for (hub in list) {
      try {
        val conn = URL("$hub/v1/activity").openConnection() as HttpURLConnection
        conn.requestMethod = "POST"
        conn.connectTimeout = 4000
        conn.readTimeout = 15000
        conn.doOutput = true
        conn.setRequestProperty("Content-Type", "application/json")
        conn.setRequestProperty("X-Diablo-Token", token)
        conn.outputStream.use { it.write(data) }
        val code = conn.responseCode
        if (code in 400..499) throw Refused("the hub refused the report ($code)")
        if (code !in 200..299) throw Failure("the hub answered $code")
        return JSONObject(conn.inputStream.use { it.readBytes() }.decodeToString())
      } catch (e: Refused) {
        throw e
      } catch (e: Exception) {
        last = e
      }
    }
    throw last ?: Failure("no hub answered")
  }

  /**
   * Reads today and sends it to the hub. Returns the numbers with what the hub says he ate, or
   * null when nothing was granted. The numbers come back even when the hub could not be reached.
   */
  suspend fun sync(context: Context): Map<String, Any?>? {
    if (sdk(context) != "available") return null
    val p = prefs(context)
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
      val answer = post(context, JSONObject(report))
      if (answer.has("eaten_kcal") && !answer.isNull("eaten_kcal")) out["eaten_kcal"] = answer.getDouble("eaten_kcal")
      out["sent"] = true
      p.edit().putLong("last_sync", System.currentTimeMillis()).remove("last_error")
        .putString("last_report", JSONObject(out).toString()).apply()
    } catch (e: Exception) {
      out["sent"] = false
      p.edit().putString("last_error", e.message ?: "the hub did not answer")
        .putString("last_report", JSONObject(out).toString()).apply()
    }
    return out
  }

  /** Reports every half hour while paired; stops when the phone is unpaired. */
  fun schedule(context: Context) {
    val work = WorkManager.getInstance(context)
    if (token(context) == null || hubs(context).isEmpty()) {
      work.cancelUniqueWork(WORK)
      return
    }
    val request = PeriodicWorkRequestBuilder<HealthWorker>(30, TimeUnit.MINUTES)
      .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
      .build()
    work.enqueueUniquePeriodicWork(WORK, ExistingPeriodicWorkPolicy.KEEP, request)
  }
}
