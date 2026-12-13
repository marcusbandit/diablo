package com.marcusrosado.diablo.health

import android.content.Context
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.HydrationRecord
import androidx.health.connect.client.records.MealType
import androidx.health.connect.client.records.NutritionRecord
import androidx.health.connect.client.records.Record
import androidx.health.connect.client.records.metadata.DataOrigin
import androidx.health.connect.client.records.metadata.Metadata
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import androidx.health.connect.client.units.Energy
import androidx.health.connect.client.units.Mass
import androidx.health.connect.client.units.Volume
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId

/** Where the meals are written: Health Connect on the phone, a list in the tests. */
interface Shelf {
  suspend fun put(records: List<Record>)
  suspend fun drop(food: List<String>, water: List<String>)
  suspend fun held(): Int
}

/** How far the phone has come with the hub's changes, kept so that a change it missed is asked for again. */
interface Mark {
  var after: Long
  var water: Boolean
  var counted: Boolean

  /** Access went, and the records may have gone with it, so the next yes writes every meal again. */
  fun startOver() {
    after = 0
    water = false
    counted = false
  }
}

/**
 * The hub's meal log written to Health Connect, where Google Health reads it. The hub says what changed
 * after the last version written here, so a meal logged, corrected or removed while the phone was away
 * waits there, and starting over from zero writes the same records over themselves.
 */
object Meals {
  const val OWN = "diablo-"
  private const val FOOD = "diablo-meal-"
  private const val WATER = "diablo-water-"
  private const val LENGTH_S = 60L
  private const val MAX_KCAL = 100_000.0
  private const val MAX_GRAMS = 100_000.0
  private const val MAX_SMALL_GRAMS = 100.0

  val WRITE_FOOD = HealthPermission.getWritePermission(NutritionRecord::class)
  val WRITE_WATER = HealthPermission.getWritePermission(HydrationRecord::class)
  val READ_FOOD = HealthPermission.getReadPermission(NutritionRecord::class)

  private val TYPES = mapOf(
    "breakfast" to MealType.MEAL_TYPE_BREAKFAST,
    "lunch" to MealType.MEAL_TYPE_LUNCH,
    "dinner" to MealType.MEAL_TYPE_DINNER,
    "snack" to MealType.MEAL_TYPE_SNACK,
  )

  private val lock = Mutex()

  /** Whether a record is one this app wrote for the hub's meal log, so it is never sent back. */
  fun own(record: Record, pkg: String): Boolean =
    record.metadata.dataOrigin.packageName == pkg && record.metadata.clientRecordId?.startsWith(OWN) == true

  private fun JSONObject.number(key: String, max: Double): Double? =
    if (has(key) && !isNull(key)) optDouble(key).takeIf { it.isFinite() && it >= 0 && it <= max } else null

  private fun times(change: JSONObject, now: Instant): Pair<Instant, Instant> {
    val start = Instant.ofEpochMilli((change.getDouble("ts") * 1000).toLong())
    return start to maxOf(start.plusMillis(1), minOf(start.plusSeconds(LENGTH_S), now))
  }

  /** The meal as a nutrition record. What the hub does not know stays out of it. */
  fun food(change: JSONObject, zone: ZoneId, now: Instant): NutritionRecord {
    val (start, end) = times(change, now)
    val n = change.optJSONObject("nutrients") ?: JSONObject()
    fun grams(key: String, max: Double = MAX_GRAMS): Mass? = n.number(key, max)?.let { Mass.grams(it) }
    return NutritionRecord(
      startTime = start,
      startZoneOffset = zone.rules.getOffset(start),
      endTime = end,
      endZoneOffset = zone.rules.getOffset(end),
      metadata = Metadata.manualEntry(clientRecordId = FOOD + change.getLong("id"), clientRecordVersion = change.getLong("v")),
      name = change.optString("name").takeIf { it.isNotBlank() },
      mealType = TYPES[change.optString("meal")] ?: MealType.MEAL_TYPE_UNKNOWN,
      energy = change.number("kcal", MAX_KCAL)?.let { Energy.kilocalories(it) },
      protein = grams("protein_g"),
      totalCarbohydrate = grams("carbs_g"),
      totalFat = grams("fat_g"),
      saturatedFat = grams("saturated_fat_g"),
      dietaryFiber = grams("fiber_g"),
      sugar = grams("sugar_g"),
      sodium = grams("sodium_g", MAX_SMALL_GRAMS),
      calcium = grams("calcium_g", MAX_SMALL_GRAMS),
      iron = grams("iron_g", MAX_SMALL_GRAMS),
      potassium = grams("potassium_g", MAX_SMALL_GRAMS),
      vitaminC = grams("vitamin_c_g", MAX_SMALL_GRAMS),
    )
  }

  /** The water in a plain drink, or null when the hub gave no volume. */
  fun water(change: JSONObject, zone: ZoneId, now: Instant): HydrationRecord? {
    val litres = change.number("water_l", 100.0)?.takeIf { it > 0 } ?: return null
    val (start, end) = times(change, now)
    return HydrationRecord(
      startTime = start,
      startZoneOffset = zone.rules.getOffset(start),
      endTime = end,
      endZoneOffset = zone.rules.getOffset(end),
      volume = Volume.liters(litres),
      metadata = Metadata.manualEntry(clientRecordId = WATER + change.getLong("id"), clientRecordVersion = change.getLong("v")),
    )
  }

