import QtQuick
import QtQuick.Layouts

import org.kde.kirigami as Kirigami
import org.kde.plasma.plasmoid

PlasmoidItem {
    id: root

    toolTipMainText: "AI Usage Meter"
    toolTipSubText: "Usage backend not connected"

    compactRepresentation: Kirigami.Icon {
        source: "office-chart-line"
        implicitWidth: Kirigami.Units.iconSizes.smallMedium
        implicitHeight: Kirigami.Units.iconSizes.smallMedium
    }

    fullRepresentation: ColumnLayout {
        Layout.preferredWidth: Kirigami.Units.gridUnit * 16
        Layout.preferredHeight: Kirigami.Units.gridUnit * 8
        spacing: Kirigami.Units.smallSpacing

        Kirigami.Icon {
            source: "office-chart-line"
            Layout.preferredWidth: Kirigami.Units.iconSizes.huge
            Layout.preferredHeight: Kirigami.Units.iconSizes.huge
            Layout.alignment: Qt.AlignHCenter
        }

        Kirigami.Heading {
            text: "AI Usage Meter"
            level: 2
            Layout.alignment: Qt.AlignHCenter
        }

        Text {
            text: "The usage backend is not connected yet.\nProvider support is under development."
            color: Kirigami.Theme.disabledTextColor
            wrapMode: Text.WordWrap
            horizontalAlignment: Text.AlignHCenter
            Layout.fillWidth: true
            Layout.leftMargin: Kirigami.Units.smallSpacing
            Layout.rightMargin: Kirigami.Units.smallSpacing
        }
    }
}
