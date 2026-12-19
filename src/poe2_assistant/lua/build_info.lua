-- Build overview: class, level, stats, damage per skill, equipment, skills.
-- Arguments: 1 = path to the build XML
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local calc = build.calcsTab:GetMiscCalculator()
local base = calc({})

local equipment = {}
for _, slot in ipairs(build.itemsTab.orderedSlots) do
	local item = C.equipped(slot.slotName)
	if item and not slot.nodeId then  -- skip jewels socketed in the passive tree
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
