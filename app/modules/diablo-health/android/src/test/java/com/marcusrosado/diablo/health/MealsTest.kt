package com.marcusrosado.diablo.health

import androidx.health.connect.client.records.HydrationRecord
import androidx.health.connect.client.records.MealType
import androidx.health.connect.client.records.NutritionRecord
import androidx.health.connect.client.records.Record
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneId

class MealsTest {
  private val zone = ZoneId.of("Europe/Paris")
  private val now = Instant.parse("2026-03-10T20:00:00Z")
  private val noon = Instant.parse("2026-03-10T12:00:00Z")

  private fun change(id: Long, v: Long, fill: JSONObject.() -> Unit = {}): JSONObject =
    JSONObject().put("id", id).put("v", v).put("ts", noon.epochSecond.toDouble()).put("name", "Rice bowl").put("meal", "lunch").apply(fill)

  private fun gone(id: Long, v: Long) = JSONObject().put("id", id).put("v", v).put("gone", true)

  private class Notes : Mark {
    override var after = 0L
    override var water = false
    override var counted = false
  }

  private class Pile : Shelf {
    val food = mutableMapOf<String, NutritionRecord>()
    val water = mutableMapOf<String, HydrationRecord>()
    var writes = 0
    var fails = false
    override suspend fun put(records: List<Record>) {
      if (fails) throw IllegalStateException("no room")
      for (r in records) {
        writes++
        when (r) {
          is NutritionRecord -> food[r.metadata.clientRecordId!!] = r
          is HydrationRecord -> water[r.metadata.clientRecordId!!] = r
        }
      }
    }
    override suspend fun drop(food: List<String>, water: List<String>) {
      food.forEach { this.food.remove(it) }
      water.forEach { this.water.remove(it) }
    }
    override suspend fun held() = food.size
  }

  private class FakeHub(var changes: List<JSONObject>, val page: Int = 2) {
    val asked = mutableListOf<JSONObject>()
    var offline = false
    fun answer(body: JSONObject): JSONObject {
      if (offline) throw IllegalStateException("no hub answered")
      asked += body
      val left = changes.filter { it.getLong("v") > body.getLong("after") }.sortedBy { it.getLong("v") }
      val now = left.take(page)
      return JSONObject().put("changes", JSONArray(now)).put("cursor", now.lastOrNull()?.getLong("v") ?: body.getLong("after")).put("more", left.size > page)
    }
  }

  private fun run(hub: FakeHub, pile: Pile, notes: Notes, water: Boolean = true, budgetMs: Long = 10_000) = runBlocking {
    Meals.carry(hub::answer, pile, notes, water, budgetMs, zone) { now }
  }

  @Test
  fun whatTheHubDoesNotKnowIsLeftOut() {
    val bare = Meals.food(change(1, 5), zone, now)
    assertNull(bare.energy)
    assertNull(bare.protein)
    assertNull(bare.calcium)
    assertEquals("Rice bowl", bare.name)
    assertEquals(MealType.MEAL_TYPE_LUNCH, bare.mealType)
    assertEquals(noon, bare.startTime)
    assertEquals(noon.plusSeconds(60), bare.endTime)
    assertEquals("diablo-meal-1", bare.metadata.clientRecordId)
    assertEquals(5L, bare.metadata.clientRecordVersion)
  }

  @Test
  fun knownValuesAndARealZeroAreWritten() {
    val full = Meals.food(
      change(1, 5) {
        put("kcal", 620)
        put("nutrients", JSONObject().put("protein_g", 24.5).put("fat_g", 0).put("sodium_g", 0.8).put("calcium_g", 900))
      },
      zone, now,
    )
    assertEquals(620.0, full.energy!!.inKilocalories, 0.001)
    assertEquals(24.5, full.protein!!.inGrams, 0.001)
    assertEquals(0.0, full.totalFat!!.inGrams, 0.001)
    assertEquals(0.8, full.sodium!!.inGrams, 0.001)
    assertNull(full.calcium)
    assertNull(full.sugar)
  }

