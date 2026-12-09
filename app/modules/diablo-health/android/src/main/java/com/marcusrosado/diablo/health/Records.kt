@file:OptIn(ExperimentalMindfulnessSessionApi::class)

package com.marcusrosado.diablo.health

import androidx.health.connect.client.HealthConnectFeatures
import androidx.health.connect.client.feature.ExperimentalMindfulnessSessionApi
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.ActiveCaloriesBurnedRecord
import androidx.health.connect.client.records.BasalBodyTemperatureRecord
import androidx.health.connect.client.records.BasalMetabolicRateRecord
import androidx.health.connect.client.records.BloodGlucoseRecord
import androidx.health.connect.client.records.BloodPressureRecord
import androidx.health.connect.client.records.BodyFatRecord
import androidx.health.connect.client.records.BodyTemperatureMeasurementLocation
import androidx.health.connect.client.records.BodyTemperatureRecord
import androidx.health.connect.client.records.BodyWaterMassRecord
import androidx.health.connect.client.records.BoneMassRecord
import androidx.health.connect.client.records.CervicalMucusRecord
import androidx.health.connect.client.records.CyclingPedalingCadenceRecord
import androidx.health.connect.client.records.DistanceRecord
import androidx.health.connect.client.records.ElevationGainedRecord
import androidx.health.connect.client.records.ExerciseRouteResult
import androidx.health.connect.client.records.ExerciseSessionRecord
import androidx.health.connect.client.records.FloorsClimbedRecord
import androidx.health.connect.client.records.HeartRateRecord
import androidx.health.connect.client.records.HeartRateVariabilityRmssdRecord
import androidx.health.connect.client.records.HeightRecord
import androidx.health.connect.client.records.HydrationRecord
import androidx.health.connect.client.records.IntermenstrualBleedingRecord
import androidx.health.connect.client.records.LeanBodyMassRecord
import androidx.health.connect.client.records.MealType
import androidx.health.connect.client.records.MenstruationFlowRecord
import androidx.health.connect.client.records.MenstruationPeriodRecord
import androidx.health.connect.client.records.MindfulnessSessionRecord
import androidx.health.connect.client.records.NutritionRecord
import androidx.health.connect.client.records.OvulationTestRecord
import androidx.health.connect.client.records.OxygenSaturationRecord
import androidx.health.connect.client.records.PlannedExerciseSessionRecord
import androidx.health.connect.client.records.PowerRecord
import androidx.health.connect.client.records.Record
import androidx.health.connect.client.records.RespiratoryRateRecord
import androidx.health.connect.client.records.RestingHeartRateRecord
import androidx.health.connect.client.records.SexualActivityRecord
import androidx.health.connect.client.records.SkinTemperatureRecord
import androidx.health.connect.client.records.SleepSessionRecord
import androidx.health.connect.client.records.SpeedRecord
import androidx.health.connect.client.records.StepsCadenceRecord
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.records.TotalCaloriesBurnedRecord
import androidx.health.connect.client.records.Vo2MaxRecord
import androidx.health.connect.client.records.WeightRecord
import androidx.health.connect.client.records.WheelchairPushesRecord
import androidx.health.connect.client.units.Mass
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneOffset
import kotlin.reflect.KClass

/** One Health Connect record type as the hub names it, and how a record of it becomes JSON. */
class Kind(val key: String, val type: KClass<out Record>, val feature: Int?, val fill: (Record, JSONObject) -> Unit) {
  val permission: String = HealthPermission.getReadPermission(type)
}

/** Every record type Health Connect 1.1 offers, read only, in the units the hub's contract fixes. */
object Records {
  private const val MAX_ROUTE = 600

  private inline fun <reified T : Record> k(key: String, feature: Int? = null, crossinline fill: (T, JSONObject) -> Unit): Kind? =
    try {
      Kind(key, T::class, feature) { r, o -> fill(r as T, o) }
    } catch (_: Exception) {
      null
    }

  private fun sec(t: Instant): Double = t.toEpochMilli() / 1000.0

  private fun name(map: Map<Int, String>, value: Int): String = (map[value] ?: "unknown").replace('_', ' ')

  private fun JSONObject.mass(key: String, m: Mass?) {
    if (m != null) put(key, m.inGrams)
  }

  private fun JSONObject.named(key: String, text: String?) {
    if (!text.isNullOrBlank()) put(key, text.take(300))
  }

  private fun samples(items: List<Pair<Instant, Double>>): JSONArray = JSONArray().also { out ->
    for ((t, v) in items) out.put(JSONArray().put(t.epochSecond).put(v))
  }

