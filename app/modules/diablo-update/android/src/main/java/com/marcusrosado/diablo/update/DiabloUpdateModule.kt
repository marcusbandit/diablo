package com.marcusrosado.diablo.update

import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.security.MessageDigest

/** The app updating itself: what is installed, what a downloaded APK holds, and the installer. */
class DiabloUpdateModule : Module() {
  private val context: Context
    get() = appContext.reactContext ?: throw Exceptions.ReactContextLost()

  override fun definition() = ModuleDefinition {
    Name("DiabloUpdate")

    Function("installed") {
      val info = context.packageManager.getPackageInfo(context.packageName, 0)
      mapOf("package" to info.packageName, "name" to (info.versionName ?: ""), "code" to code(info).toDouble())
    }

    // What an APK on disk is, read by Android itself, so the app never trusts a file name.
    Function("archive") { path: String ->
      val pm = context.packageManager
      val file = path.removePrefix("file://")
      val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) PackageManager.GET_SIGNING_CERTIFICATES else 0
      val info = pm.getPackageArchiveInfo(file, flags) ?: return@Function null
      val mine = signers(pm.getPackageInfo(context.packageName, flags))
      val theirs = signers(info)
      mapOf(
        "package" to info.packageName,
        "name" to (info.versionName ?: ""),
        "code" to code(info).toDouble(),
        "sameSigner" to (theirs.isEmpty() || mine.isEmpty() || theirs == mine),
      )
    }

    // Before Android 8 the yes is one switch for every app, which the installer asks for itself.
    Function("canInstall") {
      Build.VERSION.SDK_INT < Build.VERSION_CODES.O || context.packageManager.canRequestPackageInstalls()
    }

    Function("openInstallSettings") {
      if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
        open(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + context.packageName)))
      } else {
        open(Intent(Settings.ACTION_SECURITY_SETTINGS))
      }
    }

    Function("install") { contentUri: String ->
      val intent = Intent(Intent.ACTION_VIEW)
        .setDataAndType(Uri.parse(contentUri), "application/vnd.android.package-archive")
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
      open(intent)
    }
  }

  private fun code(info: PackageInfo): Long =
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) info.longVersionCode else @Suppress("DEPRECATION") info.versionCode.toLong()

  private fun signers(info: PackageInfo): Set<String> {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) return emptySet()
    val signing = info.signingInfo ?: return emptySet()
    val certs = if (signing.hasMultipleSigners()) signing.apkContentsSigners else signing.signingCertificateHistory
    val sha = MessageDigest.getInstance("SHA-256")
    return certs.orEmpty().map { cert -> sha.digest(cert.toByteArray()).joinToString("") { "%02x".format(it) } }.toSet()
  }

  private fun open(intent: Intent): Boolean {
    val starter = appContext.currentActivity ?: context
    if (starter === context) intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    return try {
      starter.startActivity(intent)
      true
    } catch (_: Exception) {
      false
    }
  }
}
