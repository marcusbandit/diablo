package com.marcusrosado.diablo.watch

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Rect
import android.util.LruCache

/**
 * His drawings (assets/faces at the repo root, copied into the app's assets at build time), cut
 * to the square his face fills and kept as alpha masks at that square's own size, so a layer
 * costs a tenth of the decoded picture, any colour can be painted through it, and the face can
 * grow and shrink without anything being decoded again.
 */
class FaceArt(private val context: Context) {
    private val cache = object : LruCache<String, Bitmap>(CACHE_BYTES) {
        override fun sizeOf(key: String, value: Bitmap) = value.allocationByteCount
    }

    /** The layer at this path, like "horns/2" or "eyes/wide/3", or null if missing. */
    fun get(path: String): Bitmap? {
        cache.get(path)?.let { return it }
        val made = load(path) ?: return null
        cache.put(path, made)
        return made
    }

    private fun load(path: String): Bitmap? = try {
        val full = context.assets.open("faces/$path.png").use { BitmapFactory.decodeStream(it) }
        full?.let {
            val cut = Bitmap.createBitmap(it, CROP.left, CROP.top, CROP.width(), CROP.height())
            val mask = cut.extractAlpha()
            if (cut !== it) cut.recycle()
            it.recycle()
            mask
        }
    } catch (_: Exception) {
        null
    }

    /** Readies every frame of these layers off the main thread, so the first draw never waits. */
    fun warm(layers: List<String>, active: () -> Boolean) {
        for (layer in layers) {
            val takes = if (layer.startsWith("mouths/")) FaceRig.MOUTH_TAKES else FaceRig.FRAMES
            for (n in 1..takes) {
                if (!active()) return
                get("$layer/$n")
            }
        }
    }

    companion object {
        /** The square of the 512 canvas his horns, eyes and mouth sit in. */
        val CROP = Rect(96, 88, 416, 408)
        private const val CACHE_BYTES = 12 * 1024 * 1024
    }
}
