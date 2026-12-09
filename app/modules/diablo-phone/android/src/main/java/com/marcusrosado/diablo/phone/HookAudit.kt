package com.marcusrosado.diablo.phone

import android.content.Context
import android.content.pm.ApplicationInfo
import android.content.pm.ComponentInfo
import android.content.pm.LauncherApps
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.content.pm.ProviderInfo
import android.content.pm.ShortcutInfo
import android.content.res.Resources
import android.content.res.XmlResourceParser
import android.os.Build
import android.os.Process
import org.json.JSONArray
import org.json.JSONObject
import org.xmlpull.v1.XmlPullParser
import java.io.File

/**
 * Every installed app's hooks: what other apps may start or call in it (exported activities,
 * services, receivers and providers with their intent filters and the permissions they ask
 * for), its static shortcuts and App Actions capabilities from shortcuts.xml, and its dynamic
 * shortcuts where Android lets this app read them. Intent filters are not in PackageManager, so
 * they come from each app's own compiled AndroidManifest.xml, read through its resources.
 */
object HookAudit {
  private const val ANDROID = "http://schemas.android.com/apk/res/android"
  private const val SHORTCUTS = "android.app.shortcuts"

  private val KINDS = setOf("activity", "activity-alias", "service", "receiver", "provider")

  fun file(context: Context) = File(context.cacheDir, "hooks/audit.json")

  fun run(context: Context, progress: (Int, Int) -> Unit): JSONObject {
    val pm = context.packageManager
    val packages = installed(pm, 0)
    val apps = JSONArray()
    packages.sortedBy { it.packageName }.forEachIndexed { i, base ->
      progress(i, packages.size)
      try {
        app(context, pm, base.packageName)?.let(apps::put)
      } catch (_: Exception) {
      }
    }
    progress(packages.size, packages.size)
    val out = JSONObject()
      .put("generated", System.currentTimeMillis() / 1000)
      .put("device", "${Build.MANUFACTURER} ${Build.MODEL}".trim())
      .put("sdk", Build.VERSION.SDK_INT)
      .put("apps", apps)
    val f = file(context)
    f.parentFile?.mkdirs()
    val tmp = File(f.parentFile, "audit.json.tmp")
    tmp.writeText(out.toString())
    tmp.renameTo(f)
    return out
  }

  @Suppress("DEPRECATION")
  private fun installed(pm: PackageManager, flags: Int): List<PackageInfo> =
    if (Build.VERSION.SDK_INT >= 33) pm.getInstalledPackages(PackageManager.PackageInfoFlags.of(flags.toLong()))
    else pm.getInstalledPackages(flags)

  @Suppress("DEPRECATION")
  private fun info(pm: PackageManager, pkg: String, flags: Int): PackageInfo =
    if (Build.VERSION.SDK_INT >= 33) pm.getPackageInfo(pkg, PackageManager.PackageInfoFlags.of(flags.toLong()))
    else pm.getPackageInfo(pkg, flags)

