package com.marcusrosado.diablo.health

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.records.ActiveCaloriesBurnedRecord
import androidx.health.connect.client.records.ExerciseSessionRecord
import androidx.health.connect.client.records.Record
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.records.TotalCaloriesBurnedRecord
import androidx.health.connect.client.records.metadata.Metadata
import androidx.health.connect.client.units.Energy
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import java.time.ZonedDateTime

/**
 * Debug builds only: writes a made-up day to Health Connect on the emulator, so the numbers can be
 * followed from Health Connect to the hub. Grant the write permissions with pm grant first, then
 *   adb shell am broadcast -n com.marcusrosado.diablo.next/com.marcusrosado.diablo.health.SeedReceiver \
 *     --ei total 1850 --ei active 520 --ei steps 8400 --ei run 35
 */
class SeedReceiver : BroadcastReceiver() {
  override fun onReceive(context: Context, intent: Intent) {
    val pending = goAsync()
    val total = intent.getIntExtra("total", 1850).toDouble()
    val active = intent.getIntExtra("active", 520).toDouble()
    val steps = intent.getIntExtra("steps", 8400).toLong()
    val run = intent.getIntExtra("run", 35).toLong()
    CoroutineScope(Dispatchers.IO).launch {
      try {
        val now = ZonedDateTime.now()
        val (start, _) = Health.day(now)
        val begin = start.toInstant()
        val end = now.minusMinutes(1).toInstant()
        val offset = now.offset
        val runEnd = now.minusMinutes(30)
        val runStart = runEnd.minusMinutes(run)
        HealthConnectClient.getOrCreate(context).insertRecords(
          listOf<Record>(
            TotalCaloriesBurnedRecord(begin, offset, end, offset, Energy.kilocalories(total), Metadata.manualEntry()),
            ActiveCaloriesBurnedRecord(begin, offset, end, offset, Energy.kilocalories(active), Metadata.manualEntry()),
            StepsRecord(begin, offset, end, offset, steps, Metadata.manualEntry()),
            ExerciseSessionRecord(
              startTime = runStart.toInstant(),
              startZoneOffset = offset,
              endTime = runEnd.toInstant(),
              endZoneOffset = offset,
              metadata = Metadata.manualEntry(),
              exerciseType = ExerciseSessionRecord.EXERCISE_TYPE_RUNNING,
              title = "Evening run",
            ),
          ),
        )
        Log.i("DiabloHealth", "seeded $total kcal total, $active active, $steps steps, $run min run")
      } catch (e: Exception) {
        Log.e("DiabloHealth", "seeding failed", e)
      } finally {
        pending.finish()
      }
    }
  }
}
