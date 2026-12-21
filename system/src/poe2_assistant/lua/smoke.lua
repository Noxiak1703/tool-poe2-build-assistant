-- Probe for a Path of Building folder (used before an update is swapped in): can the tool load and calculate
-- with it? Arguments: 1 = optional path to a build XML (a character of this install); without it a new build.
local C = dofile(POBTOOL_DIR .. "/common.lua")
local path = POBTOOL_ARGS[1]
if path and path ~= "" then
	C.loadBuild(path)
else
	print = function() end
	ConPrintf = function() end
	dofile("HeadlessWrapper.lua")
	newBuild()
	print = C.realPrint
end
local calc = build.calcsTab:GetMiscCalculator()
local mainIdx = C.mainDamageGroup(calc)
local o = calc({ mainSocketGroup = mainIdx })
local bases = 0
for _ in pairs(data.itemBases or {}) do bases = bases + 1 end
C.emit({ life = o.Life, ehp = o.TotalEHP, dps = C.dps(o), itemBases = bases, skills = #C.skillGroups(),
	ok = (o.Life or 0) > 0 and bases > 0 })