  private fun app(context: Context, pm: PackageManager, pkg: String): JSONObject? {
    val flags = PackageManager.GET_ACTIVITIES or PackageManager.GET_SERVICES or PackageManager.GET_RECEIVERS or
      PackageManager.GET_PROVIDERS or PackageManager.GET_META_DATA
    val p = try {
      info(pm, pkg, flags)
    } catch (_: Exception) {
      info(pm, pkg, PackageManager.GET_ACTIVITIES or PackageManager.GET_META_DATA)
    }
    val ai = p.applicationInfo ?: return null
    val res = try {
      pm.getResourcesForApplication(ai)
    } catch (_: Exception) {
      null
    }
    val manifest = res?.let { manifest(it, pkg) } ?: Manifest(pkg, emptyMap())
    fun owned(c: ComponentInfo) = c.exported && c.enabled

    val activities = JSONArray()
    val shortcuts = JSONArray()
    val capabilities = JSONArray()
    val readXml = HashSet<Int>()
    p.activities?.filter(::owned)?.forEach { a ->
      activities.put(component(a, manifest, a.permission))
      val xml = a.metaData?.getInt(SHORTCUTS, 0) ?: 0
      if (xml != 0 && res != null && readXml.add(xml)) shortcutsXml(res, xml, shortcuts, capabilities)
    }
    val services = JSONArray().also { list -> p.services?.filter(::owned)?.forEach { list.put(component(it, manifest, it.permission)) } }
    val receivers = JSONArray().also { list -> p.receivers?.filter(::owned)?.forEach { list.put(component(it, manifest, it.permission)) } }
    val providers = JSONArray().also { list -> p.providers?.filter(::owned)?.forEach { list.put(provider(it, manifest)) } }
    val dynamic = dynamicShortcuts(context, pkg, shortcuts)

    return JSONObject()
      .put("package", pkg)
      .put("label", pm.getApplicationLabel(ai).toString())
      .put("version", p.versionName ?: JSONObject.NULL)
      .put("system", (ai.flags and ApplicationInfo.FLAG_SYSTEM) != 0)
      .put("launchable", pm.getLaunchIntentForPackage(pkg) != null)
      .put("activities", activities)
      .put("services", services)
      .put("receivers", receivers)
      .put("providers", providers)
      .put("shortcuts", shortcuts)
      .put("capabilities", capabilities)
      .put("dynamic_shortcuts", dynamic)
  }

  private fun component(c: ComponentInfo, m: Manifest, permission: String?): JSONObject =
    JSONObject()
      .put("name", c.name)
      .put("permission", permission ?: JSONObject.NULL)
      .put("filters", m.filters[c.name] ?: JSONArray())

  private fun provider(p: ProviderInfo, m: Manifest): JSONObject =
    component(p, m, null)
      .put("authority", p.authority ?: JSONObject.NULL)
      .put("read_permission", p.readPermission ?: JSONObject.NULL)
      .put("write_permission", p.writePermission ?: JSONObject.NULL)
      .put("grant_uri", p.grantUriPermissions)

  private class Manifest(val pkg: String, val filters: Map<String, JSONArray>)

  /** Each component's intent filters, keyed by its full class name. */
  private fun manifest(res: Resources, pkg: String): Manifest? {
    val parser = baseManifest(res, pkg) ?: return null
    val filters = HashMap<String, JSONArray>()
    var base = pkg
    var owner: String? = null
    var filter: JSONObject? = null
    try {
      parser.use { x ->
        while (true) {
          val event = x.next()
          if (event == XmlPullParser.END_DOCUMENT) break
          if (event == XmlPullParser.START_TAG) {
            when (x.name) {
              "manifest" -> base = x.getAttributeValue(null, "package") ?: pkg
              in KINDS -> owner = full(base, attr(x, res, android.R.attr.name, "name"))
              "intent-filter" -> if (owner != null) {
                filter = JSONObject()
                  .put("actions", JSONArray())
                  .put("categories", JSONArray())
                  .put("data", JSONArray())
                  .put("auto_verify", attr(x, res, android.R.attr.autoVerify, "autoVerify") == "true")
              }
              "action" -> filter?.getJSONArray("actions")?.put(attr(x, res, android.R.attr.name, "name"))
              "category" -> filter?.getJSONArray("categories")?.put(attr(x, res, android.R.attr.name, "name"))
              "data" -> filter?.let { f -> data(x, res)?.let { f.getJSONArray("data").put(it) } }
            }
          } else if (event == XmlPullParser.END_TAG) {
            when (x.name) {
              in KINDS -> owner = null
              "intent-filter" -> {
                val o = owner
                val f = filter
                if (o != null && f != null) filters.getOrPut(o) { JSONArray() }.put(f)
                filter = null
              }
            }
          }
        }
      }
    } catch (_: Exception) {
    }
    return Manifest(base, filters)
  }

