package com.marcusrosado.diablo.watch

import android.content.Context
import com.google.android.gms.tasks.Tasks
import com.google.android.gms.wearable.CapabilityClient
import com.google.android.gms.wearable.Wearable
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * Asks the phone app, already paired with the hub, for a pairing link over the Wearable Data
 * Layer, so the watch pairs with no typing. The phone app answers on /diablo/pair
 * (app/modules/diablo-phone, WatchPairService). Both apps must be signed with the same key.
 * Blocks: call it off the main thread.
 */
class PhoneBridge(private val context: Context) {
    sealed interface Answer {
        /** secret: what only the hub, the phone and this watch know, when the hub makes one. */
        data class Link(val link: String, val secret: String? = null) : Answer
        /** No phone with the Diablo app is in reach. */
        data object NoPhone : Answer
        /** The phone app is there but not paired itself. */
        data object Unpaired : Answer
        /** The phone app is paired but could not reach the hub. */
        data object Away : Answer
    }

    fun ask(): Answer {
        val nodes = try {
            Tasks.await(
                Wearable.getCapabilityClient(context).getCapability(CAPABILITY, CapabilityClient.FILTER_REACHABLE),
                FIND_S, TimeUnit.SECONDS,
            ).nodes
        } catch (_: Exception) {
            return Answer.NoPhone
        }
        val node = nodes.sortedBy { if (it.isNearby) 0 else 1 }.firstOrNull() ?: return Answer.NoPhone
        val bytes = try {
            Tasks.await(Wearable.getMessageClient(context).sendRequest(node.id, PATH, ByteArray(0)), ASK_S, TimeUnit.SECONDS)
        } catch (_: Exception) {
            return Answer.NoPhone
        }
        return parse(bytes)
    }

    companion object {
        const val CAPABILITY = "diablo_phone_pair"
        const val PATH = "/diablo/pair"
        private const val FIND_S = 8L
        private const val ASK_S = 40L

        fun parse(bytes: ByteArray?): Answer {
            val out = try {
                JSONObject(bytes?.toString(Charsets.UTF_8).orEmpty())
            } catch (_: Exception) {
                return Answer.NoPhone
            }
            val link = out.optString("link")
            if (link.startsWith("diablo://pair")) return Answer.Link(link, out.optString("secret").ifBlank { null })
            return when (out.optString("error")) {
                "unpaired" -> Answer.Unpaired
                "away" -> Answer.Away
                else -> Answer.NoPhone
            }
        }
    }
}
