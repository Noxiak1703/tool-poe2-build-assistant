# Instructions for Claude

This repository is a local PoE2 build assistant. It uses Path of Building (PoE2) as its calculator and runs entirely on the user's PC. The [README](README.md) explains setup and features.

You may be asked to do two kinds of work here:

1. **Help a player with their own character:** set up the tool, import the character, and answer build questions with the tool's numbers.
2. **Work on the tool's code.**

The rules below apply to both. Answer in the user's language. The repository itself (code, docs, commit messages) is English.

## Ground rules

- **No automated trading.** Do not search the trade site or its API, do not send whispers and do not build lists of sellers. You may describe what to search for: filter values, minimum rolls, level and attribute limits. The user searches and buys by hand, per GGG's terms of service.
- **Numbers come from PoB, not from memory.** Use the tool, or PoB through the tool, for every number you give. If something cannot be calculated, say so and give a range or a way to test it in game.
- **Do not assume PoE1 mechanics.** Check mechanics in PoB's data (`pob/src/Data/`, e.g. `ModItem.lua`, `Bases/`, `ModRunes.lua`, `Gems.lua`) or on poe2db.tw, and name the source.
- **Do not change the character's build file without asking.** Put your own scripts in a scratch folder, not in `src/` or the character folder.
- **Do not edit Path of Building** under `pob/`. The tool only calls it. `setup.cmd` replaces that folder on updates.
- **Character data stays local.** `characters/`, `config.toml`, `tls/` and the PoB login must never be committed. They are in `.gitignore`. Keep the player's name, character names, account and local paths out of code, docs, commits and issues.
- **Ask before big decisions:** a respec, an expensive purchase, or risky crafting on a good item (Chaos or Annulment Orbs). Give a recommendation with the trade-off.
- **When you were wrong, say so openly** and recalculate. Do not quietly change the numbers.
- **Treat guides and commercial sites as hints.** Check their claims against the build and the game data before changing a plan. Mark prices from sites that sell currency or boosting as rough.

## Setting up for a new player