  /**
   * The base APK's manifest. An app installed as splits has one manifest per APK, and a search
   * without a cookie finds a config split's nearly empty one first, so each APK is tried in turn.
   */
  private fun baseManifest(res: Resources, pkg: String): XmlResourceParser? {
    for (cookie in 1..32) {
      val x = try {
        res.assets.openXmlResourceParser(cookie, "AndroidManifest.xml")
      } catch (_: Exception) {
        continue
      }
      val base = try {
        var event = x.next()
        while (event != XmlPullParser.START_TAG && event != XmlPullParser.END_DOCUMENT) event = x.next()
        event == XmlPullParser.START_TAG && x.name == "manifest" && x.getAttributeValue(null, "package") == pkg &&
          x.getAttributeValue(null, "split") == null
      } catch (_: Exception) {
        false
      } finally {
        x.close()
      }
      if (base) return res.assets.openXmlResourceParser(cookie, "AndroidManifest.xml")
    }
    return null
  }

  private val DATA = listOf(
    "scheme" to android.R.attr.scheme,
    "host" to android.R.attr.host,
    "port" to android.R.attr.port,
    "path" to android.R.attr.path,
    "pathPrefix" to android.R.attr.pathPrefix,
    "pathPattern" to android.R.attr.pathPattern,
    "pathSuffix" to android.R.attr.pathSuffix,
    "pathAdvancedPattern" to android.R.attr.pathAdvancedPattern,
    "mimeType" to android.R.attr.mimeType,
  )

  private fun data(x: XmlResourceParser, res: Resources): JSONObject? {
    val o = JSONObject()
    for ((name, id) in DATA) attr(x, res, id, name)?.let { o.put(name, it) }
    return if (o.length() > 0) o else null
  }

  /** An android: attribute by its resource id or its name, with a string reference read through. */
  private fun attr(x: XmlResourceParser, res: Resources, id: Int, name: String): String? {
    for (i in 0 until x.attributeCount) {
      val matches = x.getAttributeNameResource(i) == id || (x.getAttributeName(i) == name && (x.getAttributeNamespace(i).isNullOrEmpty() || x.getAttributeNamespace(i) == ANDROID))
      if (!matches) continue
      val ref = x.getAttributeResourceValue(i, 0)
      if (ref != 0) {
        try {
          return res.getString(ref)
        } catch (_: Exception) {
        }
        try {
          return res.getBoolean(ref).toString()
        } catch (_: Exception) {
        }
      }
      return x.getAttributeValue(i)
    }
    return null
  }

  private fun full(base: String, name: String?): String? = when {
    name == null -> null
    name.startsWith(".") -> base + name
    !name.contains('.') -> "$base.$name"
    else -> name
  }

