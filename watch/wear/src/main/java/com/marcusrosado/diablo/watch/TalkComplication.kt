package com.marcusrosado.diablo.watch

import android.app.PendingIntent
import android.graphics.drawable.Icon
import androidx.wear.watchface.complications.data.ComplicationData
import androidx.wear.watchface.complications.data.ComplicationType
import androidx.wear.watchface.complications.data.MonochromaticImage
import androidx.wear.watchface.complications.data.MonochromaticImageComplicationData
import androidx.wear.watchface.complications.data.PlainComplicationText
import androidx.wear.watchface.complications.data.ShortTextComplicationData
import androidx.wear.watchface.complications.data.SmallImage
import androidx.wear.watchface.complications.data.SmallImageComplicationData
import androidx.wear.watchface.complications.data.SmallImageType
import androidx.wear.watchface.complications.datasource.ComplicationRequest
import androidx.wear.watchface.complications.datasource.SuspendingComplicationDataSourceService

/** Diablo's face on the watch face: a tap starts talking; the short text shows what waits on him. */
class TalkComplication : SuspendingComplicationDataSourceService() {
    private fun tap(): PendingIntent = PendingIntent.getActivity(
        this, 0, MainActivity.talkIntent(this), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    private fun data(type: ComplicationType, waiting: Int): ComplicationData? {
        val label = PlainComplicationText.Builder(getString(R.string.complication_label)).build()
        val face = MonochromaticImage.Builder(Icon.createWithResource(this, R.drawable.face_mono)).build()
        return when (type) {
            ComplicationType.SHORT_TEXT -> ShortTextComplicationData.Builder(
                PlainComplicationText.Builder(if (waiting > 0) waiting.toString() else getString(R.string.tile_talk)).build(),
                label,
            ).setMonochromaticImage(face).setTapAction(tap()).build()
            ComplicationType.MONOCHROMATIC_IMAGE -> MonochromaticImageComplicationData.Builder(face, label)
                .setTapAction(tap()).build()
            ComplicationType.SMALL_IMAGE -> SmallImageComplicationData.Builder(
                SmallImage.Builder(Icon.createWithResource(this, R.mipmap.ic_launcher), SmallImageType.ICON).build(),
                label,
            ).setTapAction(tap()).build()
            else -> null
        }
    }

    override fun getPreviewData(type: ComplicationType): ComplicationData? = data(type, 0)

    override suspend fun onComplicationRequest(request: ComplicationRequest): ComplicationData? =
        data(request.complicationType, Store(this).waiting)
}