  val ALL: List<Kind> = listOfNotNull(
    k<StepsRecord>("steps") { r, o -> o.put("count", r.count) },
    k<DistanceRecord>("distance") { r, o -> o.put("m", r.distance.inMeters) },
    k<FloorsClimbedRecord>("floors") { r, o -> o.put("floors", r.floors) },
    k<ElevationGainedRecord>("elevation") { r, o -> o.put("m", r.elevation.inMeters) },
    k<ActiveCaloriesBurnedRecord>("active_calories") { r, o -> o.put("kcal", r.energy.inKilocalories) },
    k<TotalCaloriesBurnedRecord>("total_calories") { r, o -> o.put("kcal", r.energy.inKilocalories) },
    k<WheelchairPushesRecord>("wheelchair_pushes") { r, o -> o.put("count", r.count) },
    k<HydrationRecord>("hydration") { r, o -> o.put("l", r.volume.inLiters) },
    k<ExerciseSessionRecord>("exercise") { r, o ->
      o.put("type", name(ExerciseSessionRecord.EXERCISE_TYPE_INT_TO_STRING_MAP, r.exerciseType))
      o.named("title", r.title)
      o.named("notes", r.notes)
      if (r.segments.isNotEmpty()) {
        o.put("segments", JSONArray().also { out ->
          for (s in r.segments.take(200)) {
            out.put(JSONObject().put("type", "segment ${s.segmentType}").put("start", sec(s.startTime)).put("end", sec(s.endTime)).put("reps", s.repetitions))
          }
        })
      }
      if (r.laps.isNotEmpty()) {
        o.put("laps", JSONArray().also { out ->
          for (l in r.laps.take(200)) {
            out.put(JSONObject().put("start", sec(l.startTime)).put("end", sec(l.endTime)).put("m", l.length?.inMeters ?: JSONObject.NULL))
          }
        })
      }
      when (val route = r.exerciseRouteResult) {
        is ExerciseRouteResult.Data -> {
          val points = route.exerciseRoute.route
          val step = maxOf(1, (points.size + MAX_ROUTE - 1) / MAX_ROUTE)
          o.put("route", JSONArray().also { out ->
            points.filterIndexed { i, _ -> i % step == 0 }.forEach { p ->
              out.put(JSONArray().put(p.time.epochSecond).put(p.latitude).put(p.longitude).put(p.altitude?.inMeters ?: JSONObject.NULL))
            }
          })
          o.put("route_status", "ok")
        }
        is ExerciseRouteResult.ConsentRequired -> o.put("route_status", "consent")
        else -> o.put("route_status", "none")
      }
    },
    k<PlannedExerciseSessionRecord>("planned_exercise", HealthConnectFeatures.FEATURE_PLANNED_EXERCISE) { r, o ->
      o.put("type", name(ExerciseSessionRecord.EXERCISE_TYPE_INT_TO_STRING_MAP, r.exerciseType))
      o.named("title", r.title)
      o.named("notes", r.notes)
      o.put("minutes", (r.endTime.toEpochMilli() - r.startTime.toEpochMilli()) / 60000.0)
    },
    k<SleepSessionRecord>("sleep") { r, o ->
      o.named("title", r.title)
      o.named("notes", r.notes)
      o.put("stages", JSONArray().also { out ->
        for (s in r.stages.take(400)) {
          out.put(JSONObject().put("stage", (SleepSessionRecord.STAGE_TYPE_INT_TO_STRING_MAP[s.stage] ?: "unknown")).put("start", sec(s.startTime)).put("end", sec(s.endTime)))
        }
      })
    },
    k<MindfulnessSessionRecord>("mindfulness", HealthConnectFeatures.FEATURE_MINDFULNESS_SESSION) { r, o ->
      o.put("type", name(MindfulnessSessionRecord.MINDFULNESS_SESSION_TYPE_INT_TO_STRING_MAP, r.mindfulnessSessionType))
      o.named("title", r.title)
      o.named("notes", r.notes)
    },
    k<HeartRateRecord>("heart_rate") { r, o -> o.put("samples", samples(r.samples.map { it.time to it.beatsPerMinute.toDouble() })) },
    k<SpeedRecord>("speed") { r, o -> o.put("samples", samples(r.samples.map { it.time to it.speed.inMetersPerSecond })) },
    k<PowerRecord>("power") { r, o -> o.put("samples", samples(r.samples.map { it.time to it.power.inWatts })) },
    k<StepsCadenceRecord>("steps_cadence") { r, o -> o.put("samples", samples(r.samples.map { it.time to it.rate })) },
    k<CyclingPedalingCadenceRecord>("cycling_cadence") { r, o -> o.put("samples", samples(r.samples.map { it.time to it.revolutionsPerMinute })) },
    k<SkinTemperatureRecord>("skin_temperature", HealthConnectFeatures.FEATURE_SKIN_TEMPERATURE) { r, o ->
      r.baseline?.let { o.put("baseline", it.inCelsius) }
      o.put("samples", samples(r.deltas.map { it.time to it.delta.inCelsius }))
    },
    k<RestingHeartRateRecord>("resting_heart_rate") { r, o -> o.put("bpm", r.beatsPerMinute) },
    k<HeartRateVariabilityRmssdRecord>("hrv") { r, o -> o.put("ms", r.heartRateVariabilityMillis) },
    k<OxygenSaturationRecord>("spo2") { r, o -> o.put("pct", r.percentage.value) },
    k<RespiratoryRateRecord>("respiratory_rate") { r, o -> o.put("rpm", r.rate) },
    k<BodyTemperatureRecord>("body_temperature") { r, o ->
      o.put("c", r.temperature.inCelsius)
      o.put("location", name(BodyTemperatureMeasurementLocation.MEASUREMENT_LOCATION_INT_TO_STRING_MAP, r.measurementLocation))
    },
    k<BasalBodyTemperatureRecord>("basal_body_temperature") { r, o ->
      o.put("c", r.temperature.inCelsius)
      o.put("location", name(BodyTemperatureMeasurementLocation.MEASUREMENT_LOCATION_INT_TO_STRING_MAP, r.measurementLocation))
    },
    k<WeightRecord>("weight") { r, o -> o.put("kg", r.weight.inKilograms) },
    k<HeightRecord>("height") { r, o -> o.put("m", r.height.inMeters) },
    k<BodyFatRecord>("body_fat") { r, o -> o.put("pct", r.percentage.value) },
    k<LeanBodyMassRecord>("lean_mass") { r, o -> o.put("kg", r.mass.inKilograms) },
    k<BoneMassRecord>("bone_mass") { r, o -> o.put("kg", r.mass.inKilograms) },
    k<BodyWaterMassRecord>("body_water") { r, o -> o.put("kg", r.mass.inKilograms) },
    k<BasalMetabolicRateRecord>("bmr") { r, o -> o.put("kcal_day", r.basalMetabolicRate.inKilocaloriesPerDay) },
    k<Vo2MaxRecord>("vo2_max") { r, o ->
      o.put("ml_kg_min", r.vo2MillilitersPerMinuteKilogram)
      o.put("method", name(Vo2MaxRecord.MEASUREMENT_METHOD_INT_TO_STRING_MAP, r.measurementMethod))
    },
    k<BloodPressureRecord>("blood_pressure") { r, o ->
      o.put("sys", r.systolic.inMillimetersOfMercury)
      o.put("dia", r.diastolic.inMillimetersOfMercury)
      o.put("position", name(BloodPressureRecord.BODY_POSITION_INT_TO_STRING_MAP, r.bodyPosition))
      o.put("location", name(BloodPressureRecord.MEASUREMENT_LOCATION_INT_TO_STRING_MAP, r.measurementLocation))
    },
    k<BloodGlucoseRecord>("blood_glucose") { r, o ->
      o.put("mmol_l", r.level.inMillimolesPerLiter)
      o.put("specimen", name(BloodGlucoseRecord.SPECIMEN_SOURCE_INT_TO_STRING_MAP, r.specimenSource))
      o.put("meal", name(MealType.MEAL_TYPE_INT_TO_STRING_MAP, r.mealType))
      o.put("relation", name(BloodGlucoseRecord.RELATION_TO_MEAL_INT_TO_STRING_MAP, r.relationToMeal))
    },
    k<NutritionRecord>("nutrition") { r, o ->
      o.named("name", r.name)
      o.put("meal", name(MealType.MEAL_TYPE_INT_TO_STRING_MAP, r.mealType))
      o.put("nutrients", JSONObject().also { n ->
        r.energy?.let { n.put("energy_kcal", it.inKilocalories) }
        r.energyFromFat?.let { n.put("energy_from_fat_kcal", it.inKilocalories) }
        n.mass("protein_g", r.protein)
        n.mass("carbs_g", r.totalCarbohydrate)
        n.mass("fat_g", r.totalFat)
        n.mass("saturated_fat_g", r.saturatedFat)
        n.mass("unsaturated_fat_g", r.unsaturatedFat)
        n.mass("monounsaturated_fat_g", r.monounsaturatedFat)
        n.mass("polyunsaturated_fat_g", r.polyunsaturatedFat)
        n.mass("trans_fat_g", r.transFat)
        n.mass("cholesterol_g", r.cholesterol)
        n.mass("sugar_g", r.sugar)
        n.mass("fiber_g", r.dietaryFiber)
        n.mass("sodium_g", r.sodium)
        n.mass("potassium_g", r.potassium)
        n.mass("calcium_g", r.calcium)
        n.mass("iron_g", r.iron)
        n.mass("magnesium_g", r.magnesium)
        n.mass("zinc_g", r.zinc)
        n.mass("phosphorus_g", r.phosphorus)
        n.mass("chloride_g", r.chloride)
        n.mass("chromium_g", r.chromium)
        n.mass("copper_g", r.copper)
        n.mass("iodine_g", r.iodine)
        n.mass("manganese_g", r.manganese)
        n.mass("molybdenum_g", r.molybdenum)
        n.mass("selenium_g", r.selenium)
        n.mass("caffeine_g", r.caffeine)
        n.mass("biotin_g", r.biotin)
        n.mass("folate_g", r.folate)
        n.mass("folic_acid_g", r.folicAcid)
        n.mass("niacin_g", r.niacin)
        n.mass("pantothenic_acid_g", r.pantothenicAcid)
        n.mass("riboflavin_g", r.riboflavin)
        n.mass("thiamin_g", r.thiamin)
        n.mass("vitamin_a_g", r.vitaminA)
        n.mass("vitamin_b6_g", r.vitaminB6)
        n.mass("vitamin_b12_g", r.vitaminB12)
        n.mass("vitamin_c_g", r.vitaminC)
        n.mass("vitamin_d_g", r.vitaminD)
        n.mass("vitamin_e_g", r.vitaminE)
        n.mass("vitamin_k_g", r.vitaminK)
      })
    },
    k<MenstruationPeriodRecord>("menstruation_period") { _, _ -> },
    k<MenstruationFlowRecord>("menstruation_flow") { r, o -> o.put("flow", name(MenstruationFlowRecord.FLOW_TYPE_INT_TO_STRING_MAP, r.flow)) },
    k<IntermenstrualBleedingRecord>("intermenstrual_bleeding") { _, _ -> },
    k<CervicalMucusRecord>("cervical_mucus") { r, o ->
      o.put("appearance", name(CervicalMucusRecord.APPEARANCE_INT_TO_STRING_MAP, r.appearance))
      o.put("sensation", name(CervicalMucusRecord.SENSATION_INT_TO_STRING_MAP, r.sensation))
    },
    k<OvulationTestRecord>("ovulation_test") { r, o -> o.put("result", name(OvulationTestRecord.RESULT_INT_TO_STRING_MAP, r.result)) },
    k<SexualActivityRecord>("sexual_activity") { r, o -> o.put("protection", name(SexualActivityRecord.PROTECTION_USED_INT_TO_STRING_MAP, r.protectionUsed)) },
  )

