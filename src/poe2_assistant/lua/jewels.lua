-- Trial jewel: what would a jewel give in each jewel socket of the passive tree?
-- Sockets that are allocated (empty or with a jewel) and unallocated sockets within reach are tried;
-- for an unallocated socket the path to it is allocated as well.
-- Arguments: 1 = path to the build XML, 2 = file with the jewel text,
--            3 = socket node id or "auto", 4 = maximum points for the path to an unallocated socket
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local raw = C.readFile(POBTOOL_ARGS[2]):gsub("\r", ""):gsub("^%s+", ""):gsub("%s+$", "")
local wanted = tonumber((POBTOOL_ARGS[3] or ""):match("(%d+)"))
local maxPoints = tonumber(POBTOOL_ARGS[4]) or 4

local item = new("Item"):Item(raw)
if not item.base then
	C.emit({ error = "PoB could not read the jewel (unknown base type). Copy the full item text from the game (Ctrl+C while hovering the jewel)." })
	return
end
if item.type ~= "Jewel" then
	C.emit({ error = "This is not a jewel but a " .. tostring(item.type) .. ". Use the item comparison for other items." })
	return
end
item:BuildModList()

local unsupported = {}
for _, listName in ipairs({ "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines" }) do
	for _, ml in ipairs(item[listName] or {}) do
		if ml.extra then unsupported[#unsupported + 1] = ml.line end
	end
end

local calc = build.calcsTab:GetMiscCalculator()
local mainIdx, mainName = C.mainDamageGroup(calc)
local function run(over)
	local opts = { mainSocketGroup = mainIdx }
	for k, v in pairs(over or {}) do opts[k] = v end
	return calc(opts)
end
local base = run()
local function round(v) return math.floor(v * 10 + 0.5) / 10 end
local function pct(a, b) return (b and b ~= 0) and round((a / b - 1) * 100) or 0 end
local function dps(o) return o.CombinedDPS or o.TotalDPS or 0 end

-- Sockets have no name: describe them by the nearest notable or keystone
local notables = {}
for _, n in pairs(build.spec.nodes) do
	if (n.type == "Notable" or n.type == "Keystone") and not n.ascendancyName and n.x then notables[#notables + 1] = n end
end
local function near(node)
	local best, bd
	for _, n in ipairs(notables) do
		local d = (n.x - node.x) ^ 2 + (n.y - node.y) ^ 2
		if not bd or d < bd then best, bd = n, d end
	end
	return best and best.dn or nil
end

local options = {}
for id, node in pairs(build.spec.nodes) do
	local slotName = "Jewel " .. id
	local slot = build.itemsTab.slots[slotName]
	if node.type == "Socket" and slot and not node.ascendancyName and (not wanted or wanted == id) then
		local points, add = 0, nil
		if not node.alloc then
			if node.path and node.pathDist and node.pathDist <= (wanted and 99 or maxPoints) then
				points, add = node.pathDist, {}
				for _, p in ipairs(node.path) do add[p] = true end
			else
				points = nil  -- out of reach
			end
		end
		if points then
			if not build.itemsTab:IsItemValidForSlot(item, slotName) then
				options[#options + 1] = { nodeId = id, near = near(node), error = "PoB does not allow this jewel in this socket." }
			else
				local current = C.equipped(slotName)
				local pathOnly = add and run({ addNodes = add }) or base
				local with = run({ addNodes = add, repSlotName = slotName, repItem = item })
				local before, after = C.stats(base), C.stats(with)
				local changes = {}
				for k, v in pairs(after) do
					local d = v - (before[k] or 0)
					if type(v) == "number" and math.abs(d) >= 0.05 then changes[k] = { before = before[k], after = v, diff = round(d) } end
				end
				options[#options + 1] = {
					nodeId = id, near = near(node), allocated = node.alloc and true or false, points = points,
					replaces = current and C.itemSummary(current) or nil,
					dpsPercent = pct(dps(with), dps(base)), ehpPercent = pct(with.TotalEHP, base.TotalEHP),
					-- jewel alone (without the passives on the path)
					jewelDpsPercent = pct(dps(with), dps(pathOnly)), jewelEhpPercent = pct(with.TotalEHP, pathOnly.TotalEHP),
					changes = changes,
				}
			end
		end
	end
end

if wanted and #options == 0 then
	C.emit({ error = "Node " .. wanted .. " is not a jewel socket of this tree." })
	return
end
table.sort(options, function(a, b)
	if (a.error ~= nil) ~= (b.error ~= nil) then return b.error ~= nil end
	if (a.dpsPercent or 0) ~= (b.dpsPercent or 0) then return (a.dpsPercent or 0) > (b.dpsPercent or 0) end
	return (a.points or 99) < (b.points or 99)
end)

C.emit({
	item = C.itemSummary(item),
	mainSkill = mainName,
	unsupportedLines = unsupported,
	maxPoints = maxPoints,
	options = options,
})
