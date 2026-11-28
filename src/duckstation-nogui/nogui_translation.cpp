// SPDX-License-Identifier: GPL-3.0
// Runtime UI translation for the NoGUI (Nintendo Switch) frontend.
//
// Translations are stored as UTF-8 tab separated text in resources/translations/<language>.tsv:
//
//   context<TAB>source<TAB>translation[<TAB>note]
//
// Lines starting with '#' are comments. Inside fields, "\n", "\t", "\r" and "\\" are escapes.
// The file is looked up in the user resources directory first (e.g. sdmc:/switch/duckstation/resources),
// then in the bundled RomFS, so translations can be tweaked on the SD card without rebuilding.

#include "nogui_translation.h"

#include "core/settings.h"

#include "util/imgui_manager.h"

#include "common/file_system.h"
#include "common/log.h"
#include "common/settings_interface.h"
#include "common/string_util.h"
#include "common/types.h"

#include "fmt/format.h"

#include <algorithm>
#include <array>
#include <bitset>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

Log_SetChannel(NoGUITranslation);

namespace NoGUITranslation {
namespace {
struct GlyphRange
{
  u16 first;
  u16 last;
};

struct LanguageInfo
{
  const char* code;
  const char* font; // relative to the resources directory, nullptr = keep the default font
};

// Always taken from the text font when a translation is active.
constexpr GlyphRange s_base_ranges[] = {
  {0x0020, 0x017F}, // Basic Latin, Latin-1 Supplement, Latin Extended-A
  {0x2010, 0x205E}, // General Punctuation
  {0x3000, 0x303F}, // CJK Symbols and Punctuation
  {0x3131, 0x318E}, // Hangul Compatibility Jamo
};

// Codepoints provided by the merged icon fonts (see ImGuiManager::AddIconFonts()). These must never come from the
// text font, otherwise the controller/keyboard prompt icons get replaced by plain text glyphs.
constexpr GlyphRange s_icon_font_ranges[] = {
  {0x2196, 0x2199}, {0x219e, 0x21a1}, {0x21b0, 0x21b3}, {0x21ba, 0x21c3}, {0x21c7, 0x21ca}, {0x21d0, 0x21d4},
  {0x21dc, 0x21dd}, {0x21e0, 0x21e3}, {0x21ed, 0x21ee}, {0x21f7, 0x21f8}, {0x21fa, 0x21fb}, {0x21fd, 0x21fe},
  {0x227a, 0x227f}, {0x2284, 0x2284}, {0x235e, 0x235e}, {0x2360, 0x2361}, {0x2364, 0x2366}, {0x23b2, 0x23b4},
  {0x23f4, 0x23f7}, {0x2427, 0x243a}, {0x243c, 0x243e}, {0x2460, 0x246b}, {0x24f5, 0x24fd}, {0x24ff, 0x24ff},
  {0x278a, 0x278e}, {0x27fc, 0x27fc}, {0xe000, 0xf8ff}, {0xff21, 0xff3a},
};

// Every Hangul syllable. Glyphs that are missing from the font file are skipped by ImGui, so with the bundled
// subset font this only rasterizes the syllables the font actually contains.
constexpr GlyphRange s_hangul_syllables = {0xAC00, 0xD7A3};

constexpr const char* DEFAULT_LANGUAGE = "ko";

constexpr LanguageInfo s_languages[] = {
  {"ko", "fonts/NotoSansKR-Regular.otf"},
};
} // namespace

static const LanguageInfo* GetLanguageInfo(std::string_view language);
static std::string MakeKey(std::string_view context, std::string_view msg);
static std::string UnescapeField(std::string_view field);
static size_t ParseTSV(std::string_view data);
static std::vector<u16> BuildGlyphRanges(bool whole_hangul_block);

static std::unordered_map<std::string, std::string> s_translations;
static std::string s_language;
} // namespace NoGUITranslation

const NoGUITranslation::LanguageInfo* NoGUITranslation::GetLanguageInfo(std::string_view language)
{
  for (const LanguageInfo& li : s_languages)
  {
    if (StringUtil::EqualNoCase(language, li.code))
      return &li;
  }

  return nullptr;
}

std::string NoGUITranslation::MakeKey(std::string_view context, std::string_view msg)
{
  std::string key;
  key.reserve(context.size() + 1 + msg.size());
  key.append(context);
  key.push_back('\x04');
  key.append(msg);
  return key;
}

std::string NoGUITranslation::UnescapeField(std::string_view field)
{
  std::string ret;
  ret.reserve(field.size());

  for (size_t i = 0; i < field.size(); i++)
  {
    const char ch = field[i];
    if (ch != '\\' || (i + 1) == field.size())
    {
      ret.push_back(ch);
      continue;
    }

    const char next = field[++i];
    switch (next)
    {
      case 'n':
        ret.push_back('\n');
        break;
      case 't':
        ret.push_back('\t');
        break;
      case 'r':
        ret.push_back('\r');
        break;
      case '\\':
        ret.push_back('\\');
        break;
      default:
        // Not an escape we know about, keep it verbatim.
        ret.push_back('\\');
        ret.push_back(next);
        break;
    }
  }

  return ret;
}

