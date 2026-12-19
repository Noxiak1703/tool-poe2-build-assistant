-- Gemeinsame Hilfsfunktionen für die Lua-Skripte des Assistenten.
-- Laufen über lua_runner.py mit Arbeitsverzeichnis <PoB>/src.
local M = {}

M.realPrint = print

function M.readFile(path)
	local f = assert(io.open(path, "rb"))
	local s = f:read("*a")
	f:close()
	return s
end

-- Lädt einen Build aus einer PoB-XML-Datei. PoBs Startmeldungen werden unterdrückt.
function M.loadBuild(path)
	print = function() end
	ConPrintf = function() end
	dofile("HeadlessWrapper.lua")
	loadBuildFromXML(M.readFile(path), "assistent")
	print = M.realPrint
end

-- Gibt das Ergebnis als eine JSON-Zeile hinter einer Markierung aus (Python liest nur diese Zeile)
function M.emit(tbl)
	local json = require("dkjson")
	io.stdout:write("###JSON###", json.encode(tbl), "\n")
	io.stdout:flush()
end

-- Werte, die für jeden Charakter interessant sind (Namen wie in PoBs Ausgabe)
M.STAT_KEYS = {
	"Life", "EnergyShield", "Mana", "Spirit", "SpiritUnreserved", "TotalEHP",
	"Armour", "Evasion", "EvadeChance", "BlockChance",
	"FireResist", "ColdResist", "LightningResist", "ChaosResist",
	"FireResistOverCap", "ColdResistOverCap", "LightningResistOverCap",
	"MissingFireResist", "MissingColdResist", "MissingLightningResist", "MissingChaosResist",
	"Str", "Dex", "Int", "ReqStr", "ReqDex", "ReqInt",
	"PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken",
	"LightningMaximumHitTaken", "ChaosMaximumHitTaken",
	"LifeRegenRecovery", "ManaRegenRecovery",
}

local function round(v)
	if type(v) ~= "number" then return v end
	return math.floor(v * 10 + 0.5) / 10
end

function M.stats(o)
	local s = {}
	for _, k in ipairs(M.STAT_KEYS) do
		if o[k] ~= nil then s[k] = round(o[k]) end
	end
	s.MovementSpeed = round(((o.EffectiveMovementSpeedMod or 1) - 1) * 100)
	return s
end

-- Name einer Sockelgruppe: erster aktiver (nicht unterstützender) Gem
local function groupName(g, i)
	for _, gem in ipairs(g.gemList or {}) do
		local grant = gem.gemData and gem.gemData.grantedEffect
		if gem.nameSpec and gem.nameSpec ~= "" and not (grant and grant.support) then
			return gem.nameSpec
		end
	end
	return g.label ~= "" and g.label or ("Gruppe " .. i)
end

-- Name des in PoB gewählten Hauptskills
function M.mainSkillName()
	local i = build.mainSocketGroup
	local g = i and build.skillsTab.socketGroupList[i]
	return g and groupName(g, i) or nil
end

-- Alle aktivierten Sockelgruppen mit Index und Name
function M.skillGroups()
	local res = {}
	for i, g in ipairs(build.skillsTab.socketGroupList) do
		if g.enabled ~= false then
			local gems = {}
			for _, gem in ipairs(g.gemList or {}) do
				if gem.nameSpec and gem.nameSpec ~= "" then
					gems[#gems + 1] = { name = gem.nameSpec, level = gem.level, quality = gem.quality,
						enabled = gem.enabled ~= false }
				end
			end
			res[#res + 1] = { index = i, name = groupName(g, i), slot = g.slot, gems = gems }
		end
	end
	return res
end

-- Schaden je Skill über PoBs schlanken Rechner. `extra` wird jedem Aufruf mitgegeben
-- (z. B. repSlotName/repItem für einen probeweisen Item-Tausch).
function M.dpsBySkill(calc, extra)
	local res = {}
	for _, g in ipairs(M.skillGroups()) do
		local opts = { mainSocketGroup = g.index }
		for k, v in pairs(extra or {}) do opts[k] = v end
		local ok, o = pcall(calc, opts)
		if ok and o then
			local dps = o.CombinedDPS or o.TotalDPS or 0
			if dps > 0 then
				res[g.name] = { dps = round(dps), hit = round(o.TotalDPS or 0), speed = round(o.Speed or 0),
					crit = round(o.CritChance or 0) }
			end
		end
	end
	return res
end

function M.itemSummary(item)
	if not item then return nil end
	return { name = item.name, base = item.baseName, rarity = item.rarity }
end

function M.equipped(slotName)
	local slot = build.itemsTab.slots[slotName]
	local item = slot and slot.selItemId and build.itemsTab.items[slot.selItemId]
	return item
end

return M
