package com.marcusrosado.diablo.wire

import android.content.Context
import java.io.File

/** One memory for the whole app, whichever of its parts meets a hub first. */
fun hubProof(context: Context) = HubProof(File(context.filesDir, "hub-proof"))
