package com.marcusrosado.diablo.watch

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.util.Log
import java.net.HttpURLConnection
import java.net.URL

/**
 * The ways out of the watch. The hubs sit on the tailnet, which the watch reaches through the
 * phone's Bluetooth proxy (the phone's VPN carries it) but not over its own Wi-Fi, so every call
 * tries the route that worked last, then the companion proxy, then whatever else is up.
 */
class Net(context: Context) {
    private val cm = context.getSystemService(ConnectivityManager::class.java)

    @Volatile private var last: Route? = null
    private var held: ConnectivityManager.NetworkCallback? = null

    data class Route(val base: String, val network: Network?, val via: String)

    /** Keeps the phone's Bluetooth proxy up while the app is on screen. */
    fun hold() {
        if (held != null) return
        val callback = object : ConnectivityManager.NetworkCallback() {}
        val request = NetworkRequest.Builder()
            .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            .addTransportType(NetworkCapabilities.TRANSPORT_BLUETOOTH)
            .build()
        try {
            cm.requestNetwork(request, callback)
            held = callback
        } catch (e: RuntimeException) {
            Log.w(TAG, "no bluetooth request: ${e.message}")
        }
    }

    fun release() {
        held?.let { runCatching { cm.unregisterNetworkCallback(it) } }
        held = null
    }

    private fun via(network: Network?): String {
        if (network == null) return "default"
        val caps = cm.getNetworkCapabilities(network) ?: return "gone"
        return when {
            caps.hasTransport(NetworkCapabilities.TRANSPORT_BLUETOOTH) -> "phone"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN) -> "vpn"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "wifi"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "mobile"
            else -> "other"
        }
    }

    @Suppress("DEPRECATION")
    private fun networks(): List<Network?> {
        val up = cm.allNetworks.filter { n ->
            cm.getNetworkCapabilities(n)?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true
        }
        val phone = up.filter { via(it) == "phone" }
        val vpn = up.filter { via(it) == "vpn" }
        return vpn + phone + listOf(null) + (up - phone.toSet() - vpn.toSet())
    }

    fun routes(bases: List<String>): List<Route> {
        val all = buildList {
            last?.takeIf { it.base in bases }?.let { add(it) }
            for (base in bases) for (n in networks()) add(Route(base, n, via(n)))
        }
        return all.distinctBy { it.base to it.network }
    }

    fun open(route: Route, path: String): HttpURLConnection {
        val url = URL(route.base + path)
        val conn = (route.network?.openConnection(url) ?: url.openConnection()) as HttpURLConnection
        conn.connectTimeout = CONNECT_MS
        return conn
    }

    fun worked(route: Route) {
        last = route
    }

    fun reset() {
        last = null
    }

    fun forget(route: Route) {
        if (last == route) last = null
    }

    val current: Route? get() = last

    companion object {
        const val TAG = "DiabloWatch"
        const val CONNECT_MS = 3500
    }
}