  /**
   * Writes what changed until nothing is left or the time is up. The version is kept only after its
   * records are in, so a failure half way is written again. Tells the hub at the end how many meals
   * Health Connect holds. Returns whether everything is written.
   */
  suspend fun carry(
    ask: (JSONObject) -> JSONObject,
    shelf: Shelf,
    mark: Mark,
    mayWater: Boolean,
    budgetMs: Long,
    zone: ZoneId = ZoneId.systemDefault(),
    clock: () -> Instant = Instant::now,
  ): Boolean {
    if (mayWater && !mark.water) mark.after = 0
    mark.water = mayWater
    val started = clock()
    while (true) {
      val answer = ask(JSONObject().put("after", mark.after))
      val changes = answer.getJSONArray("changes")
      if (changes.length() == 0) break
      val records = mutableListOf<Record>()
      val goneFood = mutableListOf<String>()
      val goneWater = mutableListOf<String>()
      val now = clock()
      for (i in 0 until changes.length()) {
        val change = changes.getJSONObject(i)
        val id = change.getLong("id")
        if (change.optBoolean("gone")) goneFood += FOOD + id else records += food(change, zone, now)
        if (mayWater) {
          if (change.optBoolean("no_water")) goneWater += WATER + id
          water(change, zone, now)?.let { records += it }
        }
      }
      if (records.isNotEmpty()) shelf.put(records)
      if (goneFood.isNotEmpty() || goneWater.isNotEmpty()) shelf.drop(goneFood, goneWater)
      mark.after = answer.getLong("cursor")
      mark.counted = false
      if (clock().toEpochMilli() - started.toEpochMilli() > budgetMs) return false
    }
    if (!mark.counted) {
      ask(JSONObject().put("after", mark.after).put("held", shelf.held()))
      mark.counted = true
    }
    return true
  }

  private class Phone(private val hc: HealthConnectClient, private val pkg: String) : Shelf {
    override suspend fun put(records: List<Record>) {
      hc.insertRecords(records)
    }

    /** A record he deleted himself is already gone, and one such id makes Health Connect refuse the whole list. */
    override suspend fun drop(food: List<String>, water: List<String>) {
      val heldFood = if (food.isEmpty()) emptySet() else ids(NutritionRecord::class)
      val heldWater = if (water.isEmpty()) emptySet() else ids(HydrationRecord::class)
      food.filter { it in heldFood }.takeIf { it.isNotEmpty() }?.let { hc.deleteRecords(NutritionRecord::class, emptyList(), it) }
      water.filter { it in heldWater }.takeIf { it.isNotEmpty() }?.let { hc.deleteRecords(HydrationRecord::class, emptyList(), it) }
    }

    override suspend fun held(): Int = ids(NutritionRecord::class).size

    private suspend fun <T : Record> ids(type: kotlin.reflect.KClass<T>): Set<String> {
      val out = mutableSetOf<String>()
      var token: String? = null
      do {
        val page = hc.readRecords(
          ReadRecordsRequest(type, TimeRangeFilter.after(Instant.EPOCH), dataOriginFilter = setOf(DataOrigin(pkg)), pageSize = 1000, pageToken = token),
        )
        page.records.mapNotNullTo(out) { r -> r.metadata.clientRecordId?.takeIf { it.startsWith(OWN) } }
        token = page.pageToken
      } while (token != null)
      return out
    }
  }

  private class Kept(context: Context) : Mark {
    private val p = Hub.prefs(context)
    override var after: Long
      get() = p.getLong("meals_after", 0L)
      set(value) = p.edit().putLong("meals_after", value).apply()
    override var water: Boolean
      get() = p.getBoolean("meals_water", false)
      set(value) = p.edit().putBoolean("meals_water", value).apply()
    override var counted: Boolean
      get() = p.getBoolean("meals_counted", false)
      set(value) = p.edit().putBoolean("meals_counted", value).apply()
  }

  /** Brings Health Connect up to the hub's meal log, when he allowed it. Never throws: it is tried again later. */
  suspend fun sync(context: Context, have: Set<String>, budgetMs: Long): Boolean = lock.withLock {
    if (WRITE_FOOD !in have) {
      Kept(context).startOver()
      return@withLock false
    }
    if (!Hub.paired(context)) return@withLock false
    val p = Hub.prefs(context)
    try {
      val shelf = Phone(HealthConnectClient.getOrCreate(context), context.packageName)
      val done = carry({ Hub.post(context, "/v1/health/meals", it) }, shelf, Kept(context), WRITE_WATER in have, budgetMs)
      p.edit().remove("meals_error").apply()
      done
    } catch (e: CancellationException) {
      throw e
    } catch (e: Exception) {
      p.edit().putString("meals_error", e.message ?: e.javaClass.simpleName).apply()
      false
    }
  }
}
