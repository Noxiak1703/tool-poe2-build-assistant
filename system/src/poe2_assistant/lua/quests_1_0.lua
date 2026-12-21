-- Quest rewards of PoE2 1.0 after Act 4, which PoB's QuestRewards.lua does not have yet
-- (PoB still lists the older Interlude quests there). Rewards that only grant passive points
-- are left out: they change no stats.
-- Source: the 1.0 quest list of the Solved Exile build planner (December 2026); the two Act 5
-- rewards were also checked against a character sheet in game.
-- act = 99 means endgame. default = assumed done when the player has not set it.
return {
	{ id = "act5_cisterns", act = 5, area = "The Cisterns", stat = "5% increased maximum Life", default = true },
	{ id = "act5_blighted_crypt", act = 5, area = "Blighted Crypt", stat = "+40 to Spirit", default = true },
	{ id = "endgame_vorana", act = 99, area = "Vorana's Boon", stat = "+5% to all Elemental Resistances", default = false },
	{ id = "endgame_uhtred", act = 99, area = "Uhtred's Boon", stat = "+10 to Spirit", default = false },
	{ id = "endgame_medved", act = 99, area = "Medved's Boon", stat = "5% increased maximum Life\n5% increased maximum Mana", default = false },
}
