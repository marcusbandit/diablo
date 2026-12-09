# WorkManager opens its Room database by reflection on the no-argument constructor, so R8 must keep it.
-keep class * extends androidx.room.RoomDatabase { <init>(); }
-keep class androidx.health.connect.client.records.** { *; }
