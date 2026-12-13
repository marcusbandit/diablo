package com.marcusrosado.diablo.health

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.records.ActiveCaloriesBurnedRecord
import androidx.health.connect.client.records.BloodPressureRecord
import androidx.health.connect.client.records.BodyFatRecord
import androidx.health.connect.client.records.DistanceRecord
import androidx.health.connect.client.records.ExerciseSessionRecord
import androidx.health.connect.client.records.FloorsClimbedRecord
import androidx.health.connect.client.records.HeartRateRecord
import androidx.health.connect.client.records.HeartRateVariabilityRmssdRecord
import androidx.health.connect.client.records.HeightRecord
import androidx.health.connect.client.records.HydrationRecord
import androidx.health.connect.client.records.NutritionRecord
import androidx.health.connect.client.records.OxygenSaturationRecord
import androidx.health.connect.client.records.Record
import androidx.health.connect.client.records.RespiratoryRateRecord
import androidx.health.connect.client.records.RestingHeartRateRecord
import androidx.health.connect.client.records.SleepSessionRecord
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.records.TotalCaloriesBurnedRecord
import androidx.health.connect.client.records.Vo2MaxRecord
import androidx.health.connect.client.records.WeightRecord
import androidx.health.connect.client.records.metadata.DataOrigin
import androidx.health.connect.client.records.metadata.Metadata
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import androidx.health.connect.client.units.Energy
import androidx.health.connect.client.units.Length
import androidx.health.connect.client.units.Mass
import androidx.health.connect.client.units.Percentage
import androidx.health.connect.client.units.Pressure
import androidx.health.connect.client.units.Volume
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.ZonedDateTime

/**
 * Debug builds only: writes a made-up day and a made-up night to Health Connect on the emulator, so
 * the numbers can be followed from Health Connect to the hub. Grant the write permissions with
 * pm grant first, then
 *   adb shell am broadcast -n com.marcusrosado.diablo.next/com.marcusrosado.diablo.health.SeedReceiver \
 *     --ei total 1850 --ei active 520 --ei steps 8400 --ei run 35 --ei sleep 7
 * Add --es hub http://localhost:8083 --ez sync true to point the app at a test hub and send at once,
 * and --ez skip true to send without writing anything.
 *
 * Food as if another app wrote it, for the meal log: --ez skip true --es food "Example soup" --ei kcal 320
 * --ei ago 60 (minutes) with --es key soup, the same key again to change it, and --es drop soup to delete it.
 * --es forget 12 deletes the record of the hub's meal 12, the way he could in Health Connect.
 * --ez foods true logs every nutrition and hydration record there is.
 */
