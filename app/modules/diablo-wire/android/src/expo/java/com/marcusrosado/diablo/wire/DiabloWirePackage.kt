package com.marcusrosado.diablo.wire

import android.app.Application
import android.content.Context
import com.facebook.react.modules.network.OkHttpClientFactory
import com.facebook.react.modules.network.OkHttpClientProvider
import expo.modules.core.interfaces.ApplicationLifecycleListener
import expo.modules.core.interfaces.Package

/** Every client React Native and Expo make for the app's own requests asks a hub to prove itself first. */
class DiabloWirePackage : Package {
  override fun createApplicationLifecycleListeners(context: Context): List<ApplicationLifecycleListener> = listOf(
    object : ApplicationLifecycleListener {
      override fun onCreate(application: Application) {
        val proof = hubProof(application)
        OkHttpClientProvider.setOkHttpClientFactory(OkHttpClientFactory {
          OkHttpClientProvider.createClientBuilder(application).addNetworkInterceptor(proof).build()
        })
      }
    },
  )
}
