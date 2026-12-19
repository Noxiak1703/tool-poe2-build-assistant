-- Quest progress: the resistance penalty of the current act, PoB's quest rewards up to Act 4
-- (fixed rewards as checkboxes, rewards with a choice as lists) and the PoE2 1.0 rewards after
-- Act 4 from quests_1_0.lua, which replace PoB's outdated entries there.
-- Values are the build's own settings with the character's overlay (quests.json) applied.
-- Arguments: 1 = path to the build XML
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local input = build.configTab.input
local varList = require("Modules.ConfigOptions")
local byVar = {}
for _, v in ipairs(varList) do
	if v.var then byVar[v.var] = v end
end
local function plain(s) return (tostring(s or ""):gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", "")) end

local pen = byVar.resistancePenalty
local penalty = { var = "resistancePenalty", value = input.resistancePenalty, options = {} }
for i, o in ipairs(pen and pen.list or {}) do
	penalty.options[#penalty.options + 1] = { value = o.val, label = plain(o.label) }
	if penalty.value == nil and pen.defaultIndex == i then penalty.value = o.val end
end

local quests = {}
for _, q in ipairs(data.questRewards or {}) do  -- newer PoB versions have no quest data
	if q.useConfig ~= false and q.Act <= 4 then
		local key = "quest" .. q.Description .. q.Area .. q.Info
		local v = byVar[key]
		if v then
			local e = { var = key, act = q.Act, description = q.Description, area = q.Area, info = q.Info }
			if v.type == "check" then
				e.type = "check"
				e.stat = q.Stat
				e.value = input[key]
				if e.value == nil then e.value = v.defaultState and true or false end
			else
				e.type = "list"
				e.options = { "None" }
				for _, o in ipairs(q.Options or {}) do e.options[#e.options + 1] = o end
				e.value = input[key] or "None"
			end
			quests[#quests + 1] = e
		end
	end
end

-- PoE2 1.0 rewards after Act 4 (the overlay holds them as "q10:<id>")
local overlay = {}
local p = os.getenv("POBTOOL_CONFIG")
local f = p and io.open(p, "rb")
if f then
	overlay = require("dkjson").decode(f:read("*a")) or {}
	f:close()
end
-- PoB versions without quest data: acts 1 to 4 from the tool's own list
if not data.questRewards then
	for _, q in ipairs(C.QUESTS_ACT1_4) do
		local e = { var = q.pobKey, act = q.act, description = "Act " .. q.act, area = q.area, info = q.info,
			value = C.fallbackQuestValue(overlay, input, q), source = "tool" }
		if q.options then
			e.type = "list"
			e.options = { "None" }
			for _, o in ipairs(q.options) do e.options[#e.options + 1] = o end
		else
			e.type = "check"
			e.stat = q.stat
		end
		quests[#quests + 1] = e
	end
end
for _, q in ipairs(C.QUESTS_1_0) do
	quests[#quests + 1] = { var = C.QUEST_PREFIX .. q.id, act = q.act, area = q.area, info = "", type = "check",
		stat = q.stat, value = C.questDone(overlay, q), source = "1.0" }
end

C.emit({ penalty = penalty, quests = quests, pobQuests = data.questRewards ~= nil })