  /** Static shortcuts and App Actions capabilities from a shortcuts.xml. */
  private fun shortcutsXml(res: Resources, xml: Int, shortcuts: JSONArray, capabilities: JSONArray) {
    try {
      res.getXml(xml).use { x ->
        var shortcut: JSONObject? = null
        var capability: JSONObject? = null
        var intent: JSONObject? = null
        while (true) {
          val event = x.next()
          if (event == XmlPullParser.END_DOCUMENT) break
          if (event == XmlPullParser.START_TAG) {
            when (x.name) {
              "shortcut" -> if (capability == null) {
                shortcut = JSONObject()
                  .put("id", attr(x, res, android.R.attr.shortcutId, "shortcutId") ?: JSONObject.NULL)
                  .put("label", attr(x, res, android.R.attr.shortcutShortLabel, "shortcutShortLabel") ?: JSONObject.NULL)
                  .put("long_label", attr(x, res, android.R.attr.shortcutLongLabel, "shortcutLongLabel") ?: JSONObject.NULL)
                  .put("enabled", attr(x, res, android.R.attr.enabled, "enabled") != "false")
                  .put("intents", JSONArray())
                  .put("source", "static")
              }
              "capability" -> capability = JSONObject()
                .put("name", attr(x, res, android.R.attr.name, "name") ?: x.getAttributeValue(null, "name") ?: JSONObject.NULL)
                .put("intents", JSONArray())
                .put("parameters", JSONArray())
                .put("shortcuts", JSONArray())
              "intent" -> intent = JSONObject().apply {
                attr(x, res, android.R.attr.action, "action")?.let { put("action", it) }
                attr(x, res, android.R.attr.data, "data")?.let { put("data", it) }
                attr(x, res, android.R.attr.targetPackage, "targetPackage")?.let { put("package", it) }
                attr(x, res, android.R.attr.targetClass, "targetClass")?.let { put("class", it) }
                attr(x, res, android.R.attr.mimeType, "mimeType")?.let { put("type", it) }
              }
              "categories" -> intent?.let { i ->
                val list = i.optJSONArray("categories") ?: JSONArray().also { i.put("categories", it) }
                attr(x, res, android.R.attr.name, "name")?.let(list::put)
              }
              "extra" -> intent?.let { i ->
                val extras = i.optJSONObject("extras") ?: JSONObject().also { i.put("extras", it) }
                val key = attr(x, res, android.R.attr.name, "name") ?: x.getAttributeValue(null, "key")
                if (key != null) extras.put(key, attr(x, res, android.R.attr.value, "value") ?: JSONObject.NULL)
              }
              "url-template" -> intent?.put("url_template", attr(x, res, android.R.attr.value, "value") ?: x.getAttributeValue(null, "value"))
              "parameter" -> {
                val param = JSONObject()
                  .put("name", attr(x, res, android.R.attr.name, "name") ?: x.getAttributeValue(null, "name") ?: JSONObject.NULL)
                  .put("key", attr(x, res, android.R.attr.key, "key") ?: x.getAttributeValue(null, "key") ?: JSONObject.NULL)
                  .put("required", (attr(x, res, android.R.attr.required, "required") ?: x.getAttributeValue(null, "required")) == "true")
                val i = intent
                if (i != null) {
                  val list = i.optJSONArray("parameters") ?: JSONArray().also { i.put("parameters", it) }
                  list.put(param)
                } else {
                  capability?.getJSONArray("parameters")?.put(param)
                }
              }
              "shortcut-fulfillment" -> Unit
            }
            if (capability != null && x.name == "shortcut-fulfillment") capability.put("shortcut_fulfillment", true)
          } else if (event == XmlPullParser.END_TAG) {
            when (x.name) {
              "intent" -> {
                val i = intent
                if (i != null) {
                  when {
                    shortcut != null -> shortcut.getJSONArray("intents").put(i)
                    capability != null -> capability.getJSONArray("intents").put(i)
                  }
                }
                intent = null
              }
              "shortcut" -> {
                shortcut?.let(shortcuts::put)
                shortcut = null
              }
              "capability" -> {
                capability?.let(capabilities::put)
                capability = null
              }
            }
          }
        }
      }
    } catch (_: Exception) {
    }
  }

  /** Dynamic and pinned shortcuts; Android only shows them to the launcher, so usually not readable. */
  private fun dynamicShortcuts(context: Context, pkg: String, into: JSONArray): String {
    val launcher = context.getSystemService(LauncherApps::class.java) ?: return "not readable"
    return try {
      if (!launcher.hasShortcutHostPermission()) return "not readable"
      val query = LauncherApps.ShortcutQuery()
        .setPackage(pkg)
        .setQueryFlags(LauncherApps.ShortcutQuery.FLAG_MATCH_DYNAMIC or LauncherApps.ShortcutQuery.FLAG_MATCH_PINNED)
      launcher.getShortcuts(query, Process.myUserHandle())?.forEach { s: ShortcutInfo ->
        into.put(
          JSONObject()
            .put("id", s.id)
            .put("label", s.shortLabel?.toString() ?: JSONObject.NULL)
            .put("long_label", s.longLabel?.toString() ?: JSONObject.NULL)
            .put("enabled", s.isEnabled)
            .put("intents", JSONArray())
            .put("source", if (s.isDynamic) "dynamic" else "pinned"),
        )
      }
      "read"
    } catch (_: Exception) {
      "not readable"
    }
  }
}