size_t NoGUITranslation::ParseTSV(std::string_view data)
{
  if (data.starts_with("\xEF\xBB\xBF"))
    data.remove_prefix(3);

  size_t count = 0;
  size_t line_number = 0;
  while (!data.empty())
  {
    line_number++;

    const size_t eol = data.find('\n');
    std::string_view line = data.substr(0, eol);
    data = (eol == std::string_view::npos) ? std::string_view() : data.substr(eol + 1);
    if (!line.empty() && line.back() == '\r')
      line.remove_suffix(1);
    if (line.empty() || line.front() == '#')
      continue;

    // context, source, translation. Anything after the third column (notes) is ignored.
    std::array<std::string_view, 3> fields;
    size_t num_fields = 0;
    while (num_fields < fields.size())
    {
      const size_t tab = line.find('\t');
      fields[num_fields++] = line.substr(0, tab);
      if (tab == std::string_view::npos)
        break;

      line = line.substr(tab + 1);
    }

    if (num_fields < fields.size())
    {
      Log_WarningFmt("Ignoring malformed translation line {}.", line_number);
      continue;
    }

    std::string translation = UnescapeField(fields[2]);
    if (fields[0].empty() || fields[1].empty() || translation.empty())
      continue;

    s_translations.insert_or_assign(MakeKey(UnescapeField(fields[0]), UnescapeField(fields[1])),
                                    std::move(translation));
    count++;
  }

  return count;
}

std::vector<u16> NoGUITranslation::BuildGlyphRanges(bool whole_hangul_block)
{
  // 8KB, keep it off the stack.
  const std::unique_ptr<std::bitset<0x10000>> used = std::make_unique<std::bitset<0x10000>>();
  const auto mark = [&used](const GlyphRange& range, bool value) {
    for (u32 cp = range.first; cp <= range.last; cp++)
      used->set(cp, value);
  };

  for (const GlyphRange& range : s_base_ranges)
    mark(range, true);
  if (whole_hangul_block)
    mark(s_hangul_syllables, true);

  // Everything the translation itself uses.
  for (const auto& it : s_translations)
  {
    const std::string& str = it.second;
    for (size_t offset = 0; offset < str.size();)
    {
      char32_t ch = 0;
      const size_t len = StringUtil::DecodeUTF8(str, offset, &ch);
      offset += std::max<size_t>(len, 1);
      if (ch >= 0x20 && ch <= 0xFFFF)
        used->set(static_cast<size_t>(ch));
    }
  }

  for (const GlyphRange& range : s_icon_font_ranges)
    mark(range, false);

  std::vector<u16> ranges;
  for (u32 cp = 0x20; cp < 0x10000;)
  {
    if (!used->test(cp))
    {
      cp++;
      continue;
    }

    const u32 first = cp;
    while (cp < 0x10000 && used->test(cp))
      cp++;

    ranges.push_back(static_cast<u16>(first));
    ranges.push_back(static_cast<u16>(cp - 1));
  }

  // List terminator.
  ranges.push_back(0);
  ranges.push_back(0);
  return ranges;
}

const std::string* NoGUITranslation::Lookup(std::string_view context, std::string_view msg)
{
  if (s_translations.empty())
    return nullptr;

  const auto it = s_translations.find(MakeKey(context, msg));
  return (it != s_translations.end()) ? &it->second : nullptr;
}

const std::string& NoGUITranslation::GetLanguage()
{
  return s_language;
}

void NoGUITranslation::Initialize(SettingsInterface& si)
{
  s_translations.clear();
  s_language.clear();

  const std::string language = si.GetStringValue("Main", "Language", DEFAULT_LANGUAGE);
  if (language.empty() || StringUtil::EqualNoCase(language, "en") || StringUtil::EqualNoCase(language, "en-US"))
  {
    Log_InfoPrint("Using the untranslated (English) user interface.");
    return;
  }

  // The language code becomes part of a path, don't let it escape the translations directory.
  if (language.find_first_of("/\\.:") != std::string::npos)
  {
    Log_ErrorFmt("Invalid language code '{}', using English.", language);
    return;
  }

  const std::string path = EmuFolders::GetOverridableResourcePath(fmt::format("translations/{}.tsv", language));
  std::optional<std::string> data = FileSystem::ReadFileToString(path.c_str());
  if (!data.has_value())
  {
    Log_ErrorFmt("Failed to read translation file '{}', using English.", path);
    return;
  }

  const size_t count = ParseTSV(data.value());
  if (count == 0)
  {
    Log_ErrorFmt("No translations found in '{}', using English.", path);
    return;
  }

  s_language = language;
  Log_InfoFmt("Loaded {} translated strings for '{}' from '{}'.", count, s_language, path);

  const LanguageInfo* li = GetLanguageInfo(language);
  if (!li || !li->font)
    return;

  const std::string font_path = EmuFolders::GetOverridableResourcePath(li->font);
  if (!FileSystem::FileExists(font_path.c_str()))
  {
    Log_ErrorFmt("Font '{}' is missing, translated text will not render correctly.", font_path);
    return;
  }

  // "font" (default): every Hangul syllable contained in the font file.
  // "translation": only the characters used by the translation (smallest font atlas).
  const std::string glyph_set = si.GetStringValue("Main", "FontGlyphSet", "font");
  const bool whole_hangul_block = !StringUtil::EqualNoCase(glyph_set, "translation");
  std::vector<u16> ranges = BuildGlyphRanges(whole_hangul_block);
  Log_InfoFmt("Using font '{}' with {} glyph ranges ({} glyph set).", font_path, (ranges.size() / 2) - 1,
              whole_hangul_block ? "font" : "translation");
  ImGuiManager::SetFontPathAndRange(font_path, std::move(ranges));
}
