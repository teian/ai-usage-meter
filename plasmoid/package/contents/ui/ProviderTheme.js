.pragma library

var colors = {
    claude: "#D97757",
    codex: "#10A37F",
    gemini: "#4285F4",
    mistral: "#FA520F",
    openrouter: "#8B5CF6",
    ollama: "#4B4B4B",
    zai: "#3B82F6"
}

var fallbackColor = "#7F7F7F"

function accentColor(providerId) {
    return colors[providerId] || fallbackColor
}

function usageColor(providerId, textColor) {
    return providerId === "ollama" ? textColor : accentColor(providerId)
}
