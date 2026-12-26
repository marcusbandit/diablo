package com.marcusrosado.diablo.assist

import android.content.Context
import android.graphics.Canvas
import com.marcusrosado.diablo.face.FaceMood
import com.marcusrosado.diablo.face.FaceRig
import com.marcusrosado.diablo.face.HeadRig
import com.marcusrosado.diablo.face.HeadTable
import com.marcusrosado.diablo.face.OrbLook
import com.marcusrosado.diablo.face.OrbMotion

class LiveHead(private val context: Context, private val who: String) {
    private val rig = FaceRig()
    private val motion = OrbMotion()
    private val art = OrbArt(context)
    private val head = read("faces")?.let { faces -> read("moments")?.let { HeadRig(HeadTable.parse(who, faces, it)) } }

    private fun read(part: String): String? {
        val id = context.resources.getIdentifier("diablo_head_${who}_$part", "raw", context.packageName)
        return if (id == 0) null else context.resources.openRawResource(id).use { it.readBytes().toString(Charsets.UTF_8) }
    }

    fun step(now: Long, mood: FaceMood): Long {
        val next = rig.step(now, mood, null)
        val signal = HeadRig.Signal(if (mood == FaceMood.RESTING) "asleep" else mood.name.lowercase())
        val own = head?.step(now, signal, rig, null) ?: next
        val moving = motion.step(now, mood, OrbLook.awake(mood) || head?.lingering == true)
        return if (moving) now else minOf(next, own)
    }

    fun draw(canvas: Canvas, mood: FaceMood, cx: Float, cy: Float, size: Float) {
        art.draw(canvas, rig, motion, mood, who, cx, cy, size / OrbLook.DISC_AWAKE, head)
    }
}
