import { Stack, usePathname } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import * as SystemUI from "expo-system-ui";
import { useEffect, useState } from "react";
import { Platform, View, useWindowDimensions } from "react-native";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { KeyboardProvider } from "react-native-keyboard-controller";
import Animated, { FadeIn } from "react-native-reanimated";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { reportDrawn } from "../modules/diablo-ink";
import { MAIN } from "../src/engine/engine";
import { syncMeals } from "../src/healthSync";
import { SplitContext, WIDE } from "../src/layout";
import { ownsField, practiceSection } from "../src/pages";
import { S } from "../src/strings";
import { color, motion } from "../src/tokens";
import { TalkPane } from "../src/ui/TalkPane";
import { engine, useEngine, useEngineLifecycle } from "../src/useEngine";
import { ViewerHost } from "../src/ui/Viewer";
import { WordPopupHost } from "../src/ui/WordPopup";
import { usePracticeSide } from "../src/practiceSide";
import { loadDrafts } from "../src/useDraft";
import { useTypefaces } from "../src/useTypefaces";
import { useUpdateChecks } from "../src/useUpdate";
import { where } from "../src/where";

SplashScreen.preventAutoHideAsync().catch(() => undefined);
void engine.start();

const LATEST_MS = 1500;

/** The rooms, by route: split, Talk on the right talks in the room open on the left. */
const ROOMS: Record<string, { section: string; name: string }> = {
  "/workout": { section: "workout", name: S.rooms.workout },
  "/groceries": { section: "groceries", name: S.rooms.groceries },
  "/taste": { section: "taste", name: S.rooms.taste },
  "/meals": { section: "meals", name: S.rooms.meals },
  "/scan": { section: "meals", name: S.rooms.meals },
  "/calendar": { section: "calendar", name: S.rooms.calendar },
  "/practice": { section: "home", name: S.rooms.practice },
  "/reminders": { section: "home", name: S.rooms.reminders },
  "/usage": { section: "home", name: S.rooms.usage },
  "/camera": { section: "home", name: S.rooms.camera },
};

/** Pages about what only Android lets an app do. On an iPhone they are not there, by a link either. */
const ANDROID_PAGES = ["assistant", "health", "mealsync", "trip", "calls", "bedtime", "hooks/index", "hooks/[pkg]"];

/**
 * Narrow, one page at a time. Wide (unfolded, a book fold, a browser) the screen splits in two
 * equal halves, so the split sits on the hinge: whatever is open on the left, Talk always on the
 * right. The left keeps the same pages either way, so a fold never rebuilds them.
 */
function Shell() {
  const { width: windowWidth } = useWindowDimensions();
  // The shell's own width, not the window's: the window size can lag a fold, the layout never does.
  const [width, setWidth] = useState(windowWidth);
  const split = width >= WIDE;
  const path = usePathname();
  const room = ROOMS[path];
  const japanese = useEngine((s) => practiceSection(s.sections));
  const practising = usePracticeSide();
  useEffect(() => where.follow(path), [path]);
  const mealTick = useEngine((s) => s.panelTick.meals ?? 0);
  useEffect(() => {
    if (mealTick) syncMeals();
  }, [mealTick]);
  // Voice and the welcome take the whole screen, split or not.
  const whole = path === "/voice" || path === "/welcome";
  return (
    <SplitContext.Provider value={split}>
      <View style={{ flex: 1, flexDirection: "row", backgroundColor: color.bg }} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: color.bg }, animation: split ? "fade" : "slide_from_right", animationDuration: motion.glide }}>
            <Stack.Screen name="index" options={{ animation: "fade" }} />
            <Stack.Protected guard={Platform.OS !== "ios"}>
              <Stack.Screen name="voice" options={{ animation: "fade_from_bottom", contentStyle: { backgroundColor: color.voice } }} />
              {ANDROID_PAGES.map((name) => (
                <Stack.Screen key={name} name={name} />
              ))}
            </Stack.Protected>
            <Stack.Screen name="welcome" options={{ animation: "fade", gestureEnabled: false }} />
          </Stack>
        </View>
        {split && !whole ? (
          <Animated.View entering={FadeIn.duration(motion.glide)} style={{ flex: 1, minWidth: 0, backgroundColor: color.bg }}>
            {path === "/practice" && practising ? (
              practising
            ) : (
              <TalkPane
                band={path !== "/" && path !== "/talk"}
                composer={!ownsField(path)}
                section={path === "/practice" ? japanese : (room?.section ?? MAIN)}
                placeholder={room ? S.talkAbout(room.name) : undefined}
              />
            )}
          </Animated.View>
        ) : null}
        <WordPopupHost />
      </View>
    </SplitContext.Provider>
  );
}

export default function Root() {
  useEngineLifecycle();
  useUpdateChecks();
  useEffect(() => void loadDrafts(), []);
  const typefaces = useTypefaces();
  const known = useEngine((s) => s.ready);
  const [late, setLate] = useState(false);
  const open = typefaces && (known || late);

  useEffect(() => {
    const timer = setTimeout(() => setLate(true), LATEST_MS);
    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    SystemUI.setBackgroundColorAsync(color.bg).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!open) return;
    SplashScreen.hideAsync().catch(() => undefined);
    reportDrawn();
  }, [open]);

  if (!open) return null;
  return (
    <GestureHandlerRootView style={{ flex: 1, backgroundColor: color.bg }}>
      <KeyboardProvider>
        <SafeAreaProvider>
          <StatusBar style="light" />
          <ViewerHost>
            <Shell />
          </ViewerHost>
        </SafeAreaProvider>
      </KeyboardProvider>
    </GestureHandlerRootView>
  );
}
