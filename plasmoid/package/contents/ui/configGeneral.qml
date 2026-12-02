import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts

import org.kde.kirigami as Kirigami
import org.kde.plasma.plasma5support as Plasma5Support

Controls.ScrollView {
    id: config

    contentWidth: availableWidth
    contentHeight: formLayout.implicitHeight + Kirigami.Units.largeSpacing * 2
    clip: true
    background: null

    property alias cfg_refreshMinutes: refresh.value
    property alias cfg_defaultProviderIndex: defaultProvider.currentIndex
    property alias cfg_enableCodex: enableCodex.checked
    property alias cfg_enableClaude: enableClaude.checked
    property alias cfg_enableGemini: enableGemini.checked
    property alias cfg_enableMistral: enableMistral.checked
    property alias cfg_enableOpenRouter: enableOpenRouter.checked
    property alias cfg_enableOllama: enableOllama.checked
    property alias cfg_enableZai: enableZai.checked
    property alias cfg_keyVersion: keyVersion.value

    property string keyMessage: ""
    property string activeKeySource: ""

    function storeKey(provider, label) {
        if (config.activeKeySource)
            executable.disconnectSource(config.activeKeySource)
        const bin = '"' + String(Qt.resolvedUrl("../bin/aum")).replace(/^file:\/\//, "") + '"'
        const command = "if command -v kdialog >/dev/null 2>&1; then kdialog --password '" + label
            + "'; else zenity --password --title='" + label + "'; fi | " + bin + " key set " + provider
        config.activeKeySource = command + " #" + Date.now()
        config.keyMessage = ""
        executable.connectSource(config.activeKeySource)
    }

    Plasma5Support.DataSource {
        id: executable
        engine: "executable"
        onNewData: (source, data) => {
            if (source !== config.activeKeySource)
                return
            executable.disconnectSource(source)
            config.activeKeySource = ""
            const code = Number(data["exit code"])
            if (code === 0) {
                config.keyMessage = i18n("Saved in KWallet. The widget refreshes when you close settings.")
                keyVersion.value = keyVersion.value + 1
            } else if (code === 2) {
                config.keyMessage = i18n("No API key was entered.")
            } else {
                config.keyMessage = i18n("Could not save the key. Is kwallet-query installed?")
            }
        }
    }

    QtObject {
        id: keyVersion
        property int value: 0
    }

    Kirigami.FormLayout {
        id: formLayout
        x: Kirigami.Units.largeSpacing
        y: Kirigami.Units.largeSpacing
        width: Math.max(0, config.availableWidth - Kirigami.Units.largeSpacing * 2)

        Kirigami.Heading {
            text: i18n("Providers")
            level: 2
            Kirigami.FormData.isSection: true
        }

        Controls.CheckBox {
            id: enableCodex
            text: i18n("Codex — uses the Codex CLI login")
        }

        Controls.CheckBox {
            id: enableClaude
            text: i18n("Claude — uses the Claude Code CLI login")
        }

        Controls.CheckBox {
            id: enableGemini
            text: i18n("Gemini — uses the Gemini CLI login")
        }

        Controls.CheckBox {
            id: enableMistral
            text: i18n("Mistral — API key")
        }

        Controls.CheckBox {
            id: enableOpenRouter
            text: i18n("OpenRouter — API key")
        }

        Controls.CheckBox {
            id: enableOllama
            text: i18n("Ollama — ollama signin or API key")
        }

        Controls.CheckBox {
            id: enableZai
            text: i18n("z.AI — API key")
        }

        Controls.Label {
            Layout.fillWidth: true
            text: i18n("Claude, Codex, and Gemini use the logins stored by their CLIs. OpenRouter, z.AI, and Mistral use an API key; Ollama prefers ollama signin.")
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            wrapMode: Text.Wrap
        }

        Kirigami.Heading {
            text: i18n("Panel")
            level: 2
            Kirigami.FormData.isSection: true
        }

        Controls.ComboBox {
            id: defaultProvider
            Kirigami.FormData.label: i18n("Default provider:")
            model: [
                i18n("Codex"),
                i18n("Claude"),
                i18n("Gemini"),
                i18n("Mistral"),
                i18n("OpenRouter"),
                i18n("Ollama"),
                i18n("z.AI")
            ]
        }

        Controls.SpinBox {
            id: refresh
            Kirigami.FormData.label: i18n("Refresh interval:")
            from: 5
            to: 60
            editable: true
            textFromValue: (value) => i18np("%1 minute", "%1 minutes", value)
            valueFromText: (text) => parseInt(text)
        }

        Controls.Label {
            Layout.fillWidth: true
            text: i18n("Providers are polled at most once per five minutes.")
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            wrapMode: Text.Wrap
        }

        Kirigami.Heading {
            text: i18n("API keys")
            level: 2
            Kirigami.FormData.isSection: true
        }

        ColumnLayout {
            Layout.fillWidth: true
            Kirigami.FormData.label: i18n("Store in KWallet:")
            spacing: Kirigami.Units.smallSpacing

            Repeater {
                model: [
                    { name: i18n("OpenRouter"), provider: "openrouter", prompt: "OpenRouter API key" },
                    { name: i18n("z.AI"), provider: "zai", prompt: "z.AI API key" },
                    { name: i18n("Mistral"), provider: "mistral", prompt: "Mistral API key" },
                    { name: i18n("Ollama"), provider: "ollama", prompt: "Ollama API key" }
                ]
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing

                    Controls.Label {
                        Layout.fillWidth: true
                        text: modelData.name
                    }
                    Controls.Button {
                        text: i18n("Set Key…")
                        onClicked: config.storeKey(modelData.provider, modelData.prompt)
                    }
                }
            }

            Controls.Label {
                Layout.fillWidth: true
                visible: config.keyMessage.length > 0
                text: config.keyMessage
                font: Kirigami.Theme.smallFont
                color: Kirigami.Theme.disabledTextColor
                wrapMode: Text.Wrap
            }
        }

        Controls.Label {
            Layout.fillWidth: true
            text: i18n("The Ollama key is only needed when this machine is not signed in with ollama signin. Keys are stored in the AI Usage Meter folder in KWallet.")
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            wrapMode: Text.Wrap
        }
    }
}
