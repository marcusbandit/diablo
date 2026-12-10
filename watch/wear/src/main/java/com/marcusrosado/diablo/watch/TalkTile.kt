package com.marcusrosado.diablo.watch

import android.content.Context
import androidx.wear.protolayout.ActionBuilders
import androidx.wear.protolayout.ModifiersBuilders
import androidx.wear.protolayout.ResourceBuilders
import androidx.wear.protolayout.TimelineBuilders
import androidx.wear.protolayout.material3.materialScope
import androidx.wear.protolayout.material3.primaryLayout
import androidx.wear.protolayout.material3.text
import androidx.wear.protolayout.material3.textEdgeButton
import androidx.wear.protolayout.material3.icon
import androidx.wear.protolayout.material3.iconButton
import androidx.wear.protolayout.types.layoutString
import androidx.wear.tiles.RequestBuilders
import androidx.wear.tiles.TileBuilders
import androidx.wear.tiles.TileService
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture

/** A tile with one big Talk button, and how many questions wait on him. */
class TalkTile : TileService() {
    override fun onTileRequest(requestParams: RequestBuilders.TileRequest): ListenableFuture<TileBuilders.Tile> {
        val waiting = Store(this).waiting
        val talk = launch(this)
        val layout = materialScope(this, requestParams.deviceConfiguration) {
            primaryLayout(
                titleSlot = { text(getString(R.string.app_name).layoutString) },
                mainSlot = {
                    iconButton(
                        onClick = talk,
                        iconContent = { icon(MIC) },
                        width = androidx.wear.protolayout.DimensionBuilders.expand(),
                        height = androidx.wear.protolayout.DimensionBuilders.expand(),
                    )
                },
                bottomSlot = {
                    textEdgeButton(
                        onClick = talk,
                        labelContent = {
                            text(
                                (if (waiting > 0) getString(R.string.tile_waiting, waiting) else getString(R.string.tile_talk)).layoutString,
                            )
                        },
                    )
                },
            )
        }
        val tile = TileBuilders.Tile.Builder()
            .setResourcesVersion(RESOURCES)
            .setFreshnessIntervalMillis(15 * 60_000L)
            .setTileTimeline(TimelineBuilders.Timeline.fromLayoutElement(layout))
            .build()
        return Futures.immediateFuture(tile)
    }

    override fun onTileResourcesRequest(requestParams: RequestBuilders.ResourcesRequest): ListenableFuture<ResourceBuilders.Resources> =
        Futures.immediateFuture(
            ResourceBuilders.Resources.Builder()
                .setVersion(RESOURCES)
                .addIdToImageMapping(
                    MIC,
                    ResourceBuilders.ImageResource.Builder()
                        .setAndroidResourceByResId(
                            ResourceBuilders.AndroidImageResourceByResId.Builder().setResourceId(R.drawable.ic_mic).build(),
                        )
                        .build(),
                )
                .build(),
        )

    companion object {
        private const val RESOURCES = "1"
        private const val MIC = "mic"

        fun launch(context: Context): ModifiersBuilders.Clickable =
            ModifiersBuilders.Clickable.Builder()
                .setId("talk")
                .setOnClick(
                    ActionBuilders.LaunchAction.Builder()
                        .setAndroidActivity(
                            ActionBuilders.AndroidActivity.Builder()
                                .setPackageName(context.packageName)
                                .setClassName(MainActivity::class.java.name)
                                .addKeyToExtraMapping(MainActivity.EXTRA_TALK, ActionBuilders.AndroidBooleanExtra.Builder().setValue(true).build())
                                .build(),
                        )
                        .build(),
                )
                .build()
    }
}
