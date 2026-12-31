package com.marcusrosado.diablo.watch

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.util.Log
import com.marcusrosado.diablo.wire.HubProof
import java.io.File
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Proxy
import java.util.concurrent.TimeUnit
import okhttp3.ConnectionPool
import okhttp3.Dns
import okhttp3.OkHttpClient

/**
 * The ways out of the watch. The hubs sit on the tailnet, which the watch reaches through the
 * phone's Bluetooth proxy (the phone's VPN carries it) but not over its own Wi-Fi, so every call
 * tries the route that worked last, then the companion proxy, then whatever else is up.
 */
@Suppress("DEPRECATION")
class Net(context: Context) {
    private val cm = context.getSystemService(ConnectivityManager::class.java)

    val proof = HubProof(File(context.filesDir, "hub-proof"))
    private val plain = HubProof.client(proof).connectTimeout(CONNECT_MS, TimeUnit.MILLISECONDS).build()
    private val clients = HashMap<Network, OkHttpClient>()

    @Volatile private var last: Route? = null
    private var held: ConnectivityManager.NetworkCallback? = null

    data class Route(val base: String, val network: Network?, val via: String) {
        /** Through the phone, through a VPN, or over https. */
        val near: Boolean get() = via == PHONE || via == VPN || base.startsWith("https://", ignoreCase = true)
    }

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
            caps.hasTransport(NetworkCapabilities.TRANSPORT_BLUETOOTH) -> PHONE
            caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN) -> VPN
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "wifi"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "mobile"
            else -> "other"
        }
    }

    private fun networks(): List<Network?> {
        val up = cm.allNetworks.filter { n ->
            cm.getNetworkCapabilities(n)?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true
        }
        val phone = up.filter { via(it) == PHONE }
        val vpn = up.filter { via(it) == VPN }
        return vpn + phone + listOf(null) + (up - phone.toSet() - vpn.toSet())
    }

    fun routes(bases: List<String>): List<Route> {
        val all = buildList {
            last?.takeIf { it.base in bases }?.let { add(it) }
            for (base in bases) for (n in networks()) add(Route(base, n, via(n)))
        }
        return all.distinctBy { it.base to it.network }
    }

    /** The client for a route. A hub proves itself on every connection before anything goes to it. */
    fun client(route: Route): OkHttpClient {
        val network = route.network ?: return plain
        return synchronized(clients) {
            clients.keys.retainAll(cm.allNetworks.toSet() + network)
            clients.getOrPut(network) {
                plain.newBuilder()
                    .connectionPool(ConnectionPool(4, 4, TimeUnit.SECONDS))
                    .socketFactory(network.socketFactory)
                    .dns(object : Dns {
                        override fun lookup(hostname: String): List<InetAddress> = network.getAllByName(hostname).toList()
                    })
                    .apply { cm.getLinkProperties(network)?.httpProxy?.let { proxy(Proxy(Proxy.Type.HTTP, InetSocketAddress.createUnresolved(it.host, it.port))) } }
                    .build()
            }
        }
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
        const val PHONE = "phone"
        const val VPN = "vpn"
        const val CONNECT_MS = 3500L
    }
}
