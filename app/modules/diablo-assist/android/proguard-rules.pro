# onnxruntime finds its Java classes from native code by name, so R8 must keep them.
-keep class ai.onnxruntime.** { *; }
