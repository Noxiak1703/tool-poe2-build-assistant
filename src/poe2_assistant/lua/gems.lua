-- Support gem options for one skill: what each current support is worth, which other
-- supports would add the most, and the best swap for the weakest current support.
-- Arguments: 1 = path to the build XML, 2 = skill name (optional, default: main damage skill),
--            3 = how many candidates to return
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local top = tonumber(POBTOOL_ARGS[3]) or 6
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
local function round(v) return math.floor(v * 10 + 0.5) / 10 end

-- Full recalculation (gem changes need it; the lightweight calculator keeps the old skill setup)
local function dps()
	build.mainSocketGroup = idx
	build.buildFlag = true
	runCallback("OnFrame")
	local o = build.calcsTab.mainOutput
	return o.CombinedDPS or o.TotalDPS or 0
end

local base = dps()
if base <= 0 then
	C.emit({ error = "'" .. skillName .. "' deals no damage in PoB, so supports cannot be rated by damage." })
	return
end
local activeSkill = group.displaySkillList and group.displaySkillList[1]
if not activeSkill then
	C.emit({ error = "PoB has no active skill for '" .. skillName .. "'." })
	return
end

local function pct(v) return round((v / base - 1) * 100) end

local function isSupport(gem)
	return gem.gemData and gem.gemData.grantedEffect and gem.gemData.grantedEffect.support
end

local function families(grantedEffect)
	local set = {}
	for _, f in ipairs(grantedEffect.gemFamily or {}) do set[f] = true end
	return set
end

-- Supports used in other skills (in game a support may be limited to one skill; we only report it)
local usedIn = {}
for i, g in ipairs(build.skillsTab.socketGroupList) do
	if i ~= idx and g.enabled ~= false then
		for _, gem in ipairs(g.gemList or {}) do
			if isSupport(gem) then
				local id = gem.gemData.grantedEffect.id
				usedIn[id] = usedIn[id] or {}
				table.insert(usedIn[id], (g.gemList[1] and g.gemList[1].nameSpec) or ("Group " .. i))
			end
		end
	end
end

-- 1. Value of each current support: damage lost when it is switched off
local current, inGroup = {}, {}
for _, gem in ipairs(group.gemList) do
	if isSupport(gem) and gem.enabled ~= false then
		inGroup[gem.gemData.grantedEffect.id] = true
		gem.enabled = false
		local without = dps()
		gem.enabled = true
		current[#current + 1] = { name = gem.nameSpec, gem = gem, dpsPercentIfRemoved = pct(without) }
	end
end
dps()
table.sort(current, function(a, b) return a.dpsPercentIfRemoved > b.dpsPercentIfRemoved end)  -- weakest first

-- 2. Value of each compatible support that is not in the group yet
local function newGem(gemData)
	return {
		nameSpec = gemData.name, gemId = gemData.id, skillId = gemData.grantedEffectId,
		level = gemData.naturalMaxLevel or 1, quality = 0, enabled = true,
		enableGlobal1 = true, enableGlobal2 = false, count = 1,
		statSet = { index = 1 }, statSetCalcs = { index = 1 }, corruptLevel = 0,
	}
end

local function tryWith(gemData, disable)
	local gem = newGem(gemData)
	table.insert(group.gemList, gem)
	if disable then disable.enabled = false end
	build.skillsTab:ProcessSocketGroup(group)
	local ok, v = pcall(dps)
	table.remove(group.gemList)
	if disable then disable.enabled = true end
	build.skillsTab:ProcessSocketGroup(group)
	return ok and v or nil
end

local candidates = {}
local seenName, evaluated = {}, 0
for _, gemData in pairs(data.gems) do
	local ge = gemData.grantedEffect
	if ge and ge.support and not ge.legacy and not ge.hidden and not inGroup[ge.id] and not seenName[gemData.name]
		and calcLib.canGrantedEffectSupportActiveSkill(ge, activeSkill) then
		seenName[gemData.name] = true
		evaluated = evaluated + 1
		local v = tryWith(gemData)
		if v and v > base * 1.001 then
			local sameFamily
			local fam = families(ge)
			for _, c in ipairs(current) do
				for f in pairs(families(c.gem.gemData.grantedEffect)) do
					if fam[f] then sameFamily = c.name end
				end
			end
			candidates[#candidates + 1] = {
				name = gemData.name, gemData = gemData, tier = gemData.Tier,
				usageCondition = C.hasUsageCondition(ge) and ge.description or nil,
				dpsPercentIfAdded = pct(v),
				replacesSameFamily = sameFamily,
				usedInOtherSkills = usedIn[ge.id],
			}
		end
	end
end
dps()
table.sort(candidates, function(a, b) return a.dpsPercentIfAdded > b.dpsPercentIfAdded end)

-- PoB's data still contains supports that cannot be obtained in the live game (e.g. "Bleed I-IV").
-- They have no gem tier (Tier 0), but so do lineage supports, which drop as items. Tier-0 gems are
-- therefore kept apart, so they are never recommended without checking the game first.
local verified, unverified = {}, {}
for _, c in ipairs(candidates) do
	table.insert((c.tier and c.tier > 0) and verified or unverified, c)
end

-- 3. Best swaps: replace the weakest current support with one of the best verified candidates
local swaps = {}
local weakest = current[1]
if weakest then
	for i = 1, math.min(top, #verified) do
		local c = verified[i]
		local v = tryWith(c.gemData, weakest.gem)
		if v then
			swaps[#swaps + 1] = { remove = weakest.name, add = c.name, dpsPercent = pct(v), tier = c.tier,
				usageCondition = c.usageCondition }
		end
	end
	dps()
	table.sort(swaps, function(a, b) return a.dpsPercent > b.dpsPercent end)
end

local function strip(list, n)
	local res = {}
	for i = 1, math.min(n, #list) do
		local e = {}
		for k, v in pairs(list[i]) do
			if k ~= "gem" and k ~= "gemData" then e[k] = v end
		end
		res[#res + 1] = e
	end
	return res
end

-- All trial changes must be undone; otherwise the numbers above are not trustworthy
local final = dps()
if math.abs(final - base) > 0.5 then
	C.emit({ error = string.format("Internal check failed: DPS after the trial swaps is %.1f instead of %.1f.", final, base) })
	return
end

C.emit({
	skill = skillName,
	dps = round(base),
	currentSupports = strip(current, #current),
	bestToAdd = strip(verified, top),
	bestSwaps = strip(swaps, top),
	unverifiedAvailability = strip(unverified, math.min(top, 4)),
	evaluatedCandidates = evaluated,
	config = C.configSettings(),
})
