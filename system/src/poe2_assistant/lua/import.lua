-- Imports character data (JSON from the PoE API) into a build with PoB's own import, without a window.
-- Same choices as PoB's import tab: jewels, skills and items are cleared first, the weapon swap is imported.
-- Arguments: 1 = path to the build XML (a new build if the file does not exist yet), 2 = file with the
--            character JSON, 3 = output file
-- (run without the quest overlay, so the build's own Configuration is saved unchanged)
local C = dofile(POBTOOL_DIR .. "/common.lua")
local existing = io.open(POBTOOL_ARGS[1], "rb")
if existing then
	existing:close()
	C.loadBuild(POBTOOL_ARGS[1])
else
	C.newBuild()
end
local dkjson = require("dkjson")

local data, _, err = dkjson.decode(C.readFile(POBTOOL_ARGS[2]))
if not (data and data.character) then
	C.emit({ error = "The character data could not be read: " .. tostring(err) })
	return
end
local char = data.character

local it = build.importTab
it.controls.charImportTreeClearJewels.state = true
it.controls.charImportItemsClearSkills.state = true
it.controls.charImportItemsClearItems.state = true
it.controls.charImportItemsIgnoreWeaponSwap.state = false
it:ImportPassiveTreeAndJewels(char)
it:ImportItemsAndSkills(char)
build.buildFlag = true
runCallback("OnFrame")

local out = io.open(POBTOOL_ARGS[3], "wb")
out:write(build:SaveDB("import"))
out:close()
C.emit({ ok = true, name = char.name, level = char.level, class = char.class })
