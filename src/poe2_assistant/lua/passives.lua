-- Passive points: what would allocating (or removing) passives change?
-- Arguments:
--   1 = path to the build XML
--   2 = mode: "suggest" (best reachable nodes) or "node" (one node by name)
--   3 = for "suggest": maximum number of points per path; for "node": the node's name
--   4 = for "suggest": how many nodes to return per ranking
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local mode = POBTOOL_ARGS[2] or "suggest"
local calc = build.calcsTab:GetMiscCalculator()
local mainIdx, mainName = C.mainDamageGroup(calc)
local granted = build.calcsTab.mainEnv and build.calcsTab.mainEnv.grantedPassives or {}

local function round(v)
	if type(v) ~= "number" then return v end
	return math.floor(v * 10 + 0.5) / 10
end

local KEYS = { "Life", "EnergyShield", "Mana", "TotalEHP", "Armour", "Evasion",
	"FireResist", "ColdResist", "LightningResist", "ChaosResist", "Str", "Dex", "Int",
	"ManaPerSecondCost", "ManaRegenRecovery" }

local function measure(override)
	local opts = { mainSocketGroup = mainIdx }
	for k, v in pairs(override or {}) do opts[k] = v end
	local o = calc(opts)
	local m = { dps = o.CombinedDPS or o.TotalDPS or 0 }
	for _, k in ipairs(KEYS) do m[k] = o[k] or 0 end
	return m
end

local base = measure()

local function changes(m)
	local res = {}
	for k, v in pairs(m) do
		local d = v - (base[k] or 0)
		if math.abs(d) >= 0.05 then res[k] = round(d) end
	end
	return res
end

local function pct(after, before)
	if not before or before == 0 then return 0 end
	return (after / before - 1) * 100
end

local function describe(node)
	return { name = node.dn, type = node.type, stats = node.sd }
end