  val BY_KEY: Map<String, Kind> = ALL.associateBy { it.key }
  val BY_TYPE: Map<KClass<out Record>, Kind> = ALL.associateBy { it.type }

  private fun read(record: Record, getter: String): Any? = try {
    record.javaClass.getMethod(getter).invoke(record)
  } catch (_: Exception) {
    null
  }

  fun encode(kind: Kind, record: Record): JSONObject? {
    val id = record.metadata.id
    if (id.isEmpty()) return null
    val o = JSONObject().put("kind", kind.key).put("id", id)
    val begin = read(record, "getStartTime") as? Instant
    if (begin != null) {
      val end = read(record, "getEndTime") as? Instant ?: return null
      o.put("start", sec(begin)).put("end", sec(end))
      (read(record, "getStartZoneOffset") as? ZoneOffset)?.let { o.put("off", it.totalSeconds) }
    } else {
      val at = read(record, "getTime") as? Instant ?: return null
      o.put("start", sec(at)).put("end", sec(at))
      (read(record, "getZoneOffset") as? ZoneOffset)?.let { o.put("off", it.totalSeconds) }
    }
    record.metadata.dataOrigin.packageName.takeIf { it.isNotEmpty() }?.let { o.put("origin", it.take(100)) }
    kind.fill(record, o)
    return o
  }
}