class SeedReceiver : BroadcastReceiver() {
  override fun onReceive(context: Context, intent: Intent) {
    val pending = goAsync()
    val total = intent.getIntExtra("total", 1850).toDouble()
    val active = intent.getIntExtra("active", 520).toDouble()
    val steps = intent.getIntExtra("steps", 8400).toLong()
    val run = intent.getIntExtra("run", 35).toLong()
    val sleep = intent.getIntExtra("sleep", 7).toLong()
    val hub = intent.getStringExtra("hub")
    val token = intent.getStringExtra("token")
    val write = !intent.getBooleanExtra("skip", false)
    CoroutineScope(Dispatchers.IO).launch {
      try {
        val now = ZonedDateTime.now()
        val (start, _) = Health.day(now)
        val begin = start.toInstant()
        val end = now.minusMinutes(1).toInstant()
        val offset = now.offset
        val runEnd = now.minusMinutes(30)
        val runStart = runEnd.minusMinutes(run)
        val wake = start.plusHours(2)
        val bed = wake.minusHours(sleep)
        val metadata = Metadata.manualEntry()
        val stage = { from: ZonedDateTime, to: ZonedDateTime, kind: Int -> SleepSessionRecord.Stage(from.toInstant(), to.toInstant(), kind) }
        val third = (sleep * 20).toLong()
        val beats = (0 until 12).map { HeartRateRecord.Sample(runStart.plusMinutes(it * 3L).toInstant(), 120L + it * 3) }
        if (hub != null) {
          Hub.save(context, listOf(hub), token ?: "test")
          Log.i("DiabloHealth", "hub set")
        }
        if (write) HealthConnectClient.getOrCreate(context).insertRecords(
          listOf<Record>(
            TotalCaloriesBurnedRecord(begin, offset, end, offset, Energy.kilocalories(total), metadata),
            ActiveCaloriesBurnedRecord(begin, offset, end, offset, Energy.kilocalories(active), metadata),
            StepsRecord(begin, offset, end, offset, steps, metadata),
            DistanceRecord(begin, offset, end, offset, Length.meters(steps * 0.74), metadata),
            FloorsClimbedRecord(begin, offset, end, offset, 6.0, metadata),
            HydrationRecord(begin, offset, end, offset, Volume.liters(1.2), metadata),
            ExerciseSessionRecord(
              startTime = runStart.toInstant(),
              startZoneOffset = offset,
              endTime = runEnd.toInstant(),
              endZoneOffset = offset,
              metadata = metadata,
              exerciseType = ExerciseSessionRecord.EXERCISE_TYPE_RUNNING,
              title = "Evening run",
            ),
            HeartRateRecord(runStart.toInstant(), offset, runEnd.toInstant(), offset, beats, metadata),
            SleepSessionRecord(
              startTime = bed.toInstant(),
              startZoneOffset = offset,
              endTime = wake.toInstant(),
              endZoneOffset = offset,
              metadata = metadata,
              title = "Night",
              stages = listOf(
                stage(bed, bed.plusMinutes(third), SleepSessionRecord.STAGE_TYPE_LIGHT),
                stage(bed.plusMinutes(third), bed.plusMinutes(third * 2), SleepSessionRecord.STAGE_TYPE_DEEP),
                stage(bed.plusMinutes(third * 2), wake, SleepSessionRecord.STAGE_TYPE_REM),
              ),
            ),
            RestingHeartRateRecord(time = wake.toInstant(), zoneOffset = offset, beatsPerMinute = 58, metadata = metadata),
            HeartRateVariabilityRmssdRecord(time = wake.toInstant(), zoneOffset = offset, heartRateVariabilityMillis = 42.0, metadata = metadata),
            OxygenSaturationRecord(time = wake.toInstant(), zoneOffset = offset, percentage = Percentage(97.0), metadata = metadata),
            RespiratoryRateRecord(time = wake.toInstant(), zoneOffset = offset, rate = 14.5, metadata = metadata),
            WeightRecord(time = begin, zoneOffset = offset, weight = Mass.kilograms(72.5), metadata = metadata),
            HeightRecord(time = begin, zoneOffset = offset, height = Length.meters(1.78), metadata = metadata),
            BodyFatRecord(time = begin, zoneOffset = offset, percentage = Percentage(18.0), metadata = metadata),
            BloodPressureRecord(time = begin, zoneOffset = offset, systolic = Pressure.millimetersOfMercury(118.0), diastolic = Pressure.millimetersOfMercury(76.0), metadata = metadata),
            Vo2MaxRecord(time = begin, zoneOffset = offset, vo2MillilitersPerMinuteKilogram = 46.0, measurementMethod = Vo2MaxRecord.MEASUREMENT_METHOD_OTHER, metadata = metadata),
            NutritionRecord(
              startTime = begin,
              startZoneOffset = offset,
              endTime = end,
              endZoneOffset = offset,
              metadata = metadata,
              name = "Example lunch",
              energy = Energy.kilocalories(640.0),
              protein = Mass.grams(32.0),
              totalCarbohydrate = Mass.grams(70.0),
              totalFat = Mass.grams(22.0),
            ),
          ),
        )
        food(context, intent, now)
        if (write) Log.i("DiabloHealth", "seeded a day and a $sleep hour night")
        if (intent.getBooleanExtra("meals", false)) {
          Log.i("DiabloHealth", "meals written ${Health.syncMeals(context)} error=${Hub.prefs(context).getString("meals_error", null)}")
        }
        if (intent.getBooleanExtra("foods", false)) foods(context)
        if (intent.getBooleanExtra("sync", false)) {
          val sent = Health.sync(context, 60_000)
          Log.i("DiabloHealth", "sync sent=${sent?.get("sent")} backfill=${sent?.get("backfill_left")} error=${Hub.prefs(context).getString("last_error", null)}")
          val phone = Phone.send(context, 0)
          Log.i("DiabloHealth", "phone report ${phone != null}")
        }
      } catch (e: Exception) {
        Log.e("DiabloHealth", "seeding failed", e)
      } finally {
        pending.finish()
      }
    }
  }

  private suspend fun food(context: Context, intent: Intent, now: ZonedDateTime) {
    val hc = HealthConnectClient.getOrCreate(context)
    intent.getStringExtra("drop")?.let { hc.deleteRecords(NutritionRecord::class, emptyList(), listOf("test-$it")) }
    intent.getStringExtra("forget")?.let { hc.deleteRecords(NutritionRecord::class, emptyList(), listOf("diablo-meal-$it")) }
    val name = intent.getStringExtra("food") ?: return
    val start = now.minusMinutes(intent.getIntExtra("ago", 60).toLong())
    hc.insertRecords(
      listOf(
        NutritionRecord(
          startTime = start.toInstant(),
          startZoneOffset = start.offset,
          endTime = start.plusMinutes(1).toInstant(),
          endZoneOffset = start.offset,
          metadata = Metadata.manualEntry(clientRecordId = "test-" + (intent.getStringExtra("key") ?: name), clientRecordVersion = System.currentTimeMillis()),
          name = name,
          energy = if (intent.hasExtra("kcal")) Energy.kilocalories(intent.getIntExtra("kcal", 0).toDouble()) else null,
        ),
      ),
    )
  }

  private suspend fun foods(context: Context) {
    val hc = HealthConnectClient.getOrCreate(context)
    val all = TimeRangeFilter.after(Instant.EPOCH)
    for (r in hc.readRecords(ReadRecordsRequest(NutritionRecord::class, all)).records) {
      Log.i("DiabloHealth", "food ${r.metadata.clientRecordId} v${r.metadata.clientRecordVersion} ${r.startTime} ${r.name} meal=${r.mealType} kcal=${r.energy?.inKilocalories} protein=${r.protein?.inGrams}")
    }
    for (r in hc.readRecords(ReadRecordsRequest(HydrationRecord::class, all, setOf(DataOrigin(context.packageName)))).records) {
      Log.i("DiabloHealth", "water ${r.metadata.clientRecordId} ${r.startTime} ${r.volume.inLiters} l")
    }
  }
}
