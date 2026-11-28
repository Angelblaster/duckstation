// SPDX-License-Identifier: GPL-3.0
// Runtime UI translation for the NoGUI (Nintendo Switch) frontend.

#pragma once

#include <string>
#include <string_view>

class SettingsInterface;

namespace NoGUITranslation {

/// Loads the translation table for the configured language ([Main] Language, default "ko") from
/// resources/translations/<language>.tsv and configures the ImGui font/glyph ranges for it.
/// Must be called after the folders and base settings have been loaded, before ImGui is initialized.
void Initialize(SettingsInterface& si);

/// Returns the translated string for the given context/source pair, or nullptr if there is none.
const std::string* Lookup(std::string_view context, std::string_view msg);

/// Returns the active language code, or an empty string if no translation is loaded.
const std::string& GetLanguage();

} // namespace NoGUITranslation
