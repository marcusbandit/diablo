package com.marcusrosado.diablo.watch

import com.marcusrosado.diablo.watch.FaceRig.Mood
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import kotlin.random.Random

class FaceRigTest {
    private val faces = File("../../assets/faces")

    @Test
    fun boilNeverRepeatsAFrame() {
        val random = Random(7)
        var frame = 1
        repeat(200) {
            val next = FaceRig.nextFrame(frame, random)
            assertNotEquals(frame, next)
            assertTrue(next in 1..FaceRig.FRAMES)
            frame = next
        }
    }

    @Test
    fun mouthTakesStayInRange() {
        val random = Random(3)
        var take = 1
        repeat(100) {
            val next = FaceRig.nextTake(take, random)
            assertNotEquals(take, next)
            assertTrue(next in 1..FaceRig.MOUTH_TAKES)
            take = next
        }
    }

    @Test
    fun quietVoiceRestsTheMouth() {
        assertEquals("rest", FaceRig.mouthFor(0f, "open"))
        assertEquals("rest", FaceRig.mouthFor(0.1f, "mid"))
    }

    @Test
    fun loudVoiceOpensTheMouth() {
        val random = Random(1)
        repeat(50) {
            assertTrue(FaceRig.mouthFor(0.9f, "rest", random) in setOf("open", "oo", "mid", "ee"))
        }
    }

    @Test
    fun restingMouthFollowsASidewaysGlance() {
        assertTrue(FaceRig.mouthShift("glance-left") < 0f)
        assertTrue(FaceRig.mouthShift("glance-right") > 0f)
        assertEquals(0f, FaceRig.mouthShift(null))
        assertEquals(0f, FaceRig.mouthShift("expectant"))
    }

    @Test
    fun blinkWinsOverAGlance() {
        assertEquals("closed", FaceRig.eyes(Mood.Listening, "glance-left", blinking = true))
        assertEquals("glance-left", FaceRig.eyes(Mood.Listening, "glance-left", blinking = false))
        assertEquals("wide", FaceRig.eyes(Mood.Listening, null, blinking = false))
    }

    @Test
    fun asleepIsOneWholeDrawing() {
        assertEquals("asleep", FaceRig.whole(Mood.Asleep))
        assertNull(FaceRig.act(Mood.Asleep))
        assertNull(FaceRig.whole(Mood.Talking))
    }

    @Test
    fun everyLayerHasItsDrawings() {
        for (mood in Mood.entries) {
            val layers = FaceRig.whole(mood)?.let { listOf(it) } ?: (listOf("horns") + FaceRig.layersFor(mood))
            for (layer in layers) {
                val takes = if (layer.startsWith("mouths/")) FaceRig.MOUTH_TAKES else FaceRig.FRAMES
                for (n in 1..takes) assertTrue("$layer/$n.png for $mood", File(faces, "$layer/$n.png").exists())
            }
        }
    }

    @Test
    fun phoneAnswersReadAsTheyAreMeant() {
        val link = PhoneBridge.parse("""{"link":"diablo://pair?host=http%3A%2F%2F100.64.0.1%3A8755&code=ABCDEFGH"}""".toByteArray())
        assertTrue(link is PhoneBridge.Answer.Link)
        assertEquals(PhoneBridge.Answer.Unpaired, PhoneBridge.parse("""{"error":"unpaired"}""".toByteArray()))
        assertEquals(PhoneBridge.Answer.Away, PhoneBridge.parse("""{"error":"away"}""".toByteArray()))
        assertEquals(PhoneBridge.Answer.NoPhone, PhoneBridge.parse("not json".toByteArray()))
        assertEquals(PhoneBridge.Answer.NoPhone, PhoneBridge.parse("""{"link":"https://example.com"}""".toByteArray()))
    }
}
