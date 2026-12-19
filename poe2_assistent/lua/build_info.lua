-- Übersicht über einen Build: Klasse, Level, Werte, Schaden je Skill, Ausrüstung, Skills.
-- Argumente: 1 = Pfad zur Build-XML
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local calc = build.calcsTab:GetMiscCalculator()
local base = calc({})

local equipment = {}
for _, slot in ipairs(build.itemsTab.orderedSlots) do
	local item = C.equipped(slot.slotName)
	if item and not slot.nodeId then  -- Juwelen im Passivbaum lassen wir weg
		equipment[#equipment + 1] = { slot = slot.slotName, item = C.itemSummary(item) }
	end
end

C.emit({
	class = build.spec.curClassName,
	ascendancy = build.spec.curAscendClassName,
	level = build.characterLevel,
	mainSkill = C.mainSkillName(),
	stats = C.stats(base),
	dps = C.dpsBySkill(calc),
	equipment = equipment,
	skills = C.skillGroups(),
})
