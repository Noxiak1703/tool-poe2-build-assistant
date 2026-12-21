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
local sprites, spriteFiles = {}, {}
-- Current PoB ships DDS texture arrays (ddsCoords: a slice number, or an x/y/w/h rect inside a
-- slice); older versions had webp atlases (spriteCoords). The web view needs one PNG per atlas:
-- the server converts the .dds.zst slices that are actually used into a compact grid (see
-- spriteFiles) and serves it in place of the .webp file named here.
local ddsMode = not next(tree.spriteCoords or {}) and tree.ddsCoords ~= nil
local rawIndex, used = {}, {}
if ddsMode then
	for file, names in pairs(tree.ddsCoords) do
		local tw, th = file:match("_(%d+)_(%d+)_")
		for name, c in pairs(names) do
			if type(c) == "number" then
				rawIndex[name] = { file = file, slice = c - 1, x = 0, y = 0, w = tonumber(tw) or 0, h = tonumber(th) or 0, tileW = tonumber(tw) or 0, tileH = tonumber(th) or 0 }
			else
				rawIndex[name] = { file = file, slice = (c[5] or 1) - 1, x = c[1], y = c[2], w = c[3], h = c[4], tileW = tonumber(tw) or c[3], tileH = tonumber(th) or c[4] }
			end
		end
	end
else
	for file, names in pairs(tree.spriteCoords or {}) do
		for name, c in pairs(names) do rawIndex[name] = { file = file, x = c.x, y = c.y, w = c.w, h = c.h } end
	end
end
local function use(name)
	if name and rawIndex[name] then
		used[name] = rawIndex[name]
		if not ddsMode then sprites[name] = { rawIndex[name].file, rawIndex[name].x, rawIndex[name].y, rawIndex[name].w, rawIndex[name].h } end
		return name
	end
end
local function finalizeSprites()
	if not ddsMode then return end
	local perFile = {}
	for _, e in pairs(used) do
		local f = perFile[e.file]
		if not f then f = { slices = {}, seen = {}, tileW = e.tileW, tileH = e.tileH }; perFile[e.file] = f end
		if not f.seen[e.slice] then f.seen[e.slice] = true; f.slices[#f.slices + 1] = e.slice end
	end
	for file, f in pairs(perFile) do
		table.sort(f.slices)
		local cols = math.ceil(math.sqrt(#f.slices))
		local rank = {}
		for i, sl in ipairs(f.slices) do rank[sl] = i - 1 end
		local png = file:gsub("%.dds%.zst$", ".png"):gsub("%.dds$", ".png")
		for name, e in pairs(used) do
			if e.file == file then
				local pos = rank[e.slice]
				sprites[name] = { png, (pos % cols) * f.tileW + e.x, math.floor(pos / cols) * f.tileH + e.y, e.w, e.h }
			end
		end
		spriteFiles[png] = { src = file, tileW = f.tileW, tileH = f.tileH, cols = cols, slices = f.slices }
	end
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

finalizeSprites()

-- Point counts as shown in PoB's tree tab
local used, ascUsed, _, _, ws1, ws2 = spec:CountAllocNodes()

C.emit({ nodes = nodes, edges = edges, cls = spec.curClassName, asc = myAsc, version = tree.treeVersion,
	sprites = sprites, spriteFiles = spriteFiles, bgs = bgs, points = used, ascPoints = ascUsed, weaponSetPoints = { ws1, ws2 } })