-- Nodes along a path, without the target node itself
local function pathInfo(node)
	local attributes, named = 0, {}
	for _, p in ipairs(node.path or {}) do
		if p ~= node then
			if p.isAttribute then
				attributes = attributes + 1
			else
				named[#named + 1] = p.dn
			end
		end
	end
	return attributes, named
end

local function evaluate(node, override, points)
	local m = measure(override)
	local attributes, via = pathInfo(node)
	local r = describe(node)
	r.id = node.id
	r.ids = {}  -- the whole path including the node, for highlighting in the tree
	for _, p in ipairs(node.path or {}) do r.ids[#r.ids + 1] = p.id end
	r.points = points
	r.via = via
	r.attributeNodesOnPath = attributes
	r.change = changes(m)
	r.dpsPercent = round(pct(m.dps, base.dps))
	r.ehpPercent = round(pct(m.TotalEHP, base.TotalEHP))
	r.dpsPercentPerPoint = round(r.dpsPercent / points)
	r.ehpPercentPerPoint = round(r.ehpPercent / points)
	return r
end

local function isCandidate(node)
	return not node.alloc and node.modKey ~= "" and not granted[node.id] and not node.ascendancyName
		and not node.isAttribute and node.path and node.pathDist and node.pathDist < 1000
		and (node.type == "Normal" or node.type == "Notable" or node.type == "Keystone")
end

local function pathOverride(node)
	local set = {}
	for _, p in ipairs(node.path) do set[p] = true end
	return { addNodes = set }
end

local result = {
	mainSkill = mainName,
	base = { dps = round(base.dps), Life = base.Life, TotalEHP = round(base.TotalEHP) },
	note = "Attribute nodes on a path are counted without a stat; in game you choose +5 Str, Dex or Int for each.",
}

if mode == "suggest" then
	local maxPoints = tonumber(POBTOOL_ARGS[3]) or 4
	local top = tonumber(POBTOOL_ARGS[4]) or 6
	local seen, all = {}, {}
	for _, node in pairs(build.spec.nodes) do
		-- Small nodes with the same name and stats are interchangeable: evaluate each kind once per distance
		local key = node.modKey .. "|" .. tostring(node.pathDist)
		if isCandidate(node) and node.pathDist <= maxPoints and not seen[key] then
			seen[key] = true
			all[#all + 1] = evaluate(node, pathOverride(node), node.pathDist)
		end
	end
	local function best(field)
		-- Deterministic order: per point, then larger total gain, then fewer points, then name
		local total = field == "dpsPercentPerPoint" and "dpsPercent" or "ehpPercent"
		table.sort(all, function(a, b)
			if a[field] ~= b[field] then return a[field] > b[field] end
			if a[total] ~= b[total] then return a[total] > b[total] end
			if a.points ~= b.points then return a.points < b.points end
			return a.name < b.name
		end)
		-- Only the best entry per name (the same small node often appears at several distances)
		local res, names = {}, {}
		for _, r in ipairs(all) do
			if #res >= top or r[field] <= 0 then break end
			if not names[r.name] then
				names[r.name] = true
				res[#res + 1] = r
			end
		end
		return res
	end
	result.maxPoints = maxPoints
	result.evaluated = #all
	result.bestForDamage = best("dpsPercentPerPoint")
	result.bestForDefence = best("ehpPercentPerPoint")
elseif mode == "power" then
	-- Heat map: gain per point of every reachable node (path included), compact for the tree view
	local maxPoints = tonumber(POBTOOL_ARGS[3]) or 4
	local power = {}
	for _, node in pairs(build.spec.nodes) do
		if isCandidate(node) and node.pathDist <= maxPoints then
			local m = measure(pathOverride(node))
			power[#power + 1] = { id = node.id, p = node.pathDist,
				d = round(pct(m.dps, base.dps) / node.pathDist), e = round(pct(m.TotalEHP, base.TotalEHP) / node.pathDist) }
		end
	end
	result.maxPoints = maxPoints
	result.power = power
elseif mode == "node" then
	-- A node is given by name, or by id as "#1234" (from the tree view)
	local name = (POBTOOL_ARGS[3] or ""):lower()
	local byId = tonumber(name:match("^#(%d+)$"))
	local closest, allocated
	for id, node in pairs(build.spec.nodes) do
		if (byId and id == byId) or (not byId and node.dn and node.dn:lower() == name) then
			if node.alloc and not granted[node.id] then
				allocated = allocated or node
			elseif isCandidate(node) and (not closest or node.pathDist < closest.pathDist) then
				closest = node
			end
		end
	end
	if allocated then
		-- Removing a node also removes everything that is only connected through it
		local set, count = {}, 0
		for _, d in ipairs(allocated.depends or { allocated }) do
			set[d] = true
			count = count + 1
		end
		local m = measure({ removeNodes = set })
		local r = describe(allocated)
		r.id = allocated.id
		r.ids = {}
		for _, d in ipairs(allocated.depends or { allocated }) do r.ids[#r.ids + 1] = d.id end
		r.allocated = true
		r.pointsFreedIfRemoved = count
		r.changeIfRemoved = changes(m)
		r.dpsPercentIfRemoved = round(pct(m.dps, base.dps))
		r.ehpPercentIfRemoved = round(pct(m.TotalEHP, base.TotalEHP))
		result.node = r
	elseif closest then
		result.node = evaluate(closest, pathOverride(closest), closest.pathDist)
		result.node.allocated = false
	else
		C.emit({ error = "No passive node named '" .. (POBTOOL_ARGS[3] or "") .. "' that can be allocated or is allocated. Use the exact name as shown in the passive tree." })
		return
	end
elseif mode == "respec" then
	-- What every allocated passive is worth, the best targets per point, and a respec that keeps the tree
	-- connected. Quest reward nodes (free) and ascendancy nodes are left out. Nodes whose effect PoB does not
	-- calculate (Ambush, Darkness, Stealth ...) are marked and never suggested for removal.
	local maxPoints = tonumber(POBTOOL_ARGS[3]) or 7
	local UNMODELED = { "ambush", "darkness", "high alert", "stealth", "shade", "impale" }
	-- Words of the node's modifier lines (not its name) that point to a mechanic PoB does not model;
	-- "unparsed" if PoB could not turn such a line into a modifier at all
	local function unmodeledWords(node)
		local hit, seen, unparsed = {}, {}, false
		for i, line in ipairs(node.sd or {}) do
			local l = line:lower()
			for _, w in ipairs(UNMODELED) do
				if l:find(w, 1, true) then
					if not seen[w] then seen[w] = true; hit[#hit + 1] = w end
					local mod = node.mods and node.mods[i]
					if not mod or not mod.list or mod.extra or #mod.list == 0 then unparsed = true end
				end
			end
		end
		return hit, unparsed
	end
	-- Mana per second that is missing (cost minus regeneration); positive = the skill runs out of mana
	local function gap(m) return (m.ManaPerSecondCost or 0) - (m.ManaRegenRecovery or 0) end
	local baseGap = gap(base)
	local function removable(node)
		return node.alloc and not granted[node.id] and not node.ascendancyName and not node.isFreeAllocate
			and node.type ~= "ClassStart" and node.type ~= "AscendClassStart" and not C.isQuestNode(node)
	end

	-- 1. Value of each allocated node: loss when it (and what only hangs on it) is removed
	local values, byId = {}, {}
	for _, node in pairs(build.spec.nodes) do
		if removable(node) then
			local set, count = {}, 0
			for _, d in ipairs(node.depends or { node }) do
				if removable(d) then set[d] = true; count = count + 1 end
			end
			local m = measure({ removeNodes = set })
			local words, unparsed = unmodeledWords(node)
			local ids = {}
			for d in pairs(set) do ids[#ids + 1] = d.id end
			local v = { id = node.id, name = node.dn, type = node.type, stats = node.sd, points = count, removes = ids,
				leaf = count == 1, dpsPercentIfRemoved = round(pct(m.dps, base.dps)),
				ehpPercentIfRemoved = round(pct(m.TotalEHP, base.TotalEHP)),
				manaGapChangeIfRemoved = round(gap(m) - baseGap) }
			if #words > 0 and (unparsed or (math.abs(v.dpsPercentIfRemoved) < 0.05 and math.abs(v.ehpPercentIfRemoved) < 0.05
				and math.abs(v.manaGapChangeIfRemoved) < 0.05)) then
				v.notCalculatedByPoB = words
			end
			values[#values + 1] = v
			byId[node.id] = v
		end
	end
	local function loss(v) return -(v.dpsPercentIfRemoved + v.ehpPercentIfRemoved) end
	table.sort(values, function(a, b)
		if loss(a) ~= loss(b) then return loss(a) < loss(b) end
		return (a.name or "") < (b.name or "")
	end)

	-- 2. Best targets per point (notables and keystones up to maxPoints away, small nodes up to 2)
	local targets, seenT = {}, {}
	for _, node in pairs(build.spec.nodes) do
		if isCandidate(node) and node.pathDist <= maxPoints and not seenT[node.modKey .. "|" .. node.pathDist]
			and (node.type ~= "Normal" or node.pathDist <= 2) then
			seenT[node.modKey .. "|" .. node.pathDist] = true
			local r = evaluate(node, pathOverride(node), node.pathDist)
			r.score = r.dpsPercentPerPoint + r.ehpPercentPerPoint
			if r.score > 0 then targets[#targets + 1] = r end
		end
	end
	table.sort(targets, function(a, b) return a.score > b.score end)

	-- Connected? Every allocated tree node must reach the class start through allocated nodes
	local function connected(removed, added)
		local start
		for _, n in pairs(build.spec.nodes) do
			if n.type == "ClassStart" and n.alloc then start = n end
		end
		if not start then return true end
		local function on(n)
			if removed[n] then return false end
			return (n.alloc or added[n]) and not n.ascendancyName and not n.isFreeAllocate and not C.isQuestNode(n)
		end
		local seen, queue = { [start] = true }, { start }
		while #queue > 0 do
			local n = table.remove(queue)
			for _, o in ipairs(n.linked or {}) do
				if not seen[o] and on(o) then seen[o] = true; queue[#queue + 1] = o end
			end
		end
		for _, n in pairs(build.spec.nodes) do
			if on(n) and n.type ~= "ClassStart" and not seen[n] then return false end
		end
		return true
	end

	-- 3. Respec: take the best targets and pay for each with the cheapest parts of the tree that PoB
	-- calculates: single nodes or whole branches (a node with everything that only hangs on it), cheapest
	-- per point first. Points left over from a branch pay for the next target.
	local removed, added, plan = {}, {}, { remove = {}, add = {} }
	local units = {}
	-- With a negative mana balance, nodes that keep the skill running (regeneration, cost efficiency) only go
	-- if the balance does not get worse by more than 1 mana per second
	local manaShort = baseGap > 0
	for _, v in ipairs(values) do
		if not v.notCalculatedByPoB and loss(v) / v.points < 0.6 and not (manaShort and v.manaGapChangeIfRemoved > 1) then
			local ok = true
			for _, id in ipairs(v.removes) do
				local n = build.spec.nodes[id]
				local w = byId[id]
				if w and w.notCalculatedByPoB then ok = false end  -- never cut off nodes PoB does not calculate
				if n and n.type == "Keystone" then ok = false end
			end
			if ok then units[#units + 1] = v end
		end
	end
	table.sort(units, function(a, b) return loss(a) / a.points < loss(b) / b.points end)
	local unitNames = {}
	for _, v in ipairs(units) do unitNames[v.name or ""] = true end
	local free, ui = 0, 1
	for _, t in ipairs(targets) do
		if #plan.add >= 8 then break end
		if unitNames[t.name or ""] then goto continue end  -- swapping a node for one of the same kind gains nothing
		do
			local node = build.spec.nodes[t.id]
			local newOnPath = {}
			for _, p in ipairs(node.path or {}) do if not added[p] then newOnPath[#newOnPath + 1] = p end end
			local need = #newOnPath
			local tryRemoved, tryFree, tryUi, pay = {}, free, ui, {}
			for k in pairs(removed) do tryRemoved[k] = true end
			while tryFree < need and tryUi <= #units do
				local u = units[tryUi]
				tryUi = tryUi + 1
				local fresh = 0
				for _, id in ipairs(u.removes) do
					local n = build.spec.nodes[id]
					if not tryRemoved[n] then tryRemoved[n] = true; fresh = fresh + 1 end
				end
				if fresh > 0 then tryFree = tryFree + fresh; pay[#pay + 1] = u.name .. (fresh > 1 and (" (" .. fresh .. " points)") or "") end
			end
			if need > 0 and tryFree >= need then
				local tryAdded = {}
				for k in pairs(added) do tryAdded[k] = true end
				for _, p in ipairs(newOnPath) do tryAdded[p] = true end
				local clash = false
				for _, p in ipairs(newOnPath) do if tryRemoved[p] then clash = true end end
				local manaOk = true
				if manaShort and not clash then
					local o = calc({ mainSocketGroup = mainIdx, removeNodes = tryRemoved, addNodes = tryAdded })
					manaOk = gap(o) <= baseGap + 1
				end
				if not clash and manaOk and connected(tryRemoved, tryAdded) then
					removed, added, free, ui = tryRemoved, tryAdded, tryFree - need, tryUi
					plan.add[#plan.add + 1] = { name = t.name, points = need }
					for _, n in ipairs(pay) do plan.remove[#plan.remove + 1] = n end
				end
			end
		end
		::continue::
	end
	plan.pointsLeftOver = free
	if #plan.add > 0 then
		local o = calc({ mainSocketGroup = mainIdx, removeNodes = removed, addNodes = added })
		plan.dpsPercent = round(pct(o.CombinedDPS or o.TotalDPS or 0, base.dps))
		plan.ehpPercent = round(pct(o.TotalEHP or 0, base.TotalEHP))
		plan.resistances = { o.FireResist, o.ColdResist, o.LightningResist, o.ChaosResist }
		plan.manaBalanceChange = round(baseGap - gap(o))
	end

	local unmodeled = {}
	for _, v in ipairs(values) do if v.notCalculatedByPoB then unmodeled[#unmodeled + 1] = v end end
	local least = {}
	for _, v in ipairs(values) do
		if not v.notCalculatedByPoB and #least < 10 then least[#least + 1] = v end
	end
	result.allocatedEvaluated = #values
	result.leastValuable = least
	result.notCalculatedByPoB = unmodeled
	result.bestTargets = {}
	for i = 1, math.min(10, #targets) do result.bestTargets[i] = targets[i] end
	result.respec = plan
	result.manaBalance = round(-baseGap)
	result.maxPoints = maxPoints
else
	C.emit({ error = "Unknown mode: " .. tostring(mode) })
	return
end

C.emit(result)