  @Test
  fun aMealLoggedThisSecondStillEndsAfterItStarts() {
    val meal = Meals.food(change(1, 5), zone, noon)
    assertTrue(meal.endTime.isAfter(meal.startTime))
  }

  @Test
  fun theWholeLogGoesOverInPagesAndIsCountedOnce() {
    val hub = FakeHub((1L..5L).map { change(it, 100 + it) })
    val pile = Pile()
    val notes = Notes()
    assertTrue(run(hub, pile, notes))
    assertEquals(5, pile.food.size)
    assertEquals(105L, notes.after)
    assertEquals(5, hub.asked.last().getInt("held"))
    val asks = hub.asked.size
    assertTrue(run(hub, pile, notes))
    assertEquals(asks + 1, hub.asked.size)
    assertEquals(5, pile.writes)
  }

  @Test
  fun startingOverWritesTheSameRecordsOverThemselves() {
    val hub = FakeHub((1L..5L).map { change(it, 100 + it) })
    val pile = Pile()
    run(hub, pile, Notes())
    run(hub, pile, Notes())
    assertEquals(5, pile.food.size)
  }

  @Test
  fun accessTakenAwayAndGivenAgainBringsEveryMealBack() {
    val hub = FakeHub((1L..5L).map { change(it, 100 + it) { put("water_l", 0.5) } })
    val pile = Pile()
    val notes = Notes()
    run(hub, pile, notes)
    pile.food.clear()
    pile.water.clear()
    notes.startOver()
    assertTrue(run(hub, pile, notes))
    assertEquals(5, pile.food.size)
    assertEquals(5, pile.water.size)
    assertEquals(5, hub.asked.last().getInt("held"))
  }

  @Test
  fun correctionsAndRemovalsFollowAfterAnOfflineSpell() {
    val hub = FakeHub(listOf(change(1, 101) { put("kcal", 300) }, change(2, 102)))
    val pile = Pile()
    val notes = Notes()
    run(hub, pile, notes)
    hub.changes = listOf(change(1, 103) { put("kcal", 450) }, gone(2, 104), change(3, 105))
    hub.offline = true
    assertTrue(runCatching { run(hub, pile, notes) }.isFailure)
    assertEquals(102L, notes.after)
    hub.offline = false
    run(hub, pile, notes)
    assertEquals(setOf("diablo-meal-1", "diablo-meal-3"), pile.food.keys)
    assertEquals(450.0, pile.food["diablo-meal-1"]!!.energy!!.inKilocalories, 0.001)
  }

  @Test
  fun aFailedWriteIsTriedAgain() {
    val hub = FakeHub(listOf(change(1, 101)))
    val pile = Pile().apply { fails = true }
    val notes = Notes()
    assertTrue(runCatching { run(hub, pile, notes) }.isFailure)
    assertEquals(0L, notes.after)
    pile.fails = false
    run(hub, pile, notes)
    assertEquals(1, pile.food.size)
  }

  @Test
  fun waterComesAndGoesWithItsDrinkAndWaitsForPermission() {
    val hub = FakeHub(listOf(change(1, 101) { put("water_l", 0.5) }))
    val pile = Pile()
    val notes = Notes()
    run(hub, pile, notes, water = false)
    assertEquals(0, pile.water.size)
    run(hub, pile, notes)
    assertEquals(0.5, pile.water["diablo-water-1"]!!.volume.inLiters, 0.0001)
    hub.changes = listOf(change(1, 102) { put("no_water", true) })
    run(hub, pile, notes)
    assertEquals(0, pile.water.size)
    assertEquals(1, pile.food.size)
  }

  @Test
  fun aRunOutOfTimeGoesOnWhereItStopped() {
    val hub = FakeHub((1L..5L).map { change(it, 100 + it) })
    val pile = Pile()
    val notes = Notes()
    assertFalse(run(hub, pile, notes, budgetMs = -1))
    assertEquals(2, pile.food.size)
    assertTrue(run(hub, pile, notes))
    assertEquals(5, pile.food.size)
  }
}
