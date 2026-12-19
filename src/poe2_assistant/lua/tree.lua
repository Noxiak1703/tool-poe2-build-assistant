-- Passive tree as JSON for the web view, with everything needed to draw it like PoB does:
--   nodes (position, state, icon, frame, sizes), connections (line or arc),
--   backgrounds (class, own ascendancy) and the sprite rectangles in PoB's .webp files.
-- Geometry and sizes as in PoB's PassiveTree:BuildConnector / GetNodeTargetSize and PassiveTreeView:DrawAsset.
-- Of the ascendancy nodes only those of the character's own ascendancy are included (asc = 1).
-- Arguments: 1 = path to the build XML
local C = dofile(POBTOOL_DIR .. "/common.lua")
C.loadBuild(POBTOOL_ARGS[1])

local spec = build.spec
local tree = spec.tree
local radii, scale = tree.orbitRadii, tree.scaleImage or 1
local function r1(v) return math.floor(v * 10 + 0.5) / 10 end
local TYPE = { Normal = "n", Notable = "s", Keystone = "k", Socket = "j", Mastery = "m", ClassStart = "c", AscendClassStart = "c" }
local myAsc = spec.curAscendClassName

-- Sprite rectangles: name -> { file, x, y, w, h }; only the ones actually used are returned
local spriteIndex = {}
for file, names in pairs(tree.spriteCoords or {}) do
	for name, c in pairs(names) do spriteIndex[name] = { file, c.x, c.y, c.w, c.h } end
end
local sprites = {}
local function use(name)
	if name and spriteIndex[name] then sprites[name] = spriteIndex[name]; return name end
end

local nodes, edges = {}, {}
local keep = {}
for id, tn in pairs(tree.nodes) do
	if (not tn.ascendancyName or tn.ascendancyName == myAsc) and tn.type ~= "OnlyImage" and tn.x and tn.y and not tn.isProxy then
		local sn = spec.nodes[id]
		local g = sn or tn          -- the build's node (may be replaced) for name, stats and icon
		local ts = g.targetSize or tn.targetSize or {}
		local ov = g.overlay or {}
		local fa, fu, fp = ov.alloc, ov.unalloc, ov.path
		if tn.type == "AscendClassStart" then fa, fu, fp = "AscendancyMiddle", "AscendancyMiddle", "AscendancyMiddle" end
		keep[id] = true
		nodes[#nodes + 1] = {
			id = id, x = r1(tn.x), y = r1(tn.y), t = TYPE[tn.type] or "n",
			a = (sn and sn.alloc) and 1 or 0, n = g.dn, sd = g.sd,
			cls = tn.classesStart and true or nil, asc = tn.ascendancyName and 1 or nil,
			ic = tn.type ~= "ClassStart" and tn.type ~= "AscendClassStart" and use(g.icon) or nil,
			fa = use(fa), fu = use(fu), fp = use(fp),
			tw = ts.width, ow = ts.overlay and ts.overlay.width or nil,
		}
	end
end

for id, tn in pairs(tree.nodes) do
	if keep[id] and not tn.classesStart then
		for _, con in pairs(tn.connections or {}) do
			local o = tree.nodes[con.id]
			if o and keep[con.id] and con.id ~= id and not o.classesStart and o.ascendancyName == tn.ascendancyName then
				local e = { a = id, b = con.id }
				if con.orbit and con.orbit ~= 0 and radii[math.abs(con.orbit) + 1] then
					-- arc with its own radius (connection between groups)
					local r = radii[math.abs(con.orbit) + 1] * scale
					local dx, dy = o.x - tn.x, o.y - tn.y
					local dist = math.sqrt(dx * dx + dy * dy)
					if dist > 0 and dist < r * 2 then
						local perp = math.sqrt(r * r - dist * dist / 4) * (con.orbit > 0 and 1 or -1)
						e.cx, e.cy, e.r = r1(tn.x + dx / 2 + perp * (dy / dist)), r1(tn.y + dy / 2 - perp * (dx / dist)), r1(r)
					end
				elseif tn.g == o.g and tn.o == o.o and tn.group and radii[tn.o + 1] then
					-- same orbit of the same group: arc around the group centre
					e.cx, e.cy, e.r = r1(tn.group.x * scale), r1(tn.group.y * scale), r1(radii[tn.o + 1] * scale)
				end
				edges[#edges + 1] = e
			end
		end
	end
end

-- Backgrounds: class picture in the centre (ascendancy variant if chosen) and the own ascendancy's picture
local bgs = {}
local cls = tree.classes[spec.curClassId]
if cls and cls.background then
	local img = cls.background.image
	if spec.curAscendClassId ~= 0 and cls.classes[spec.curAscendClassId] then img = cls.classes[spec.curAscendClassId].background.image end
	bgs[#bgs + 1] = { img = use(img), x = cls.background.x * scale, y = cls.background.y * scale, w = cls.background.width, h = cls.background.height }
	if use("BGTree") and cls.background.bg then
		bgs[#bgs + 1] = { img = "BGTree", x = cls.background.x * scale, y = cls.background.y * scale, w = cls.background.bg.width, h = cls.background.bg.height }
	end
end
local an = tree.ascendNameMap and tree.ascendNameMap[myAsc]
if an and an.ascendClass.background then
	local b = an.ascendClass.background
	bgs[#bgs + 1] = { img = use(b.image), x = b.x * scale, y = b.y * scale, w = b.width, h = b.height, asc = true }
end

-- Point counts as shown in PoB's tree tab
local used, ascUsed, _, _, ws1, ws2 = spec:CountAllocNodes()

C.emit({ nodes = nodes, edges = edges, cls = spec.curClassName, asc = myAsc, version = tree.treeVersion,
	sprites = sprites, bgs = bgs, points = used, ascPoints = ascUsed, weaponSetPoints = { ws1, ws2 } })
