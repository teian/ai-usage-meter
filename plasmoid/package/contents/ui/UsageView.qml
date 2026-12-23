import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents
import org.kde.plasma.extras as PlasmaExtras
import "ProviderTheme.js" as ProviderTheme

PlasmaExtras.Representation {
    id: view

    required property var record
    required property var providers
    required property int selectedIndex
    required property string errorText
    required property bool refreshing
    required property string lastUpdatedAt
    // Provider whose browser sign-in is running, or an empty string.
    property string loginProvider: ""
    property string loginError: ""
    readonly property string setupAction: record && record.account && record.account.setup
        ? record.account.setup : ""
    readonly property bool loginRunning: !!record && loginProvider === record.provider.id
    signal loginRequested(string providerId)
    signal loginCancelled()
    signal settingsRequested()
    signal refreshRequested()
    signal providerRequested(int index)

    implicitWidth: Kirigami.Units.gridUnit * 34
    // Track the tallest content height seen this session so switching between
    // providers with different amounts of content (models, limits) doesn't
    // resize the popup on every tab change - it only grows to fit, never shrinks.
    readonly property real rawContentHeight: contentColumn.implicitHeight + Kirigami.Units.largeSpacing * 4
    property real settledContentHeight: rawContentHeight
    onRawContentHeightChanged: {
        if (rawContentHeight > settledContentHeight) settledContentHeight = rawContentHeight
    }
    // QML bindings only re-evaluate when their dependencies change. The reset
    // countdown depends on the current time, not on the snapshot, so tick a
    // clock property explicitly; otherwise the label freezes between snapshots.
    property double now: Date.now()
    Timer {
        interval: 30000
        repeat: true
        running: true
        onTriggered: view.now = Date.now()
    }
    onVisibleChanged: {
        if (visible) view.now = Date.now()
    }
    implicitHeight: Math.max(Kirigami.Units.gridUnit * 18,
        Math.min(Kirigami.Units.gridUnit * 32, settledContentHeight))

    readonly property color accentColor: ProviderTheme.usageColor(
        record ? record.provider.id : "", Kirigami.Theme.textColor)
    // Account-only providers (for example Ollama Cloud) have no per-machine
    // transcript activity; hide the activity chart and model totals for them.
    readonly property bool hasLocalActivity: !!record && record.localActivity.daily.length > 0
    readonly property var cloudUsage: record && record.account && record.account.usage ? record.account.usage : null
    readonly property var usageTotals: cloudUsage ? cloudUsage.totals : ({ costUsd: 0, requests: 0, tokens: 0 })
    readonly property var primaryLimit: record && record.account && record.account.limits
        && record.account.limits.length > 0 ? record.account.limits[0] : null
    // Some providers report spend and tokens without a request count.
    readonly property bool showRequests: Number(usageTotals.requests) > 0
    readonly property string usageSince: cloudUsage && cloudUsage.daily.length
        ? Qt.formatDate(new Date(cloudUsage.daily[0].date + "T12:00:00"), "MMM d") : ""
    readonly property real maxUsageCost: cloudUsage && cloudUsage.daily.length
        ? Math.max(0.0001, ...cloudUsage.daily.map(day => Number(day.costUsd) || 0))
        : 1
    readonly property var today: record && record.localActivity.daily.length
        ? record.localActivity.daily[record.localActivity.daily.length - 1] : ({ tokens: 0 })
    readonly property real maxDailyTokens: record && record.localActivity.daily.length
        ? Math.max(1, ...record.localActivity.daily.map(day => day.tokens))
        : 1

    function compactNumber(value) {
        const number = Number(value || 0)
        if (number >= 1000000) return (number / 1000000).toFixed(number >= 10000000 ? 0 : 1).replace(".0", "") + "M"
        if (number >= 1000) return (number / 1000).toFixed(number >= 10000 ? 0 : 1).replace(".0", "") + "K"
        return Math.round(number).toLocaleString(Qt.locale(), "f", 0)
    }

    function compactTokens(value) {
        const number = Number(value || 0)
        if (number >= 1000000000) return (number / 1000000000).toFixed(1).replace(".0", "") + "B"
        if (number >= 1000000) return (number / 1000000).toFixed(1).replace(".0", "") + "M"
        if (number >= 1000) return (number / 1000).toFixed(1).replace(".0", "") + "K"
        return Math.round(number).toLocaleString(Qt.locale(), "f", 0)
    }

    function compactRequests(value) {
        return Math.round(Number(value || 0)).toLocaleString(Qt.locale(), "f", 0)
    }

    function formatCost(value) {
        return "$" + Number(value || 0).toFixed(2)
    }

    function modelLabel(value) {
        return String(value) === "web_search" ? i18n("Web search") : String(value)
    }

    function resetLabel(value, now) {
        if (!value) return ""
        const current = now !== undefined ? now : Date.now()
        const timestamp = new Date(value).getTime()
        if (isNaN(timestamp)) return ""
        const seconds = Math.max(0, (timestamp - current) / 1000)
        if (seconds < 60) return i18n("Resets soon")
        if (seconds < 3600) return i18np("Resets in %1 minute", "Resets in %1 minutes", Math.ceil(seconds / 60))
        if (seconds < 86400) return i18np("Resets in %1 hour", "Resets in %1 hours", Math.ceil(seconds / 3600))
        return i18np("Resets in %1 day", "Resets in %1 days", Math.ceil(seconds / 86400))
    }

    function resetClock(value, now) {
        if (!value) return ""
        const date = new Date(value)
        const timestamp = date.getTime()
        if (isNaN(timestamp)) return ""
        return timestamp - now < 86400000
            ? Qt.formatTime(date, "HH:mm")
            : Qt.formatDateTime(date, "ddd, d MMM, HH:mm")
    }

    function faded(color, alpha) {
        return Qt.rgba(color.r, color.g, color.b, alpha)
    }

    function planLabel(value) {
        const text = String(value || "").trim()
        return text ? text.charAt(0).toUpperCase() + text.slice(1) : ""
    }

    function limitColor(percent) {
        if (percent >= 90) return Kirigami.Theme.negativeTextColor
        if (percent >= 75) return Kirigami.Theme.neutralTextColor
        return accentColor
    }

    function updatedLabel(value) {
        if (!value) return ""
        const date = new Date(value)
        if (isNaN(date.getTime())) return ""
        return i18n("Updated %1", Qt.formatTime(date, "HH:mm"))
    }

    contentItem: PlasmaComponents.ScrollView {
        id: scrollView
        contentWidth: availableWidth
        PlasmaComponents.ScrollBar.horizontal.policy: PlasmaComponents.ScrollBar.AlwaysOff

        Item {
            width: scrollView.availableWidth
            implicitHeight: contentColumn.implicitHeight + Kirigami.Units.largeSpacing * 2

            ColumnLayout {
                id: contentColumn
                x: Kirigami.Units.largeSpacing
                y: Kirigami.Units.largeSpacing
                width: Math.max(0, parent.width - Kirigami.Units.largeSpacing * 2)
                spacing: Kirigami.Units.largeSpacing

            RowLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.largeSpacing
                BrandIcon {
                    providerId: view.record ? view.record.provider.id : "codex"
                    iconSize: Kirigami.Units.iconSizes.large
                }
                ColumnLayout {
                    spacing: 1
                    PlasmaExtras.Heading { text: view.record ? view.record.provider.name : i18n("AI Usage"); level: 2 }
                    PlasmaComponents.Label {
                        readonly property string planText: view.record && view.record.account.plan
                            ? i18n("%1 plan", view.planLabel(view.record.account.plan)) : ""
                        readonly property string usedText: view.primaryLimit
                            ? i18n("%1% used", Math.round(view.primaryLimit.usedPercent)) : ""
                        readonly property string updateText: view.updatedLabel(view.lastUpdatedAt)
                        text: {
                            const parts = [planText, usedText, updateText].filter(function (part) {
                                return part.length > 0
                            })
                            return parts.length > 0 ? parts.join(" · ") : i18n("Local activity")
                        }
                        color: Kirigami.Theme.disabledTextColor
                    }
                }
                Item { Layout.fillWidth: true }
                ColumnLayout {
                    visible: view.hasLocalActivity
                    Layout.alignment: Qt.AlignRight
                    spacing: 0
                    PlasmaExtras.Heading {
                        Layout.alignment: Qt.AlignRight
                        text: view.compactNumber(view.today.tokens)
                        level: 2
                    }
                    PlasmaComponents.Label {
                        Layout.alignment: Qt.AlignRight
                        text: i18n("Tokens today")
                        color: Kirigami.Theme.disabledTextColor
                        font: Kirigami.Theme.smallFont
                    }
                }
                PlasmaComponents.BusyIndicator {
                    visible: view.refreshing
                    running: view.refreshing
                    Layout.preferredWidth: Kirigami.Units.iconSizes.small
                    Layout.preferredHeight: Kirigami.Units.iconSizes.small
                    Accessible.name: i18n("Refreshing usage")
                }
                PlasmaComponents.ToolButton {
                    visible: !view.refreshing
                    icon.name: "view-refresh"
                    onClicked: view.refreshRequested()
                    Accessible.name: i18n("Refresh usage")
                }
            }

            Rectangle {
                visible: view.providers.length > 1
                Layout.fillWidth: true
                implicitHeight: providerRow.implicitHeight + Kirigami.Units.smallSpacing * 2
                radius: Kirigami.Units.cornerRadius
                color: Kirigami.Theme.alternateBackgroundColor
                RowLayout {
                    id: providerRow
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.smallSpacing
                    spacing: Kirigami.Units.smallSpacing
                    Repeater {
                        model: view.providers
                        delegate: PlasmaComponents.ItemDelegate {
                            id: providerTab
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            // Ignore the text's implicit width so the pills
                            // share the row evenly instead of sizing to it.
                            Layout.preferredWidth: 0
                            Layout.minimumWidth: 0
                            leftPadding: Kirigami.Units.smallSpacing / 2
                            rightPadding: Kirigami.Units.smallSpacing / 2
                            topPadding: Kirigami.Units.smallSpacing / 2
                            bottomPadding: Kirigami.Units.smallSpacing / 2
                            highlighted: index === view.selectedIndex
                            onClicked: view.providerRequested(index)
                            background: Rectangle {
                                radius: Kirigami.Units.cornerRadius
                                color: providerTab.highlighted
                                    ? Kirigami.Theme.highlightColor
                                    : providerTab.hovered
                                        ? Qt.rgba(Kirigami.Theme.highlightColor.r,
                                                  Kirigami.Theme.highlightColor.g,
                                                  Kirigami.Theme.highlightColor.b, 0.18)
                                        : Qt.rgba(Kirigami.Theme.textColor.r,
                                                  Kirigami.Theme.textColor.g,
                                                  Kirigami.Theme.textColor.b, 0.07)
                                border.width: providerTab.highlighted ? 0 : 1
                                border.color: Qt.rgba(Kirigami.Theme.textColor.r,
                                                      Kirigami.Theme.textColor.g,
                                                      Kirigami.Theme.textColor.b, 0.12)
                            }
                            contentItem: RowLayout {
                                PlasmaComponents.Label {
                                    Layout.fillWidth: true
                                    text: modelData.provider.name
                                    horizontalAlignment: Text.AlignHCenter
                                    elide: Text.ElideRight
                                    font.pixelSize: Kirigami.Theme.smallFont.pixelSize
                                    font.weight: index === view.selectedIndex ? Font.DemiBold : Font.Normal
                                }
                            }
                        }
                    }
                }
            }

            Rectangle {
                visible: view.errorText.length > 0 || (view.record && view.record.account.status !== "ok" && view.record.account.message)
                Layout.fillWidth: true
                implicitHeight: warningContent.implicitHeight + Kirigami.Units.largeSpacing * 2
                radius: Kirigami.Units.cornerRadius
                color: view.faded(Kirigami.Theme.neutralTextColor, 0.12)
                ColumnLayout {
                    id: warningContent
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.margins: Kirigami.Units.largeSpacing
                    spacing: Kirigami.Units.largeSpacing
                    PlasmaComponents.Label {
                        Layout.fillWidth: true
                        text: {
                            if (view.errorText) return view.errorText
                            if (view.loginRunning) return i18n("Finish the sign-in in your browser.")
                            if (view.setupAction === "login" && view.loginError) return view.loginError
                            return view.record ? view.record.account.message : ""
                        }
                        color: view.errorText ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.neutralTextColor
                        wrapMode: Text.Wrap
                    }
                    PlasmaComponents.Button {
                        visible: view.setupAction.length > 0
                        // One sign-in at a time: a second one would compete
                        // for the same local callback port.
                        enabled: view.setupAction !== "login" || view.loginRunning
                            || view.loginProvider.length === 0
                        icon.name: view.loginRunning ? "dialog-cancel"
                            : view.setupAction === "login" ? "system-users" : "configure"
                        text: view.loginRunning ? i18n("Cancel")
                            : view.setupAction === "login"
                                ? i18n("Sign in to %1…", view.record.provider.name)
                                : i18n("Open Settings…")
                        onClicked: {
                            if (view.loginRunning) view.loginCancelled()
                            else if (view.setupAction === "login") view.loginRequested(view.record.provider.id)
                            else view.settingsRequested()
                        }
                    }
                }
            }

            ColumnLayout {
                visible: view.record && view.record.account.limits.length > 0
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing
                PlasmaExtras.Heading { text: i18n("Allowance"); level: 3 }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing
                    Repeater {
                        model: view.record ? view.record.account.limits : []
                        delegate: Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            // Cards differ in line count; keep the row even.
                            Layout.fillHeight: true
                            implicitHeight: limitContent.implicitHeight + Kirigami.Units.largeSpacing * 2
                            radius: Kirigami.Units.cornerRadius
                            color: Kirigami.Theme.alternateBackgroundColor
                            ColumnLayout {
                                id: limitContent
                                anchors.top: parent.top
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.margins: Kirigami.Units.largeSpacing
                                spacing: Kirigami.Units.smallSpacing / 2
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Kirigami.Units.smallSpacing
                                    PlasmaComponents.Label {
                                        Layout.fillWidth: true
                                        text: modelData.label
                                        font.weight: Font.DemiBold
                                        elide: Text.ElideRight
                                    }
                                    PlasmaComponents.Label {
                                        text: Math.round(modelData.usedPercent) + "%"
                                        font.weight: Font.DemiBold
                                        color: view.limitColor(modelData.usedPercent)
                                    }
                                }
                                Rectangle {
                                    Layout.fillWidth: true
                                    implicitHeight: 6
                                    radius: height / 2
                                    color: view.faded(Kirigami.Theme.textColor, 0.14)
                                    Rectangle {
                                        width: parent.width * Math.min(100, Math.max(0, modelData.usedPercent)) / 100
                                        height: parent.height
                                        radius: height / 2
                                        color: view.limitColor(modelData.usedPercent)
                                    }
                                }
                                PlasmaComponents.Label {
                                    Layout.fillWidth: true
                                    text: modelData.detail || view.resetLabel(modelData.resetsAt, view.now)
                                    color: Kirigami.Theme.disabledTextColor
                                    font: Kirigami.Theme.smallFont
                                    wrapMode: Text.Wrap
                                }
                                // The cards are too narrow to fit the clock
                                // time next to the countdown.
                                PlasmaComponents.Label {
                                    Layout.fillWidth: true
                                    visible: text.length > 0
                                    text: modelData.detail ? "" : view.resetClock(modelData.resetsAt, view.now)
                                    color: Kirigami.Theme.disabledTextColor
                                    font: Kirigami.Theme.smallFont
                                    wrapMode: Text.Wrap
                                }
                            }
                        }
                    }
                }
            }

            ColumnLayout {
                visible: view.cloudUsage !== null
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing
                PlasmaExtras.Heading {
                    text: view.usageSince ? i18n("Usage · Since %1", view.usageSince) : i18n("Usage")
                    level: 3
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: usageStats.implicitHeight + Kirigami.Units.largeSpacing * 2
                    radius: Kirigami.Units.cornerRadius
                    color: Kirigami.Theme.alternateBackgroundColor
                    RowLayout {
                        id: usageStats
                        anchors.fill: parent
                        anchors.margins: Kirigami.Units.largeSpacing
                        spacing: Kirigami.Units.largeSpacing

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0
                            PlasmaComponents.Label {
                                text: view.formatCost(view.usageTotals.costUsd)
                                font.weight: Font.DemiBold
                                font.pixelSize: Math.round(Kirigami.Theme.defaultFont.pixelSize * 1.5)
                            }
                            PlasmaComponents.Label {
                                text: i18n("Cost")
                                color: Kirigami.Theme.disabledTextColor
                                font: Kirigami.Theme.smallFont
                            }
                        }
                        ColumnLayout {
                            visible: view.showRequests
                            Layout.fillWidth: true
                            spacing: 0
                            PlasmaComponents.Label {
                                text: view.compactRequests(view.usageTotals.requests)
                                font.weight: Font.DemiBold
                                font.pixelSize: Math.round(Kirigami.Theme.defaultFont.pixelSize * 1.5)
                            }
                            PlasmaComponents.Label {
                                text: i18n("Requests")
                                color: Kirigami.Theme.disabledTextColor
                                font: Kirigami.Theme.smallFont
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0
                            PlasmaComponents.Label {
                                text: view.compactTokens(view.usageTotals.tokens)
                                font.weight: Font.DemiBold
                                font.pixelSize: Math.round(Kirigami.Theme.defaultFont.pixelSize * 1.5)
                            }
                            PlasmaComponents.Label {
                                text: i18n("Tokens")
                                color: Kirigami.Theme.disabledTextColor
                                font: Kirigami.Theme.smallFont
                            }
                        }
                    }
                }

                PlasmaComponents.Label {
                    text: i18n("Daily cost")
                    font.weight: Font.DemiBold
                }

                RowLayout {
                    visible: view.cloudUsage && view.cloudUsage.daily.length > 0
                    Layout.fillWidth: true
                    Layout.preferredHeight: Kirigami.Units.gridUnit * 4
                    spacing: Kirigami.Units.smallSpacing
                    Repeater {
                        model: view.cloudUsage ? view.cloudUsage.daily : []
                        delegate: ColumnLayout {
                            required property var modelData
                            readonly property bool isCurrent: modelData.partial
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            spacing: Kirigami.Units.smallSpacing / 2

                            PlasmaComponents.Label {
                                Layout.alignment: Qt.AlignHCenter
                                text: modelData.costUsd > 0 ? view.formatCost(modelData.costUsd) : ""
                                font.pixelSize: Kirigami.Theme.smallFont.pixelSize
                                font.weight: isCurrent ? Font.DemiBold : Font.Normal
                                color: isCurrent ? view.accentColor : Kirigami.Theme.disabledTextColor
                            }
                            Item {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Accessible.role: Accessible.Graphic
                                Accessible.name: i18n("%1: %2",
                                    Qt.formatDate(new Date(modelData.date + "T12:00:00"), "dddd"),
                                    view.formatCost(modelData.costUsd))
                                Rectangle {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    anchors.bottom: parent.bottom
                                    width: Kirigami.Units.gridUnit * 0.75
                                    height: modelData.costUsd > 0
                                        ? Math.max(3, parent.height * modelData.costUsd / view.maxUsageCost)
                                        : 0
                                    radius: width / 2
                                    color: isCurrent ? view.accentColor : view.faded(view.accentColor, 0.4)
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    PlasmaComponents.ToolTip.visible: containsMouse
                                    PlasmaComponents.ToolTip.text: i18n("%1 · %2 · %3 requests · %4 tokens",
                                        Qt.formatDate(new Date(modelData.date + "T12:00:00"), "ddd, MMM d"),
                                        view.formatCost(modelData.costUsd),
                                        view.compactRequests(modelData.requests),
                                        view.compactTokens(modelData.tokens))
                                }
                            }
                            PlasmaComponents.Label {
                                Layout.alignment: Qt.AlignHCenter
                                text: Qt.formatDate(new Date(modelData.date + "T12:00:00"), "ddd")
                                color: isCurrent ? view.accentColor : Kirigami.Theme.disabledTextColor
                                font.weight: isCurrent ? Font.DemiBold : Font.Normal
                            }
                        }
                    }
                }

                Rectangle {
                    visible: view.cloudUsage && view.cloudUsage.models.length > 0
                    Layout.fillWidth: true
                    implicitHeight: usageModels.implicitHeight + Kirigami.Units.largeSpacing * 2
                    radius: Kirigami.Units.cornerRadius
                    color: Kirigami.Theme.alternateBackgroundColor
                    ColumnLayout {
                        id: usageModels
                        anchors.fill: parent
                        anchors.margins: Kirigami.Units.largeSpacing
                        spacing: Kirigami.Units.smallSpacing

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing
                            PlasmaComponents.Label {
                                Layout.fillWidth: true
                                text: i18n("Model")
                                color: Kirigami.Theme.disabledTextColor
                                font: Kirigami.Theme.smallFont
                            }
                            PlasmaComponents.Label {
                                visible: view.showRequests
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 3
                                horizontalAlignment: Text.AlignRight
                                text: i18n("Requests")
                                color: Kirigami.Theme.disabledTextColor
                                font: Kirigami.Theme.smallFont
                            }
                            PlasmaComponents.Label {
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 2.8
                                horizontalAlignment: Text.AlignRight
                                text: i18n("Input")
                                color: Kirigami.Theme.disabledTextColor
                                font: Kirigami.Theme.smallFont
                            }
                            PlasmaComponents.Label {
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 2.8
                                horizontalAlignment: Text.AlignRight
                                text: i18n("Output")
                                color: Kirigami.Theme.disabledTextColor
                                font: Kirigami.Theme.smallFont
                            }
                            PlasmaComponents.Label {
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 2.2
                                horizontalAlignment: Text.AlignRight
                                text: i18n("Cost")
                                color: Kirigami.Theme.disabledTextColor
                                font: Kirigami.Theme.smallFont
                            }
                        }
                        Repeater {
                            model: view.cloudUsage ? view.cloudUsage.models : []
                            delegate: RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: Kirigami.Units.smallSpacing
                                PlasmaComponents.Label {
                                    Layout.fillWidth: true
                                    text: view.modelLabel(modelData.model)
                                    font: Kirigami.Theme.smallFont
                                    elide: Text.ElideRight
                                }
                                PlasmaComponents.Label {
                                    visible: view.showRequests
                                    Layout.preferredWidth: Kirigami.Units.gridUnit * 3
                                    horizontalAlignment: Text.AlignRight
                                    text: view.compactRequests(modelData.requests)
                                    font: Kirigami.Theme.smallFont
                                }
                                PlasmaComponents.Label {
                                    Layout.preferredWidth: Kirigami.Units.gridUnit * 2.8
                                    horizontalAlignment: Text.AlignRight
                                    text: modelData.inputTokens > 0 ? view.compactTokens(modelData.inputTokens) : "—"
                                    color: modelData.inputTokens > 0 ? Kirigami.Theme.textColor : Kirigami.Theme.disabledTextColor
                                    font: Kirigami.Theme.smallFont
                                }
                                PlasmaComponents.Label {
                                    Layout.preferredWidth: Kirigami.Units.gridUnit * 2.8
                                    horizontalAlignment: Text.AlignRight
                                    text: modelData.outputTokens > 0 ? view.compactTokens(modelData.outputTokens) : "—"
                                    color: modelData.outputTokens > 0 ? Kirigami.Theme.textColor : Kirigami.Theme.disabledTextColor
                                    font: Kirigami.Theme.smallFont
                                }
                                PlasmaComponents.Label {
                                    Layout.preferredWidth: Kirigami.Units.gridUnit * 2.2
                                    horizontalAlignment: Text.AlignRight
                                    text: view.formatCost(modelData.costUsd)
                                    font.weight: Font.DemiBold
                                    font.pixelSize: Kirigami.Theme.smallFont.pixelSize
                                }
                            }
                        }
                    }
                }
            }

            ColumnLayout {
                visible: view.hasLocalActivity
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing
                RowLayout {
                    Layout.fillWidth: true
                    PlasmaExtras.Heading { Layout.fillWidth: true; text: i18n("Last 7 days"); level: 3 }
                    PlasmaComponents.Label {
                        visible: !!view.record
                        text: i18n("%1 prompts · %2 sessions",
                            view.compactNumber(view.record.localActivity.totals.prompts),
                            view.compactNumber(view.record.localActivity.totals.sessions))
                        color: Kirigami.Theme.disabledTextColor
                        font: Kirigami.Theme.smallFont
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Kirigami.Units.gridUnit * 5
                    spacing: Kirigami.Units.smallSpacing
                    Repeater {
                        model: view.record ? view.record.localActivity.daily : []
                        delegate: ColumnLayout {
                            required property var modelData
                            readonly property bool isToday: modelData.date === view.today.date
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            spacing: Kirigami.Units.smallSpacing / 2

                            PlasmaComponents.Label {
                                Layout.alignment: Qt.AlignHCenter
                                text: modelData.tokens > 0 ? view.compactNumber(modelData.tokens) : ""
                                font.pixelSize: Kirigami.Theme.smallFont.pixelSize
                                font.weight: isToday ? Font.DemiBold : Font.Normal
                                color: isToday ? view.accentColor : Kirigami.Theme.disabledTextColor
                            }
                            Item {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Accessible.role: Accessible.Graphic
                                Accessible.name: i18n("%1: %2 tokens",
                                    Qt.formatDate(new Date(modelData.date + "T12:00:00"), "dddd"),
                                    view.compactNumber(modelData.tokens))
                                Rectangle {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    anchors.bottom: parent.bottom
                                    width: Kirigami.Units.gridUnit * 0.75
                                    height: Math.max(3, parent.height * modelData.tokens / view.maxDailyTokens)
                                    radius: width / 2
                                    color: isToday ? view.accentColor : view.faded(view.accentColor, 0.4)
                                }
                                MouseArea {
                                    id: barMouse
                                    anchors.fill: parent
                                    hoverEnabled: true

                                    PlasmaComponents.ToolTip.visible: containsMouse
                                    PlasmaComponents.ToolTip.text: i18n("%1 · %2 tokens",
                                        Qt.formatDate(new Date(modelData.date + "T12:00:00"), "ddd, MMM d"),
                                        view.compactNumber(modelData.tokens))
                                }
                            }
                            PlasmaComponents.Label {
                                Layout.alignment: Qt.AlignHCenter
                                text: Qt.formatDate(new Date(modelData.date + "T12:00:00"), "ddd")
                                color: isToday ? view.accentColor : Kirigami.Theme.disabledTextColor
                                font.weight: isToday ? Font.DemiBold : Font.Normal
                            }
                        }
                    }
                }
            }

            ColumnLayout {
                visible: view.hasLocalActivity && view.record.localActivity.models.length > 0
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing
                PlasmaExtras.Heading { text: i18n("Models"); level: 3 }
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: modelList.implicitHeight + Kirigami.Units.largeSpacing * 2
                    radius: Kirigami.Units.cornerRadius
                    color: Kirigami.Theme.alternateBackgroundColor
                    ColumnLayout {
                        id: modelList
                        anchors.fill: parent
                        anchors.margins: Kirigami.Units.largeSpacing
                        spacing: Kirigami.Units.smallSpacing
                        Repeater {
                            model: view.record ? view.record.localActivity.models : []
                            delegate: RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                PlasmaComponents.Label { Layout.fillWidth: true; text: modelData.model; elide: Text.ElideRight }
                                PlasmaComponents.Label { text: view.compactNumber(modelData.totalTokens); font.weight: Font.DemiBold }
                            }
                        }
                    }
                }
            }
        }
    }
}
}
