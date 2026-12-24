import { type BarcodeType, CameraView, useCameraPermissions } from "expo-camera";
import { type ReactNode, useEffect, useState } from "react";
import { AppState, Linking, Text, View } from "react-native";

import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import { Button } from "./Sheet";

export const LIVE = true;

/** The codes on food packages, and QR, which may carry a product number too. */
const KINDS: BarcodeType[] = ["ean13", "ean8", "upc_a", "upc_e", "qr"];

function Notice({ text, children }: { text: string; children?: ReactNode }) {
  return (
    <View style={{ flex: 1, justifyContent: "center", padding: space(5), gap: space(4), backgroundColor: color.raised }}>
      <Text style={{ color: color.text, fontFamily: font.display, ...type.title, textAlign: "center" }}>{text}</Text>
      {children ? <View style={{ flexDirection: "row" }}>{children}</View> : null}
    </View>
  );
}

/** The camera, reading codes for as long as it is on the page. It reports a code every time it sees one. */
export function Scanner({ onCode }: { onCode: (text: string, kind: string) => void }) {
  const [permission, ask, check] = useCameraPermissions();
  const [failed, setFailed] = useState(false);
  const [front, setFront] = useState(AppState.currentState !== "background");
  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => {
      setFront(s !== "background");
      if (s === "active") void check();
    });
    return () => sub.remove();
  }, [check]);

  let inside: ReactNode = null;
  if (failed) inside = <Notice text={S.attach.cameraFailed} />;
  else if (permission?.granted)
    inside = (
      <CameraView
        style={{ flex: 1 }}
        facing="back"
        active={front}
        barcodeScannerSettings={{ barcodeTypes: KINDS }}
        onBarcodeScanned={({ data, type: kind }) => onCode(data, kind)}
        onMountError={() => setFailed(true)}
      />
    );
  else if (permission)
    inside = (
      <Notice text={S.products.payoff}>
        {permission.canAskAgain ? <Button text={S.products.allow} kind="primary" onPress={() => void ask()} /> : <Button text={S.products.openSettings} kind="primary" onPress={() => void Linking.openSettings()} />}
      </Notice>
    );
  return <View style={{ width: "100%", aspectRatio: 4 / 3, borderRadius: radius.card, overflow: "hidden", backgroundColor: "#000" }}>{inside}</View>;
}
