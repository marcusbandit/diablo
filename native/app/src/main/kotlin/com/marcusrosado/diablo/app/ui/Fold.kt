package com.marcusrosado.diablo.app.ui

import android.app.Activity
import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.window.layout.FoldingFeature
import androidx.window.layout.WindowInfoTracker
import androidx.window.layout.WindowLayoutInfo

enum class Seam { NONE, UPRIGHT, LEVEL }

data class Fold(val seam: Seam = Seam.NONE, val start: Int = 0, val end: Int = 0, val bent: Boolean = false)

val LocalFold = staticCompositionLocalOf { Fold() }

private const val FLAT_FROM = 170f

@Composable
fun rememberFold(activity: Activity): Fold {
    val info by remember(activity) { WindowInfoTracker.getOrCreate(activity).windowLayoutInfo(activity) }.collectAsState(WindowLayoutInfo(emptyList()))
    val angle = rememberHinge(activity)
    val feature = info.displayFeatures.filterIsInstance<FoldingFeature>().firstOrNull() ?: return Fold()
    val upright = feature.orientation == FoldingFeature.Orientation.VERTICAL
    val bent = feature.state == FoldingFeature.State.HALF_OPENED || (angle > 0f && angle < FLAT_FROM)
    return feature.bounds.let { b -> if (upright) Fold(Seam.UPRIGHT, b.left, b.right, bent) else Fold(Seam.LEVEL, b.top, b.bottom, bent) }
}

@Composable
private fun rememberHinge(context: Context): Float {
    var angle by remember { mutableFloatStateOf(180f) }
    DisposableEffect(context) {
        val sensors = context.getSystemService(SensorManager::class.java)
        val hinge = sensors?.getDefaultSensor(Sensor.TYPE_HINGE_ANGLE)
        val listener = object : SensorEventListener {
            override fun onSensorChanged(event: SensorEvent) {
                angle = event.values[0]
            }

            override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit
        }
        if (hinge != null) sensors.registerListener(listener, hinge, SensorManager.SENSOR_DELAY_NORMAL)
        onDispose { sensors?.unregisterListener(listener) }
    }
    return angle
}
