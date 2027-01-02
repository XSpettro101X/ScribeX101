# ScribeX101

**English** · [Italiano](README.it.md)

**One Windows program to translate Bethesda game mods and build them.** Open a mod or an existing translation, work in a table with colours and filters like the ones in EET4, get help from databases and automatic tools, then write a translated copy of the mod.

It reads and writes the files of both EET4 (ESP-ESM Translator) and xTranslator, so you can keep your old work and your databases.

ScribeX101 is **not meant to replace EET4 or xTranslator**. They are the tools the community knows and trusts, and they still do things this program does not. ScribeX101 is a modern take on the same craft: the classic way of working, in one tidy window, with files that go back and forth between all three. Use it on its own or next to them.

**[Download ScribeX101 for Windows](https://github.com/XSpettro101X/ScribeX101/releases/latest)**: take the `.zip` under *Assets*, extract it and open `ScribeX101.exe`. There is nothing to install.

![The ScribeX101 window with an invented sample mod](docs/img/bench-en.png)

*The mod in the pictures is invented.*

## Contents

- [What it can do](#what-it-can-do)
- [Supported games](#supported-games)
- [Supported files](#supported-files)
- [Installation](#installation)
- [Quick start](#quick-start)
- [The workbench](#the-workbench)
- [Row colours](#row-colours)
- [Translation aids](#translation-aids)
- [Databases and My terms](#databases-and-my-terms)
- [Online translation](#online-translation)
- [Checks](#checks)
- [When a mod is updated](#when-a-mod-is-updated)
- [Building the translated mod](#building-the-translated-mod)
- [Saving and exchanging translations](#saving-and-exchanging-translations)
- [Claude and ChatGPT](#claude-and-chatgpt)
- [Languages and appearance](#languages-and-appearance)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Coming from EET4 or xTranslator](#coming-from-eet4-or-xtranslator)
- [Your data and privacy](#your-data-and-privacy)
- [Known limits](#known-limits)
- [For developers](#for-developers)
- [Useful links](#useful-links)
- [Licence and credits](#licence-and-credits)

## What it can do

- Opens plugins (`.esp`, `.esm`, `.esl`, and `.omwaddon` and `.omwgame` of OpenMW), translations (`.eet`, `.sst`), MCM menus, FOMOD installers, the `.yaml` texts of OpenMW mods and the `.json` texts of Oblivion Remastered mods.
- Keeps up to **10 mods open** in tabs.
- Saves your work as `.eet` or `.sst`, and exports to `.csv` and to the XML of xTranslator and EET4.
- **Builds the translated mod**, then reads it back to check that every text is in place. The original is never overwritten.
- Fills rows from databases, identical rows, rules and patterns learned from your own translations.
- Shows suggestions for each row: exact matches, similar texts, terms and earlier versions.
- Finds missing codes, wrong numbers, spacing problems, typing slips and inconsistent names.
- Recovers a translation when the mod is updated, and shows what changed in the original.
- Translates with DeepL, or helps you copy and paste through any website.
- Lets **Claude and ChatGPT** work on the open mods, if you allow it.
- Has an interface in 11 languages, with themes and colours you can change.

## Supported games

| Game | Tested | Notes |
|---|---|---|
| Fallout: New Vegas | yes | |
| Fallout 3 | yes | shares its settings with New Vegas |
| Fallout 4 | yes | normal and localized plugins |
| Skyrim | yes | normal and localized plugins |
| Skyrim Special Edition | yes | normal and localized plugins |
| Starfield | yes | normal and localized plugins |
| Fallout 76 | **not on a real mod** | the program warns you before building |
| Oblivion | yes | few mods tried, so the program warns you before building |
| Oblivion Remastered | files only | plugins and MagicLoader `.json` files of real mods; never tried in the game |
| Morrowind | yes | the program warns you before building; some names cannot be translated: see [Known limits](#known-limits) |

"Tested" here means that the texts were written into the mod and read back correctly. See also [Known limits](#known-limits).

## Supported files

| File | Open | Save or export | Use as a database | Import into an open mod |
|---|:-:|:-:|:-:|:-:|
| `.esp` `.esm` `.esl` `.omwaddon` `.omwgame` plugin | ✓ | ✓ (Build mod) | | ✓ (translated copy) |
| `.eet` EET4 translation | ✓ | ✓ | ✓ | ✓ |
| `.sst` xTranslator dictionary | ✓ | ✓ | ✓ | ✓ |
| `.csv` spreadsheet | | ✓ | ✓ | ✓ |
| `.xml` exported by xTranslator or EET4 | | ✓ | | ✓ |
| MCM `.txt` and `config.json` | ✓ | ✓ (Build mod) | | |
| FOMOD `ModuleConfig.xml` and `info.xml` | ✓ | ✓ (Build mod) | | |
| OpenMW `l10n/<mod>/en.yaml` | ✓ | ✓ (Build mod) | | |
| Oblivion Remastered: `.json` for MagicLoader | ✓ | ✓ (Build mod) | | |
| `.strings` `.dlstrings` `.ilstrings` | read with their plugin | ✓ (Build mod) | | |

- **Localized plugins** keep their texts in separate `.strings` files. The program reads them from the `Strings` folder or from a `.ba2` or `.bsa` archive next to the plugin, and writes new ones in your language.
- **MCM**: codes that start with `$` are kept, and only the text shown to the player is translated. The encoding of the file is preserved.
- **FOMOD**: the names of steps, groups and options are read too, besides descriptions. Paths and flags are left alone.
- **OpenMW `.yaml`**: Build mod writes the file with the name of your language, such as `it.yaml`: put it next to `en.yaml`, in the same `l10n` folder. Values in braces, such as `{name}`, must stay as they are; comments and the rest of the file are kept.
- **Oblivion Remastered**: its plugins often hold a key, such as `LOC_FN_Boat`, and the text is in a `.json` file of the `MagicLoader` folder. Translate that file and put the built one in place of the original, then run MagicLoader again. In the plugin the keys are shown but locked.

## Installation

ScribeX101 is a single file, `ScribeX101.exe`, of about 40 MB. It runs on Windows and installs nothing: put it where you like and open it. You do not need Python.

Get it from the [latest release](https://github.com/XSpettro101X/ScribeX101/releases/latest): take the `.zip` under *Assets* and extract it.

To update, replace the old `ScribeX101.exe` with the new one: settings, databases and translations stay where they are. The program tells you at the bottom right when a new version is out.

Version 0.8.0 and earlier kept settings and databases in an older format. A newer version converts them the first time it starts, which takes a few seconds with large databases, and leaves a dated copy of the settings in the data folder. After that, use only the new version.

The program is **not digitally signed** yet, so Windows may show a SmartScreen warning the first time. If you trust where the file came from, choose **More info › Run anyway**. If Smart App Control is on, Windows may block the program without offering that choice.

## Quick start

1. **Open** a mod, or a translation you had started. You can also drop the file on the window.
2. Check the two languages under the name of the mod. They are changed in **File › Settings**.
3. Add your databases in **Databases**, if you have any, then press **Auto-fill**.
4. Choose a row, write the translation below and press **Ctrl+Enter**. The row is validated and the program moves to the next one.
5. Press **Check** to look for common mistakes.
6. **Save** to continue another day.
7. Press **Build mod** to write the translated mod, in a different folder from the original.
8. Keep the file name as it is and put the new file in the game's `Data` folder in place of the original. **Keep a copy of the original.** Localized plugins produce `.strings` files, which go in `Data\Strings`.

**Save and Build mod are different.** Save keeps your work in a translation file. Build mod writes the file the game uses.

## The workbench

- **Columns**: Group, ID, EDID, Field, Original, Translation and Origin. Click a heading to sort; the third click restores the order of the mod.
- **✓ on each row**: one click validates the row, another takes the validation back.
- **Origin** tells where each translation comes from: written by hand, a database, the glossary, DeepL, an assistant, an imported file. The program remembers it on your computer, because `.eet` and `.sst` have no place for it. Rows translated earlier or elsewhere stay blank.
- **A filter box above each column.** Several filters work together, and the eraser clears them all.
- **Colour buttons**: one click hides or shows a colour. A double-click leaves only that one.
- **Groups on the left**: weapons, books, quests, dialogue and so on, each with its count of validated and total rows.
- **Search box**: looks in the original, the translation and the record name.
- **Editor at the bottom**: original on the left, translation in the middle, suggestions on the right. If a code or number is missing it appears above the translation, and one click inserts it.
- **Tabs**: open up to 10 mods. Each one keeps its own filters, selected row and undo history. With a single mod the tab bar stays hidden.
- **Undo and redo** work on every change to the translations, including automatic ones, which count as one step.

The search box and the column filters accept these forms:

| You write | You see |
|---|---|
| `iron` | rows that contain "iron" |
| `!iron` | rows without "iron" |
| `=Iron` | rows that are exactly "Iron" |
| `iron \|\| steel` | rows with either word |
| `iron && sword` | rows with both words |

**Replace** (Ctrl+H) changes words in the translations shown. It can respect capitals, use regular expressions, and tells you how many rows will change before you confirm.

## Row colours

The colours follow those of EET4, with softer tints so the text stays readable.

| Colour | Meaning | Goes into the mod |
|---|---|---|
| Theme background | to translate | no, the original text stays |
| Orange | translated, to review | yes |
| Green | validated by a person | yes |
| Red | suspicious | only if you ask |
| Pink | from your database | only if you ask |
| Light green | from a translated mod | only if you ask |
| Light blue | translated automatically | only if you ask |
| Magenta | same as the original | only if you ask |
| Blue | translated online | only if you ask |
| Yellow | match without punctuation | only if you ask |
| Cyan | from an identical text | only if you ask |
| Violet | script source, for reference | no |

The less common colours come from `.eet` files made with EET4 and are preserved. What ScribeX101 fills in by itself becomes **orange**, because someone still has to read it. Script rows are hidden until you turn their colour on.

## Translation aids

**Auto-fill** (the toolbar button, or F5 for the selected rows) looks for a translation in:

- the glossary of the mod;
- identical rows already translated in the mod;
- your active databases, in the order you chose;
- your rules;
- patterns learned from the mod.

It can also accept texts that differ only in numbers ("Level 5 Guard" also works for "Level 8 Guard", with the right number), or only in capitals and final punctuation. Databases of other games are used only if you tick the option. Rows filled this way are never marked as validated. If you prefer to work without it, turn it off in **File › Settings**: the button, the menu entries and F5 are gone, and the assistants cannot use it either.

**Glossary of the mod.** Decide once what something is called in this mod, and which names stay as they are: just leave the translation blank. Open it from **Tools › Glossary of this mod**, or select the term and press Ctrl+Shift+G. It comes first in suggestions and Auto-fill, DeepL respects it, and **Check** lists the rows that do not follow it. Each mod has its own, one for each pair of languages.

**Learned patterns.** If you translated "Pistol Scope", "Rifle Scope" and "Shotgun Scope" in the same way, the other scopes follow. At least three examples must agree. This runs on your computer, with no AI and no connection. Grammatical gender can still be wrong, so read the results.

**Rules.** A rule translates texts that follow a pattern: `Scroll of {x}` becomes `Pergamena di {x}`. The variable part is translated with your databases and the rest of the mod. With more than one, use `{x1}` and `{x2}`. You can import the `TradAuto*.xml` files of EET4.

**Suggestions** appear next to the editor: identical texts, similar texts with their percentage, terms contained in the row, learned patterns and earlier versions. One click uses a suggestion, or inserts a term where the cursor is.

**Identical rows.** When you translate a row, the untranslated rows with the same original can receive the same text. You can turn this off, or do it by hand with Ctrl+F6.

## Databases and My terms

A database is a collection of finished translations, such as the official texts of a game. **ScribeX101 does not include any**, because those texts belong to their owners. You add files you already have:

- the `BDD_*.eet` files in the `BDD` folder of EET4;
- `.sst` dictionaries from xTranslator;
- `.csv` files;
- your own finished translations.

A large database takes a few seconds to add, only the first time. You can then turn each one on or off, change its priority, search it (F3), correct entries and export it: the window opens in the ScribeX101 database folder, `%APPDATA%\ScribeX101\databases`. There is no limit to how many you can add.

**My terms** is your personal database, one for each pair of languages. Add rows with Ctrl+F10, or let the program add every row you validate.

## Online translation

**Translate online** works in two ways:

- **DeepL**, with your own API key, free or paid. Before sending, the program shows how many characters will be used. You can check the key and see the monthly usage.
- **Any website**: the program prepares numbered text to copy, you paste it into the site you prefer, then paste the result back.

With DeepL, codes such as `<Alias=Player>`, `%s` and `[pagebreak]` and the glossary terms are protected. If they come back damaged, the row is left out and counted. Translated rows remain to be reviewed.

## Checks

**Check** (F7) looks at the translated rows and groups what it finds:

| Check | What it finds |
|---|---|
| Codes differ | codes such as `<mag>`, `%s` or `[pagebreak]` missing or changed |
| Numbers differ | a number present on one side only |
| Line breaks differ | a different number of lines |
| Final punctuation differs | one text ends with a mark and the other does not |
| Spaces | double spaces, or different spaces at the ends |
| First letter | capital on one side only |
| Same as the original | text left identical, which is fine for names |
| Characters the game cannot store | letters that would stop the build |
| Same text, different translations | one original translated in several ways |
| Typing slips | repeated words, wrong accents or apostrophes |
| Different from the glossary | the original contains a glossary term and the translation does not use it |
| Names that do not match | a text that names something in the mod differently from its own name |

Each group opens the rows concerned. Spaces, final punctuation and typing slips can be corrected all at once. These are hints: a difference can be intentional.

## When a mod is updated

1. Open the new version of the mod.
2. Press **Import** and choose your old translation.
3. Rows with an unchanged original get their translation back.
4. The program lists the texts the author changed, shows what is different and keeps your old translation among the suggestions.

If the mod you open already has a translation, next to it or saved with ScribeX101, the program offers to open it.

**Compare** shows only the rows that differ from another file. It also works between different formats, such as an `.eet` and an `.sst`.

## Building the translated mod

A translation file holds only the texts, so building also needs the **original mod**. ScribeX101 finds it by itself if it remembers it from when you saved, or if it is in the same folder with the same name; otherwise choose it with **File › Link the original plugin**.

1. Press **Build mod** (Ctrl+B).
2. The program shows how many rows are validated, to review and untranslated, and warns you if codes or numbers differ.
3. Choose whether to write only validated rows, or also the doubtful ones.
4. Choose a folder: the window opens in the `builds` folder of that mod. The original cannot be overwritten.
5. ScribeX101 writes the mod, **reads it back and compares every text**. If everything is in place it says "Done"; otherwise it lists what is not.

Only the texts are changed. Everything else in the plugin is copied as it is, and the extension stays the same. If the original text of a row does not match the one in the plugin, that row is not written and is reported.

Some languages may need a mod that adds their fonts to the game.

## Saving and exchanging translations

| Format | Use it to | Keep in mind |
|---|---|---|
| `.eet` | work in ScribeX101 or EET4 | keeps states and colours |
| `.sst` | work with xTranslator | does not remember validated rows or script texts |
| `.xml` for xTranslator | import into xTranslator | translated rows only |
| `.xml` for EET4 | import into EET4 | translated rows only; xTranslator reads it too, as partial rows |
| `.csv` | use a spreadsheet | exports the rows shown |

**Ctrl+S** asks whether to save as `.eet` or `.sst`. Tick **Save like this for the rest of the session** and it stops asking until you close the program. MCM, FOMOD, `.yaml` and MagicLoader files are always saved as `.eet`.

The first time you save, ScribeX101 creates a folder for the mod and offers it from then on. You can always choose another place, and a translation you opened from elsewhere is still saved where it was.

```
%APPDATA%\ScribeX101\translations
└─ Name of the mod
   ├─ saves     .eet and .sst files
   ├─ builds    translated mods
   └─ exports   .csv and .xml files, created when you export
```

The exports use the rows you see, so you can filter first and export only part of a mod.

Unsaved work is **copied automatically** about every 20 seconds, less often on very large mods. If the program closes unexpectedly, reopen the file and it offers to restore the copy.

## Claude and ChatGPT

ScribeX101 includes an MCP server, the connection Claude and ChatGPT use to work with other programs. They act on the mods open in the window, and you see the changes as they happen.

**It is off until you allow it.** Open **Tools › Claude and ChatGPT**, tick the permission and press **Connect** next to the program you use:

| Program | What the button does |
|---|---|
| Claude for Windows | prepares an extension and opens it; you confirm in Claude |
| Claude Code | adds the server to your user settings |
| ChatGPT for Windows and Codex | adds a section to `~/.codex/config.toml`, keeping a copy of the file |
| ChatGPT in the browser | copies the commands for OpenAI's tunnel, which needs your own tunnel and API key |

If you move `ScribeX101.exe`, connect again.

You can then ask, for example:

- "Start the translation."
- "Translate the first 100 rows of Lighthouse."
- "How is this word translated in the official game?"
- "Check the mod and fix the missing codes."
- "Undo the last change."

You can also speak, if voice mode in your app can use connected tools. Mods can be called by name, and the program allows for abbreviations and transcription errors. If more than one mod matches, the assistant asks which.

<details>
<summary>The 15 tools available to the assistant</summary>

| Tool | What it does |
|---|---|
| `status` | lists open mods, languages, progress and databases |
| `open_mod` | finds and opens a mod by name or path |
| `list_rows` | reads rows, with filters and suggestions |
| `suggest_translations` | looks closely at a few rows |
| `search_database` | searches the official terms |
| `glossary` | reads and changes the glossary of the mod |
| `write_translations` | writes up to 200 rows at a time |
| `fill_automatically` | runs Auto-fill |
| `check_translations` | runs the checks |
| `undo_last` | undoes the assistant's last change |
| `save_translation` | saves an `.eet` or `.sst` |
| `build_mod` | builds the translated mod |
| `import_translations` | imports from another file |
| `export_translations` | exports `.csv` or XML |
| `close_mod` | closes a tab with nothing left to save |

</details>

**Safeguards**

- Validated rows, existing files and the row you are typing in are not touched, unless the assistant explicitly states that you agreed to replace validated rows or files.
- Every change can be undone with Ctrl+Z.
- The assistant is told not to validate rows unless you ask: green means that a person has read them.
- The original mod is never overwritten.

## Languages and appearance

**Interface, 11 languages**: English, Italian, French, German, Spanish, Portuguese, Polish, Russian, Chinese, Japanese and Arabic.

**Translation, 23 languages**, in any combination: English, Italian, French, German, Spanish, Latin American Spanish, Brazilian Portuguese, Polish, Russian, Simplified and Traditional Chinese, Japanese, Korean, Arabic, Turkish, Czech, Hungarian, Greek, Thai, Swedish, Danish, Norwegian and Finnish. The game must be able to display the characters.

**View › Appearance** lets you choose:

- seven themes (Light, Dark, Paper, Night, Terminal, Plum, High contrast) or the one Windows uses;
- six colours: background, accent and the four main row states;
- a colour-blind friendly palette;
- font, text size and row height;
- whether to show the names under the icons, the suggestions panel and the Origin column.

Colours that would make text hard to read are adjusted by the program.

![The appearance window](docs/img/appearance-en.png)

## Keyboard shortcuts

| Keys | Action |
|---|---|
| Ctrl+O | open |
| Ctrl+S / Ctrl+Shift+S | save, choosing the format / save as `.eet` |
| Ctrl+B | build the mod |
| Ctrl+Tab / Ctrl+Shift+Tab | next / previous mod |
| Ctrl+1 … Ctrl+9 | go to that tab |
| Ctrl+W | close the mod |
| Ctrl+Z / Ctrl+Y | undo / redo |
| Ctrl+F / Ctrl+H | find / replace |
| Ctrl+Enter | validate and continue |
| Ctrl+G | next untranslated row |
| F10 / Shift+F10 | validate / remove validation |
| Ctrl+Shift+F10 | mark as suspicious |
| F8 or Ctrl+D | copy the original |
| Ctrl+Del | clear the translation |
| Ctrl+F6 | apply to identical rows |
| Ctrl+F10 | add to My terms |
| Ctrl+Shift+G | add to the glossary |
| F3 | search the databases |
| F5 | auto-fill the selected rows |
| F7 | check |
| F12 | translate the selected rows online |
| Ctrl+I or Ctrl+L | import |
| Ctrl+T | light or dark theme |
| Ctrl+, | settings |
| F1 | quick guide |

## Coming from EET4 or xTranslator

**From EET4**

- Your `.eet` files open directly, with states and colours.
- Add the files in the `BDD` folder from **Databases**.
- Custom databases become **My terms**, and `TradAuto*.xml` files are imported into **Rules**.
- F3, F5, F8, F10, F12, Ctrl+F6 and Ctrl+F10 do what you expect.
- **Not included**: spell checker, bulk translation with Google or OpenAI keys, folder analysis, a general BSA/BA2 extractor, PEX scripts, the INNR window, book preview, conversion to a localized mod, DSD files and substitution matrices.

**From xTranslator**

- Open the `.sst`, then link the mod to see the rows still to translate. If name and folder match, it happens by itself.
- Your `.sst` dictionaries can be added in **Databases**.
- "Finalize" is **Build mod**, and "heuristic" matches are in **Suggestions**.

## Your data and privacy

- Settings, rules, glossaries, row origins, databases, saved translations and automatic copies are in `%APPDATA%\ScribeX101`.
- Texts leave your computer only when you use **DeepL**, paste them into a website yourself, or let **Claude or ChatGPT** read them. In those cases they go to the company that runs the service.
- When it starts, the program asks GitHub for the number of the latest version. It sends nothing about you or your mods, and you can turn it off in **File › Settings**.
- The DeepL key is stored encrypted by Windows, for your user account.
- Turning off the assistants' permission closes their access.

## Known limits

- No Oblivion or Morrowind mod built with ScribeX101 has been tried in the game.
- For Oblivion Remastered, ScribeX101 opens plugins and MagicLoader `.json` files, not the `.locres` tables of the game or the `Localization` section with several languages. Texts written directly in a plugin may appear in the game with `[NL]` in front, or with wrong accented letters: this depends on the game.
- In Morrowind, cell names, dialogue topic names and script texts cannot be translated: the game looks them up by name, and changing them would break doors, links and quests. The texts of choices and messages in dialogue results can be translated.
- Morrowind turns topic names inside the dialogue into links. If a translation no longer contains the name of a topic, the program tells you after building. It knows the topics of the mod and those of its master files, such as `Morrowind.esm`, when they are in the same folder.
- The original Morrowind engine has room for 31 characters in a name and 512 in a line of dialogue. Longer texts are written and listed; faction ranks over 31 are refused. OpenMW has no such limits, so its own files are not checked for length.
- xTranslator does not support Oblivion or Morrowind: an `.sst` of these games is only useful in ScribeX101. For EET4, use the `.eet`.
- Fallout 76 support has not been tried on a real plugin: the mods we found for this game are `.ba2` archives without one. The program warns you before building.
- Reading archives compressed with LZ4 (some `.bsa` of Skyrim Special Edition and `.ba2` of Starfield) has been checked only on sample archives. Uncompressed ones have been read from real mods of both games.
- In New Vegas, a script text can be written only if it is found in the compiled script. The others are reported.
- The program checks the files it writes, not how they behave in the game.

Always keep a copy of the original mod, and try the result in game before sharing it. Ask the author's permission before publishing a translation, if the mod requires it.

## For developers

The program is written in Python 3.14 with PySide6. To run it from the source, in the project folder:

```powershell
python -m pip install "PySide6-Essentials==6.12.1"
python run.py
```

| Folder | Content |
|---|---|
| `scribex101/` | the program; interface texts are in `locales/`, one file per language |
| `tools/build.ps1` | builds `dist\ScribeX101.exe` with PyInstaller; GitHub runs it for every release |
| `docs/` | pictures |
| `licenses/` | licences of the components it uses |

- `python run.py --mcp` starts the MCP server on standard input and output.
- The `SCRIBEX101_DATA` variable moves the data folder, so you can work on the code without touching your own data.
- A new interface text must be added to all 11 languages.
- Do not add Bethesda texts, databases or other people's mods to the repository.

## Useful links

- **Problems and ideas:** write them on [GitHub Issues](https://github.com/XSpettro101X/ScribeX101/issues). A free GitHub account is needed. For a problem, say which game and which version of ScribeX101 you use, and what you were doing.
- **Latest version:** [releases](https://github.com/XSpettro101X/ScribeX101/releases/latest).
- **Donations:** if ScribeX101 is useful to you, you can support it on [Ko-fi](https://ko-fi.com/xspettro101x). The program is free: donations are voluntary and unlock nothing.

In the program, these links are in **Help › Useful links**.

## Licence and credits

ScribeX101 is released under the [Mozilla Public License 2.0](LICENSE). The licences of the components it uses are in [`licenses/`](licenses/README.txt).

The lists of text fields for Skyrim, Starfield and Fallout 76 are based on the definitions of [xTranslator](https://github.com/MGuffin/xTranslator) (MPL-2.0). Those for Oblivion and Morrowind are based on the definitions of [xEdit](https://github.com/TES5Edit/TES5Edit) (MPL-2.0); the Morrowind format was also checked against [OpenMW](https://openmw.org) and [tes3](https://github.com/Greatness7/tes3).

ScribeX101 is an independent project. It is not affiliated with Bethesda, EET4, xTranslator, DeepL, Anthropic or OpenAI. Names and trademarks belong to their owners.
