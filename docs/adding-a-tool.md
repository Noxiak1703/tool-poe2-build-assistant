# Adding a tool

A tool has three parts: a Lua script that calculates inside PoB, a Python function that calls it,
and a description for the language model.

## 1. Lua script in `src/poe2_assistant/lua/`

The script runs with working directory `<PoB>/src`. Arguments are in `POBTOOL_ARGS`, shared helpers in `common.lua`:

```lua
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])            -- load the build XML, suppress PoB's messages

local calc = build.calcsTab:GetMiscCalculator()
local base = calc({})                   -- output for the current state
local node = build.spec.nodes[nodeId]   -- keys are node objects, not IDs
local with = calc({ addNodes = { [node] = true } })   -- e.g. allocate a passive as a trial

C.emit({ before = C.stats(base), after = C.stats(with) })   -- print exactly one JSON line
```

Useful options for `calc(...)`: `mainSocketGroup` (pick a skill), `repSlotName` + `repItem` (swap an item),
`addNodes` / `removeNodes` (passive points). `C.dpsBySkill(calc, extra)` calculates the damage of all skills with the same options.

Report errors the user can fix as `C.emit({ error = "..." })` instead of aborting.

## 2. Python call in `pob.py`

```python
def passive_test(pob_path, build_xml, node_id):
    return run(pob_path, "passive_test.lua", os.path.abspath(build_xml), str(node_id))
```

Always pass absolute paths, because the Lua script runs in a different folder.

## 3. Tool in `tools.py`

- An entry in `TOOLS` with name, description and parameters. The description decides when the model picks the tool:
  say briefly what it returns and when to use it.
- A branch in `Toolbox.run`.
- **Condense the result** before it goes to the model: changes only, best option first, yes/no questions
  (is something sufficient, does something get worse) already calculated. Smaller models read raw lists of numbers
  unreliably and otherwise make up values.

## 4. Testing

- Test the condensing step in `tests/` with made-up numbers (no PoB needed).
- Then run it once for real against a build: `poe2-assistant --ask "..."` and compare the answer with the numbers in PoB.
