import QtQuick
import Quickshell
import Quickshell.Io

// The drawn heads of Diablo and Milim and the moments that wear them, from assets/faces/<who>, as Orb.qml
// takes them. Read once: they change only with the code.
Scope {
    id: heads

    required property string facesDir
    property var all: ({})

    function learn(who: string, part: string, text: string) {
        try {
            const read = JSON.parse(text);
            heads.all = Object.assign({}, heads.all, { [who]: Object.assign({}, heads.all[who], { [part]: read }) });
        } catch (e) {
            console.warn(`${who}'s ${part} cannot be read: ${e}`);
        }
    }

    component Table: FileView {
        required property string who
        required property string part

        path: `${heads.facesDir}/${who}/${part}.json`
        onLoaded: heads.learn(who, part, text())
    }

    Table { who: "diablo"; part: "faces" }
    Table { who: "diablo"; part: "moments" }
    Table { who: "milim"; part: "faces" }
    Table { who: "milim"; part: "moments" }
}
