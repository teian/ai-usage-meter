pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts

import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.plasma5support as Plasma5Support

PlasmoidItem {
    id: root

    // Must match the ComboBox order in configGeneral.qml.
    readonly property var providerIds: [
        "codex", "claude", "gemini", "mistral", "openrouter", "ollama", "zai"
    ]
    readonly property string defaultProvider:
        providerIds[plasmoid.configuration.defaultProviderIndex] || "ollama"
    property var providers: []
    property int selectedIndex: 0
    property bool selectionInitialized: false
    readonly property var record: providers.length > 0
        ? providers[Math.min(selectedIndex, providers.length - 1)]
        : null
    readonly property var activeProviders: providers.filter(function (provider) {
        return provider.account && provider.account.limits
            && provider.account.limits.length > 0
    })
    property string errorText: ""
    property bool refreshing: false
    property string lastUpdatedAt: ""
    property int refreshNonce: 0
    property string activeSource: ""
    property string loginSource: ""
    property string loginProvider: ""
    property string loginError: ""

    function enabledProviderIds() {
        const configuration = plasmoid.configuration
        const ids = []
        if (configuration.enableCodex !== false) ids.push("codex")
        if (configuration.enableClaude !== false) ids.push("claude")
        if (configuration.enableGemini !== false) ids.push("gemini")
        if (configuration.enableMistral !== false) ids.push("mistral")
        if (configuration.enableOpenRouter !== false) ids.push("openrouter")
        if (configuration.enableOllama !== false) ids.push("ollama")
        if (configuration.enableZai !== false) ids.push("zai")
        return ids
    }

    function applySettings() {
        selectionInitialized = false
        refresh(true)
    }

    function refresh(force) {
        if (activeSource) {
            executable.disconnectSource(activeSource)
            activeSource = ""
        }
        const ids = enabledProviderIds()
        if (ids.length === 0) {
            providers = []
            selectedIndex = 0
            selectionInitialized = false
            refreshing = false
            errorText = i18n("Enable a provider in the settings.")
            return
        }
        refreshing = true
        errorText = ""
        refreshNonce++
        // The command writes one snapshot and only hits a provider when the
        // snapshot is older than max-age. A manual refresh uses max-age 0.
        // The timer runs one minute after the configured age so timer jitter
        // cannot skip a refresh.
        const minutes = Math.max(5, Number(plasmoid.configuration.refreshMinutes) || 5)
        const maxAge = force ? 0 : Math.max(60, minutes * 60 - 60)
        let command = aumCommand() + " status --json --max-age " + maxAge
        for (var i = 0; i < ids.length; i++)
            command += " --provider " + ids[i]
        activeSource = command + " #" + refreshNonce
        executable.connectSource(activeSource)
    }

    function aumCommand() {
        return '"' + String(Qt.resolvedUrl("../bin/aum")).replace(/^file:\/\//, "") + '"'
    }

    function login(providerId) {
        if (loginSource)
            return
        loginError = ""
        loginProvider = providerId
        refreshNonce++
        // exec keeps one process, so cancelling stops the sign-in itself.
        loginSource = "exec " + aumCommand() + " login " + providerId + " #" + refreshNonce
        executable.connectSource(loginSource)
    }

    function finishLogin() {
        if (loginSource)
            executable.disconnectSource(loginSource)
        loginSource = ""
        loginProvider = ""
    }

    function consumeLogin(data) {
        finishLogin()
        if (Number(data["exit code"]) === 0) {
            refresh(true)
            return
        }
        loginError = String(data.stderr || "").replace(/^error: /, "").trim()
            || i18n("The sign-in failed.")
    }

    function providerIndex(providerId) {
        for (var i = 0; i < providers.length; i++) {
            if (providers[i].provider && providers[i].provider.id === providerId)
                return i
        }
        return -1
    }

    function consumeOutput(source, data) {
        if (source === loginSource) {
            consumeLogin(data)
            return
        }
        executable.disconnectSource(source)
        if (source !== activeSource)
            return
        activeSource = ""
        refreshing = false
        if (Number(data["exit code"]) !== 0) {
            errorText = data.stderr || i18n("The usage command exited with an error.")
            return
        }
        try {
            const result = JSON.parse(data.stdout)
            providers = result.providers || []
            lastUpdatedAt = result.updatedAt
                || (providers.length > 0 ? providers[0].updatedAt || "" : "")
            if (!selectionInitialized && providers.length > 0) {
                const index = providerIndex(defaultProvider)
                // Wait for the default provider to appear instead of locking
                // onto index 0 from an early, partial snapshot.
                if (index >= 0) {
                    selectedIndex = index
                    selectionInitialized = true
                }
            }
            if (selectedIndex >= providers.length)
                selectedIndex = 0
            if (providers.length === 0)
                errorText = i18n("No enabled AI tools were found.")
        } catch (error) {
            errorText = i18n("The usage command returned invalid data: %1", error.toString())
        }
    }

    Plasmoid.icon: "applications-internet"
    Plasmoid.status: record || errorText
        ? PlasmaCore.Types.ActiveStatus
        : PlasmaCore.Types.PassiveStatus
    toolTipMainText: i18n("AI Usage Meter")
    toolTipSubText: {
        if (root.compactProviders.length > 1)
            return ""
        if (root.record && root.record.account && root.record.account.limits.length > 0)
            return i18n("%1 · %2% used", root.record.provider.name,
                        Math.round(root.record.account.limits[0].usedPercent))
        return root.errorText || i18n("No usage data yet")
    }

    readonly property var compactProviders: {
        if (plasmoid.configuration.showProviderIndicators)
            return root.activeProviders
        if (root.record && root.record.account && root.record.account.limits
                && root.record.account.limits.length > 0)
            return [root.record]
        return root.activeProviders.length > 0 ? [root.activeProviders[0]] : []
    }

    compactRepresentation: Item {
        id: compact

        readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical

        implicitWidth: Math.max(Kirigami.Units.iconSizes.medium, gauges.implicitWidth)
            + Kirigami.Units.smallSpacing * 2
        implicitHeight: Math.max(Kirigami.Units.gridUnit, Kirigami.Units.iconSizes.medium,
                                 gauges.implicitHeight)
        Layout.minimumWidth: !vertical && indicators.count > 1 ? implicitWidth : 0
        Layout.minimumHeight: vertical && indicators.count > 1 ? implicitHeight : 0

        Kirigami.Icon {
            visible: indicators.count === 0
            anchors.centerIn: parent
            source: "applications-internet"
            implicitWidth: Kirigami.Units.iconSizes.smallMedium
            implicitHeight: Kirigami.Units.iconSizes.smallMedium
        }

        Grid {
            id: gauges
            anchors.centerIn: parent
            columns: compact.vertical ? 1 : Math.max(1, indicators.count)
            spacing: Kirigami.Units.smallSpacing

            Repeater {
                id: indicators
                model: root.compactProviders

                delegate: ProviderGauge {
                    id: gauge
                    required property var modelData

                    provider: modelData
                    popupOpen: root.expanded
                    onActivated: {
                        const index = root.providerIndex(gauge.modelData.provider.id)
                        if (index >= 0) {
                            root.selectedIndex = index
                            root.expanded = true
                        }
                    }
                }
            }
        }
    }

    fullRepresentation: UsageView {
        record: root.record
        providers: root.providers
        selectedIndex: root.selectedIndex
        errorText: root.errorText
        refreshing: root.refreshing
        lastUpdatedAt: root.lastUpdatedAt
        loginProvider: root.loginProvider
        loginError: root.loginError
        onLoginRequested: (providerId) => root.login(providerId)
        onLoginCancelled: root.finishLogin()
        onSettingsRequested: Plasmoid.internalAction("configure").trigger()
        onRefreshRequested: root.refresh(true)
        onProviderRequested: (index) => root.selectedIndex = index
    }

    Plasma5Support.DataSource {
        id: executable
        engine: "executable"
        onNewData: (source, data) => root.consumeOutput(source, data)
    }

    Timer {
        interval: 150
        repeat: false
        onTriggered: root.refresh(false)
    }

    Timer {
        // Provider clients have a five-minute floor; there is nothing useful
        // to fetch more often than that.
        interval: Math.max(5, Number(plasmoid.configuration.refreshMinutes) || 5) * 60 * 1000
        repeat: true
        running: true
        onTriggered: root.refresh(false)
    }

    Connections {
        target: plasmoid.configuration
        function onEnableCodexChanged() { root.applySettings() }
        function onEnableClaudeChanged() { root.applySettings() }
        function onEnableGeminiChanged() { root.applySettings() }
        function onEnableMistralChanged() { root.applySettings() }
        function onEnableOpenRouterChanged() { root.applySettings() }
        function onEnableOllamaChanged() { root.applySettings() }
        function onEnableZaiChanged() { root.applySettings() }
        function onDefaultProviderIndexChanged() {
            root.selectedIndex = 0
            root.selectionInitialized = false
            root.refresh(false)
        }
        function onRefreshMinutesChanged() { root.refresh(false) }
        function onKeyVersionChanged() { root.refresh(true) }
    }

    Component.onCompleted: root.refresh(false)
}
