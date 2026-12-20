-- Build overview: class, level, stats, damage per skill, equipment, skills.
-- Arguments: 1 = path to the build XML
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local calc = build.calcsTab:GetMiscCalculator()
-- Stats with the main damage skill, so skill-dependent values such as leech are filled in
local mainIdx = C.mainDamageGroup(calc)
local base = calc({ mainSocketGroup = mainIdx })

local equipment = {}
for _, slot in ipairs(build.itemsTab.orderedSlots) do
	local item = C.equipped(slot.slotName)
	if item and not slot.nodeId then  -- skip jewels socketed in the passive tree
		equipment[#equipment + 1] = { slot = slot.slotName, item = C.itemSummary(item) }
	end
end

-- Main equipment slots without an item (Weapon 2 is left out: it is empty with a two-handed weapon)
local emptySlots = {}
for _, slotName in ipairs({ "Weapon 1", "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt" }) do
	if not C.equipped(slotName) then emptySlots[#emptySlots + 1] = slotName end
end

C.emit({
	class = build.spec.curClassName,
	ascendancy = build.spec.curAscendClassName,
	level = build.characterLevel,
	mainSkill = C.mainSkillName(),
	stats = C.stats(base),
	dps = C.dpsBySkill(calc),
	equipment = equipment,
	emptySlots = emptySlots,
	skills = C.skillGroups(),
	config = C.configSettings(),
	mechanicsNotCalculated = C.uncalculatedMechanics(mainIdx, base.CombinedDPS or base.TotalDPS),
	points = (build.spec:CountAllocNodes()),  -- passive points as PoB counts them
})
