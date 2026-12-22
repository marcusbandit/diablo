import QRCode from "qrcode";
import { useEffect, useState } from "react";

/** The code he scans with his phone: a picture as it came, or drawn here from its text. Until there is one its place is kept. */
export function ScanCode({ code }: { code: string }) {
  const [svg, setSvg] = useState("");
  const picture = code.startsWith("data:image/");
  useEffect(() => {
    let here = true;
    setSvg("");
    if (code && !picture)
      QRCode.toString(code, { type: "svg", margin: 2, errorCorrectionLevel: "M", color: { dark: "#000000", light: "#ffffff" } }).then(
        (drawn) => here && setSvg(drawn),
        () => undefined,
      );
    return () => {
      here = false;
    };
  }, [code, picture]);
  if (picture) return <img className="chat-qr" src={code} alt="" />;
  return <div className="chat-qr" aria-hidden dangerouslySetInnerHTML={{ __html: svg }} />;
}
