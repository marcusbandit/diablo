package com.marcusrosado.diablo.phone

import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Canvas
import java.io.File

/** Installed apps' icons as small PNGs in the cache, one per package and install, for the hook audit's list. */
object AppIcons {
  private const val SIZE = 96

  @Synchronized
  fun file(context: Context, pkg: String): File? {
    val pm = context.packageManager
    val info = try {
      pm.getPackageInfo(pkg, 0)
    } catch (_: PackageManager.NameNotFoundException) {
      return null
    }
    val dir = File(context.cacheDir, "app-icons").apply { mkdirs() }
    val out = File(dir, "$pkg-${info.lastUpdateTime}.png")
    if (out.exists()) return out
    val icon = try {
      pm.getApplicationIcon(pkg)
    } catch (_: Exception) {
      return null
    }
    val bitmap = Bitmap.createBitmap(SIZE, SIZE, Bitmap.Config.ARGB_8888)
    icon.setBounds(0, 0, SIZE, SIZE)
    icon.draw(Canvas(bitmap))
    dir.listFiles { f -> f.name.startsWith("$pkg-") }?.forEach { it.delete() }
    val temp = File(dir, "${out.name}.tmp")
    temp.outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    bitmap.recycle()
    return if (temp.renameTo(out)) out else null
  }
}
