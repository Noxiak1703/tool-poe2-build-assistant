-- Probeweiser Item-Tausch: Wie ändern sich Werte und Schaden, wenn ein Item ausgerüstet wird?
-- Argumente: 1 = Pfad zur Build-XML, 2 = Datei mit dem Item-Text, 3 = Slot oder "auto"
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local raw = C.readFile(POBTOOL_ARGS[2]):gsub("\r", ""):gsub("^%s+", ""):gsub("%s+$", "")
local wanted = POBTOOL_ARGS[3] or "auto"

local item = new("Item"):Item(raw)
if not item.base then
	C.emit({ error = "PoB konnte das Item nicht lesen (Basistyp unbekannt). Bitte den vollständigen Item-Text aus dem Spiel kopieren (Strg+C über dem Item)." })
	return
end
item:NormaliseQuality()
item:BuildModList()

-- Zeilen, die PoB nicht versteht, fließen nicht in die Rechnung ein
local unsupported = {}
for _, listName in ipairs({ "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines" }) do
	for _, ml in ipairs(item[listName] or {}) do
		if ml.extra then unsupported[#unsupported + 1] = ml.line end
	end
end

local function candidateSlots()
	if wanted ~= "auto" then
		if not build.itemsTab.slots[wanted] then return nil end
		return { wanted }
	end
	if item.type == "Ring" then return { "Ring 1", "Ring 2" } end
	if item.base.weapon and not item.base.tags.twohand then return { "Weapon 1", "Weapon 2" } end
	if item.type == "Shield" or item.type == "Quiver" or item.type == "Focus" then return { "Weapon 2" } end
	return { item:GetPrimarySlot() }
end

local slots = candidateSlots()
if not slots then
	C.emit({ error = "Unbekannter Slot: " .. tostring(wanted) })
	return
end

local calc = build.calcsTab:GetMiscCalculator()
local base = calc({})
local result = {
	item = C.itemSummary(item),
	mainSkill = C.mainSkillName(),
	requirements = item.requirements and {
		level = item.requirements.level, str = item.requirements.str,
		dex = item.requirements.dex, int = item.requirements.int,
	} or nil,
	unsupportedLines = unsupported,
	before = { stats = C.stats(base), dps = C.dpsBySkill(calc) },
	options = {},
}
for _, slotName in ipairs(slots) do
	local extra = { repSlotName = slotName, repItem = item }
	local ok, o = pcall(calc, extra)
	if ok then
		result.options[#result.options + 1] = {
			slot = slotName,
			replaces = C.itemSummary(C.equipped(slotName)) or "(leer)",
			stats = C.stats(o),
			dps = C.dpsBySkill(calc, extra),
		}
	else
		result.options[#result.options + 1] = { slot = slotName, error = tostring(o) }
	end
end
C.emit(result)
