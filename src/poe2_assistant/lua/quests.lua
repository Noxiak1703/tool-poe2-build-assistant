-- Quest progress as PoB models it: the resistance penalty of the current act and the quest rewards
-- from PoB's Configuration tab (fixed rewards as checkboxes, rewards with a choice as lists).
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
for _, q in ipairs(data.questRewards) do
	if q.useConfig ~= false then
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

C.emit({ penalty = penalty, quests = quests })
