package com.marcusrosado.diablo.watch

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Rect
import android.util.LruCache

/**
 * His drawings (assets/faces at the repo root, copied into the app's assets at build time), cut
 * to the square his face fills and kept as alpha masks at the size they are drawn, so a layer
 * costs a tenth of the decoded picture and any colour can be painted through it.
 */
class FaceArt(private val context: Context) {
    private var side = 0
    private val cache = object : LruCache<String, Bitmap>(CACHE_BYTES) {
        override fun sizeOf(key: String, value: Bitmap) = value.allocationByteCount
    }

    /** The layer at this path, like "horns/2" or "eyes/wide/3", at side pixels, or null if missing. */
    fun get(path: String, px: Int): Bitmap? {
        if (px <= 0) return null
        synchronized(this) {
            if (px != side) {
                cache.evictAll()
                side = px
            }
        }
        cache.get(path)?.let { return it }
        val made = load(path, px) ?: return null
        cache.put(path, made)
        return made
    }

    private fun load(path: String, px: Int): Bitmap? = try {
        val full = context.assets.open("faces/$path.png").use { BitmapFactory.decodeStream(it) }
        full?.let {
            val cut = Bitmap.createBitmap(it, CROP.left, CROP.top, CROP.width(), CROP.height())
            val sized = Bitmap.createScaledBitmap(cut, px, px, true)
            val mask = sized.extractAlpha()
            if (sized !== cut) sized.recycle()
            if (cut !== it) cut.recycle()
            it.recycle()
            mask
        }
    } catch (_: Exception) {
        null
    }

    /** Readies every frame of these layers off the main thread, so the first draw never waits. */
    fun warm(layers: List<String>, px: Int) {
        for (layer in layers) {
            val takes = if (layer.startsWith("mouths/")) FaceRig.MOUTH_TAKES else FaceRig.FRAMES
            for (n in 1..takes) get("$layer/$n", px)
        }
    }

    companion object {
        /** The square of the 512 canvas his horns, eyes and mouth sit in. */
        val CROP = Rect(96, 88, 416, 408)
        private const val CACHE_BYTES = 12 * 1024 * 1024
    }
}
