-- Gem levels: damage of a skill at other levels of its skill gem, with the character level each needs.
-- Arguments: 1 = path to the build XML, 2 = skill name (optional, default: main damage skill),
--            3 = highest level to try (optional, default: current level + 5, at most 20)
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local calc = build.calcsTab:GetMiscCalculator()
local idx, skillName = C.mainDamageGroup(calc)
local wanted = POBTOOL_ARGS[2]
if wanted and wanted ~= "" then
	idx = nil
	for _, g in ipairs(C.skillGroups()) do
		if g.name:lower() == wanted:lower() then idx, skillName = g.index, g.name end
	end
	if not idx then
		C.emit({ error = "No enabled skill named '" .. wanted .. "' in this build." })
		return
	end
end

local group = build.skillsTab.socketGroupList[idx]
local gem
for _, g in ipairs(group.gemList or {}) do
	local ge = g.gemData and g.gemData.grantedEffect
	if ge and not ge.support then gem = g break end
end
if not gem then
	C.emit({ error = "No skill gem found in '" .. skillName .. "'." })
	return
end
local levels = gem.gemData.grantedEffect.levels or {}
local current = gem.level or 1
local upTo = math.min(tonumber(POBTOOL_ARGS[3]) or (current + 5), 20, #levels)

-- Full recalculation, as for support gems (the lightweight calculator keeps the old skill setup)
local function dps()
	build.mainSocketGroup = idx
	build.skillsTab:ProcessSocketGroup(group)
	build.buildFlag = true
	runCallback("OnFrame")
	local o = build.calcsTab.mainOutput
	return o.CombinedDPS or o.TotalDPS or 0
end
local function round(v) return math.floor(v * 10 + 0.5) / 10 end

local base = dps()
local rows = {}
for lvl = math.max(1, current), math.max(current, upTo) do
	gem.level = lvl
	local d = lvl == current and base or dps()
	rows[#rows + 1] = { level = lvl, dps = round(d), percent = base > 0 and round((d / base - 1) * 100) or 0,
		characterLevel = levels[lvl] and levels[lvl].levelRequirement or nil }
end
gem.level = current
C.emit({ skill = skillName, gem = gem.nameSpec, currentLevel = current, characterLevel = build.characterLevel, levels = rows })
