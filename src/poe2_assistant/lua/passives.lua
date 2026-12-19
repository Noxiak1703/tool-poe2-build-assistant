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
	"FireResist", "ColdResist", "LightningResist", "ChaosResist", "Str", "Dex", "Int" }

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
else
	C.emit({ error = "Unknown mode: " .. tostring(mode) })
	return
end

C.emit(result)
