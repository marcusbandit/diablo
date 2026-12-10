package com.marcusrosado.diablo.phone

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.ContactsContract.CommonDataKinds.Phone
import android.telecom.TelecomManager
import org.json.JSONObject

/**
 * A call by name: the name is looked up in his contacts on the phone, and one clear match is
 * called at once. Several come back as choices for Diablo to ask him about. Without leave to
 * place calls the dialer opens with the number instead, and he presses call.
 */
object Calls {
  fun allowedContacts(context: Context) = granted(context, Manifest.permission.READ_CONTACTS)

  fun allowedCalls(context: Context) = granted(context, Manifest.permission.CALL_PHONE)

  private fun granted(context: Context, permission: String) =
    context.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED

  fun call(context: Context, spec: JSONObject): Intents.Outcome {
    val name = spec.optString("name").trim()
    val number = spec.optString("number").trim().ifBlank { null }
    if (name.isEmpty()) return number?.let { place(context, it, it) } ?: Intents.Outcome(false, "no name or number to call")
    if (!allowedContacts(context)) {
      return Intents.Outcome(false, "Diablo may not read the contacts on his phone yet, so nobody was called; he can allow it in Diablo next under Settings, Calls by name")
    }
    return when (val found = ContactMatch.find(entries(context), name, number)) {
      is ContactMatch.Result.One -> place(context, found.entry.number, "${found.entry.name}, ${found.entry.kind}")
      is ContactMatch.Result.Several -> Intents.Outcome(false, several(found.options))
      ContactMatch.Result.None ->
        Intents.Outcome(false, if (number != null) "no contact matching $name has that number, so nobody was called" else "no contact on his phone matches $name, so nobody was called")
    }
  }

  private fun several(options: List<ContactMatch.Entry>): String {
    if (options.size == 1) {
      val only = options[0]
      return "only ${only.name} (${only.kind}, ${only.number}) comes close to that name, so nobody was called yet. Ask him with ask_user whether he meant them, then call again with that name and number"
    }
    val people = options.map { it.contact }.distinct().size
    val head = if (people == 1) "${options[0].name} has ${options.size} numbers" else "$people contacts could be meant"
    val list = options.joinToString("; ") { "${it.name}, ${it.kind}, ${it.number}" }
    return "$head, so nobody was called yet: $list. Ask him which with ask_user, then call again with that name and number"
  }

  private fun place(context: Context, number: String, who: String): Intents.Outcome {
    val uri = Uri.fromParts("tel", number, null)
    if (allowedCalls(context)) {
      val telecom = context.getSystemService(TelecomManager::class.java)
      if (telecom != null) {
        try {
          telecom.placeCall(uri, null)
          return Intents.Outcome(true, "calling $who")
        } catch (_: SecurityException) {
        }
      }
    }
    val dial = Intents.fire(context, JSONObject().put("op", "activity").put("action", Intent.ACTION_DIAL).put("data", uri.toString()).put("label", "Call $who"))
    return if (dial.ok) Intents.Outcome(true, "Diablo may not place calls himself, so the dialer was used for $who and he presses call: ${dial.detail}") else dial
  }

  private fun entries(context: Context): List<ContactMatch.Entry> {
    val columns = arrayOf(Phone.CONTACT_ID, Phone.DISPLAY_NAME_PRIMARY, Phone.NUMBER, Phone.TYPE, Phone.LABEL, Phone.IS_SUPER_PRIMARY)
    val out = ArrayList<ContactMatch.Entry>()
    context.contentResolver.query(Phone.CONTENT_URI, columns, null, null, null)?.use { c ->
      while (c.moveToNext()) {
        val name = c.getString(1) ?: continue
        val number = c.getString(2)?.trim()?.ifBlank { null } ?: continue
        val type = c.getInt(3)
        val kind = Phone.getTypeLabel(context.resources, type, c.getString(4)).toString().lowercase()
        out.add(ContactMatch.Entry(c.getLong(0), name, number, kind, c.getInt(5) != 0, type == Phone.TYPE_MOBILE))
      }
    }
    return out
  }
}
