import QtQuick
import "places.js" as Geo

Item {
    id: map

    required property var style
    required property var model
    property int selected: 0
    property int pad: 34
    signal picked(int index)

    property real cx: 0.5
    property real cy: 0.5
    property real zoom: 2
    property real targetZoom: 2
    property point anchor: Qt.point(width / 2, height / 2)
    readonly property var view: ({ cx: map.cx, cy: map.cy, zoom: map.zoom, w: map.width, h: map.height })
    readonly property var grid: Geo.slots(map.width, map.height)
    property bool placed: false

    clip: true

    function fitAll() {
        const at = Geo.fit(Geo.points(map.model), map.width, map.height, map.pad);
        if (!at)
            return;
        glide.stop();
        pan.stop();
        map.cx = at.cx;
        map.cy = at.cy;
        map.zoom = at.zoom;
        map.targetZoom = at.zoom;
        map.placed = true;
    }

    function zoomTo(zoom: real, px: real, py: real) {
        const to = Geo.clampZoom(zoom);
        if (to === map.targetZoom)
            return;
        pan.stop();
        map.anchor = Qt.point(px, py);
        map.targetZoom = to;
        glide.stop();
        glide.from = map.zoom;
        glide.to = to;
        glide.start();
    }

    function zoomBy(steps: real) {
        map.zoomTo(map.targetZoom + steps, map.width / 2, map.height / 2);
    }

    function setZoom(zoom: real) {
        const next = Geo.zoomAround({ cx: map.cx, cy: map.cy, zoom: map.zoom, w: map.width, h: map.height }, zoom, map.anchor.x, map.anchor.y);
        map.cx = next.cx;
        map.cy = next.cy;
        map.zoom = zoom;
    }

    function reveal(index: int) {
        const p = map.model.places[index];
        if (!p || !p.pinned || !map.placed)
            return;
        const to = Geo.reveal(map.view, p.lat, p.lon, map.pad);
        if (!to)
            return;
        pan.stop();
        pan.fromX = map.cx;
        pan.fromY = map.cy;
        let dx = to.cx - map.cx;
        dx -= Math.round(dx);
        pan.toX = map.cx + dx;
        pan.toY = to.cy;
        pan.start();
    }

    onWidthChanged: if (!map.placed) map.fitAll()
    onHeightChanged: if (!map.placed) map.fitAll()
    onModelChanged: {
        map.placed = false;
        map.fitAll();
    }
    onSelectedChanged: map.reveal(map.selected)
    Component.onCompleted: map.fitAll()

    NumberAnimation {
        id: glide

        property real value: map.zoom

        target: glide
        property: "value"
        duration: 200
        easing.type: Easing.OutCubic
        onValueChanged: if (glide.running) map.setZoom(glide.value)
    }

    NumberAnimation {
        id: pan

        property real fromX: 0
        property real fromY: 0
        property real toX: 0
        property real toY: 0
        property real t: 0

        target: pan
        property: "t"
        from: 0
        to: 1
        duration: 260
        easing.type: Easing.OutCubic
        onTChanged: if (pan.running) {
            map.cx = Geo.wrap(pan.fromX + (pan.toX - pan.fromX) * pan.t);
            map.cy = pan.fromY + (pan.toY - pan.fromY) * pan.t;
        }
    }

    Rectangle {
        anchors.fill: parent
        color: map.style.ramp[0]
    }

    Repeater {
        model: map.grid.cols * map.grid.rows

        Item {
            id: tile

            required property int index
            readonly property var at: Geo.slot(map.view, tile.index, map.grid.cols, map.grid.rows)

            visible: tile.at.shown
            x: tile.at.x
            y: tile.at.y
            width: tile.at.size
            height: tile.at.size

            Rectangle {
                anchors.fill: parent
                color: map.style.ramp[1]
                border.width: 1
                border.color: map.style.ramp[2]
                opacity: image.status === Image.Ready ? 0 : 1
            }

            Image {
                id: image

                anchors.fill: parent
                source: tile.at.url
                asynchronous: true
                cache: true
                smooth: true
                retainWhileLoading: true
                opacity: status === Image.Ready ? 1 : 0

                Behavior on opacity {
                    NumberAnimation { duration: 180 }
                }
            }
        }
    }

    MouseArea {
        id: drag

        property point from: Qt.point(0, 0)
        property real fromX: 0
        property real fromY: 0
        property bool moving: false

        anchors.fill: parent
        cursorShape: drag.moving ? Qt.ClosedHandCursor : Qt.OpenHandCursor
        preventStealing: true
        onPressed: event => {
            glide.stop();
            pan.stop();
            map.targetZoom = map.zoom;
            drag.from = Qt.point(event.x, event.y);
            drag.fromX = map.cx;
            drag.fromY = map.cy;
            drag.moving = false;
        }
        onPositionChanged: event => {
            if (!drag.moving && Math.hypot(event.x - drag.from.x, event.y - drag.from.y) < 3)
                return;
            drag.moving = true;
            const next = Geo.pan({ cx: drag.fromX, cy: drag.fromY, zoom: map.zoom, w: map.width, h: map.height }, event.x - drag.from.x, event.y - drag.from.y);
            map.cx = next.cx;
            map.cy = next.cy;
        }
        onReleased: drag.moving = false
        onCanceled: drag.moving = false
    }

    WheelHandler {
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onWheel: event => {
            const sideways = Math.abs(event.angleDelta.x) > Math.abs(event.angleDelta.y) || Math.abs(event.pixelDelta.x) > Math.abs(event.pixelDelta.y);
            if (sideways || (event.angleDelta.y === 0 && event.pixelDelta.y === 0)) {
                event.accepted = false;
                return;
            }
            if (event.phase === Qt.NoScrollPhase) {
                const notches = event.angleDelta.y !== 0 ? event.angleDelta.y / 120 : event.pixelDelta.y / 15;
                map.zoomTo(map.targetZoom + notches, event.x, event.y);
                return;
            }
            glide.stop();
            map.anchor = Qt.point(event.x, event.y);
            map.setZoom(Geo.clampZoom(map.zoom + event.pixelDelta.y / 120));
            map.targetZoom = map.zoom;
        }
    }

    Item {
        id: origin

        readonly property var at: map.model.origin ? Geo.toScreen(map.view, map.model.origin.lat, map.model.origin.lon) : null

        visible: origin.at !== null
        x: (origin.at?.x ?? 0) - 14
        y: (origin.at?.y ?? 0) - 14
        width: 28
        height: 28

        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: map.style.listening
            opacity: 0.22
        }

        Rectangle {
            anchors.centerIn: parent
            width: 14
            height: 14
            radius: 7
            color: map.style.listening
            border.width: 2
            border.color: map.style.strong
        }
    }

    Repeater {
        model: map.model.places

        Rectangle {
            id: pin

            required property var modelData
            required property int index
            readonly property bool lit: pin.index === map.selected
            readonly property var at: pin.modelData.pinned ? Geo.toScreen(map.view, pin.modelData.lat, pin.modelData.lon) : null

            visible: pin.at !== null
            z: pin.lit ? 3 : pinMouse.containsMouse ? 2 : 1
            width: pin.lit ? 28 : 22
            height: width
            x: (pin.at?.x ?? 0) - width / 2
            y: (pin.at?.y ?? 0) - height / 2
            radius: width / 2
            color: pin.lit ? map.style.thinking : pinMouse.containsMouse ? map.style.line : map.style.raised
            border.width: pin.lit ? 2 : 1
            border.color: pin.lit ? map.style.strong : map.style.quiet

            Behavior on width {
                NumberAnimation { duration: 140; easing.type: Easing.OutCubic }
            }

            Text {
                anchors.centerIn: parent
                textFormat: Text.PlainText
                text: String(pin.modelData.n)
                color: pin.lit ? map.style.emberText : map.style.strong
                font.family: map.style.family
                font.pixelSize: pin.lit ? map.style.small + 1 : map.style.small - 1
                font.weight: Font.DemiBold
            }

            MouseArea {
                id: pinMouse

                anchors.fill: parent
                anchors.margins: -4
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: map.picked(pin.index)
            }
        }
    }

    Column {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 8
        spacing: 6

        Repeater {
            model: [{ sign: "+", by: 1 }, { sign: "−", by: -1 }]

            Rectangle {
                id: zoomButton

                required property var modelData

                width: 26
                height: 26
                radius: 13
                color: zoomMouse.containsMouse ? map.style.line : map.style.raised
                border.width: 1
                border.color: map.style.line
                Accessible.role: Accessible.Button
                Accessible.name: zoomButton.modelData.by > 0 ? "Zoom in" : "Zoom out"

                Text {
                    anchors.centerIn: parent
                    textFormat: Text.PlainText
                    text: zoomButton.modelData.sign
                    color: map.style.strong
                    font.family: map.style.family
                    font.pixelSize: map.style.body - 2
                }

                MouseArea {
                    id: zoomMouse

                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: map.zoomBy(zoomButton.modelData.by)
                }
            }
        }
    }

    Rectangle {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        width: credit.implicitWidth + 8
        height: credit.implicitHeight + 2
        color: Qt.rgba(map.style.base.r, map.style.base.g, map.style.base.b, 0.7)

        Text {
            id: credit

            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: Geo.credit()
            color: map.style.quiet
            font.family: map.style.family
            font.pixelSize: map.style.small - 3
        }
    }
}