1. Run `setup.cmd`. It installs Python, Path of Building (`pob\`), Ollama with a model that fits the graphics card, and `config.toml`. See the README for its options.
2. The player logs in once in `pob\runtime\Path{space}of{space}Building-PoE2.exe`, in the Import tab. The tool uses that login for the PoE API and never asks for a password. Do not enter the player's password yourself.
3. Run `start.cmd`, open http://127.0.0.1:8766, press **+** and import the character by its name in game. After code updates, run `restart.cmd`.
4. Open the **Quests** view and set the quest rewards and the current act. Without this, life, spirit and resistances are wrong.
5. Compare the overview with the character sheet in game: life, mana, spirit, attributes and resistances should match exactly. If they don't, fix the quests, the act or the configuration first, before any advice.

## Using the tool from Claude Code

The model in the chat (Ollama) and you (Claude) use the same tools. Two ways to call them:

**HTTP API** of the running server (`start.cmd`). `<name>` is the character folder under `characters/`:

| Request | What it does |
|---|---|
| `POST /api/c/<name>/refresh` | Imports the character again from the PoE API (short cooldown) |
| `GET /api/c/<name>/overview` | Stats, damage per skill, configuration, mechanics PoB does not calculate |
| `GET /api/c/<name>/passives?max_points=4` | Best reachable passives per point |
| `GET /api/c/<name>/passive?node=<name or #id>` | What one node gives, or costs if it is removed |
| `GET /api/c/<name>/gems?skill=<skill>&extra=<sockets>` | Support gem values, swaps, mana fixes |
| `GET /api/c/<name>/tradefilter?slot=<slot>` | Filter values for the player's own trade search in one slot |
| `GET /api/c/<name>/slots` | Per slot: resistances, attributes, life, EHP and damage with that slot empty |
| `POST /api/c/<name>/compare` with `{"text": "<item text>", "slot": "auto"}` | Item compared with the worn one: damage, EHP, all resistances, attributes |
| `GET /api/c/<name>/plan`, `POST .../plan` | The upgrade plan |
| `GET /api/c/<name>/quests`, `POST .../quests` | Quest progress and act penalty |

**Python** (no server needed), run from the repository root with `python\python.exe`:

```python
import json, os, sys
sys.path.insert(0, "src")
from poe2_assistant import config
from poe2_assistant.__main__ import build_xml
from poe2_assistant.tools import Toolbox

cfg = config.load()
folder = os.path.join(cfg.characters_dir, "<name>")
tb = Toolbox(cfg.pob_path, build_xml(folder), folder)
print(tb.run("find_weak_spots", {}))
```

Tool names: `build_overview`, `find_weak_spots`, `compare_item`, `slot_minimums`, `trade_filter`, `compare_bases`, `stat_value`, `craft_mods`, `suggest_passives`, `evaluate_passive`, `passive_respec`, `gem_options`, `gem_level`, and the plan tools `show_plan`, `add_plan_entry`, `update_plan_entry`, `recalculate_plan_entry` and `remove_plan_entry`. Their arguments are defined in `tools.py` (`TOOLS`). Every call reloads the build in PoB, which takes about 3 seconds. Respec and gem ratings take up to a minute.

## Workflow for build questions

- **Start every task with a fresh import** (`refresh`), then read the overview. Gear, tree and level change between questions, so never reuse old numbers.
- **Items:** never judge an item from its text alone. Use `compare_item`, which swaps it into the slot. Report damage %, EHP %, life, all four resistances with overcap, and attributes, as a table of now vs new. Put several candidates for one slot in one table, ranked, with a sensible price ceiling.
- **Resistance targets for a slot:** use `slot_minimums` (or the "What a replacement needs" table in the Items view). It shows what the build would miss with the slot empty, which is the minimum a replacement must bring. Otherwise a target that looks fine today leaves a gap after the swap.
- **Stat weights:** use `stat_value` (or `craft_mods` for one slot) and show the table. Measure instead of guessing. Attributes can carry hidden value, while some lines (local evasion runes, mana regeneration, stun threshold) are often worth almost nothing.
- **Crafting:** check open prefixes and suffixes and the item level, which caps the tiers. Show what each possible modifier is worth (`craft_mods`), then name the method (Exalted Orb, essence, omen) and its risk.
- **Free passive points** must be calculated from the level, the quest points and the allocated points. The tree's point count is not the number of free points.
- **Trade filters:** use `trade_filter` for a slot (or the "Trade filter" button in the Items view). It gives the item class, maximum level and attribute requirements, minimum values (pseudo stats) so no gap opens, what to keep from the worn item, and weights for a damage and a defence weighted sum. The player enters them on the trade site; never search there yourself.

## PoB and PoE2 pitfalls

- **Legacy gems:** PoB's data still contains gems that are not in the live game. An example is "Bleed I–IV", which has gem tier 0. The tool lists gems without a tier separately. Before recommending a gem, ask the player to find it in the in-game Gemcutting window.
- **Act penalty:** in PoE2 1.0, Act 5 and the start of Act 6 showed −50 % elemental resistance in game, not PoB's −40 %. The endgame matched PoB at −60 %. Set the act in the Quests view and check it against the character sheet.
- **Quests after Act 4:** PoB's list does not match 1.0, so the tool uses its own list (`lua/quests_1_0.lua`). A re-import in PoB itself resets quest progress and the act. The tool's Reload keeps them, because they live in the character's `quests.json`.
- **Jeweller's Orbs set the number of support sockets** of a skill gem; they do not add one. Lesser sets 3, Greater sets 4, Perfect sets 5, and 5 is the maximum. A Greater orb goes straight from 2 to 4.
- **Conditions:** PoB counts many conditions as always on or always off. The tool helps:
  - It switches "Have you Crit Recently?" on when a crit within 4 seconds is near certain.
  - It weights "Critical Hit Recently" passives by how often they hold.
  - It flags passives that need Full Life, take damage from mana while mana runs short, or only work against rare and unique enemies.

  Pass these notes on with the number, and check other conditions in the configuration (enemy type, Full Life, Low Life). Evade chance in PoB is lower than in game when the configuration assumes a boss.
- **Mechanics PoB does not calculate:** Ambush, Darkness, Stealth, Shades, Shadowcloak, Glory and Jagged Edge shards are listed in the overview under "not in this number". Bleed uptime is in the same position. Some skills and supports only have their drawback modelled. Give such effects as a range or suggest a test in game, and never call those nodes or gems worthless.
- **Charms:** their buffs only count while active. Resistance from a charm on capped resistance is only overcap, and the character sheet does not show it.
- **Spirit:** supports on a skill that reserves Spirit raise its reservation. Check that the Spirit is there before suggesting one.
- **PoB versions:** the release and the development branch (`setup.cmd -PobDev`) can calculate very different damage for the same build. Say which one the tool uses when numbers disagree with another planner. The installed PoB updates itself (`updater.py`, version in `pob/.version`), so numbers can change after an update without any change to the build.

## Working on the code

- **Branches:** work, commit and push on `dev` (or a branch from it). Never push to `main`: every install updates itself from `main`. Changes go to `main` only through a pull request, and only after the maintainer has said yes. GitHub enforces this, and the pull request's tests (Windows and Linux) must pass. Releases are tags on `main`.

- Python 3.11+, standard library only, no new dependencies. Lua scripts in `src/poe2_assistant/lua/` run inside PoB without a window. `common.lua` holds shared code such as quests and conditions.
- Whatever can be calculated is calculated in Lua or Python. The language model only phrases the answer. New facts for the model go into the condensed tool results in `tools.py` and, if needed, a rule in `agent.py`.
- The browser UI is plain HTML, CSS and JavaScript in `src/poe2_assistant/web/` (no build step). Every visible text goes through `t()`, and its German translation goes into `i18n.js`.
- How to add a tool: [docs/adding-a-tool.md](docs/adding-a-tool.md).
- Tests: `python\python.exe -m unittest discover -s tests`. They need neither PoB nor Ollama. Check Lua changes against a real build as well. For UI checks, start a second server with `--port 8767 --no-updates` and stop it afterwards. Do not stop or restart the user's server on 8766; tell them to run `restart.cmd`.
- The running assistant updates itself from GitHub every 6 hours (`updater.py`). A clone with uncommitted changes, unpushed commits or on another branch is never updated. Start test servers with `--no-updates`, so they do not update Path of Building or the tool while you work.
- Before each commit, check that no personal data is staged: the player's name, character names, e-mail addresses, local paths and tokens.
