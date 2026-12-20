# onnxruntime finds its Java classes from native code by name, so R8 must keep them.
-keep class ai.onnxruntime.** { *; }

# ML Kit makes its registrars by name with an empty constructor. Its own rules keep the classes and not the
# constructor, which R8 then removes, and no speech model can be made.
-keep class * implements com.google.firebase.components.ComponentRegistrar { <init>(); }
