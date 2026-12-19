-- Quest rewards of acts 1 to 4, for Path of Building versions that no longer have quest data of their own
-- (PoB removed its quest Configuration options in December 2026). Taken from PoB's earlier
-- Data/QuestRewards.lua (MIT licence); the same rewards are listed by the Solved Exile planner for 1.0.
-- pobKey is the Configuration key the older PoB versions used: values saved under it (in the build or in
-- quests.json) are taken over. Fixed rewards are assumed done unless switched off; choices default to none.
return {
	{ act = 1, area = "Clearfell", info = "Beira", pobKey = "questAct 1ClearfellBeira", stat = "+10% to Cold Resistance", default = true },
	{ act = 1, area = "Freythorn", info = "King In The Mists", pobKey = "questAct 1FreythornKing In The Mists", stat = "+30 to Spirit", default = true },
	{ act = 1, area = "Ogham Manor", info = "Candlemass", pobKey = "questAct 1Ogham ManorCandlemass", stat = "+20 to maximum Life", default = true },
	{ act = 2, area = "Valley of the Titans", info = "Medallion", pobKey = "questAct 2Valley of the TitansMedallion", options = { "30% increased Charm Charges Gained\n\t+1 Charm Slot", "30% increased Charm Effect Duration\n\t+1 Charm Slot" } },
	{ act = 2, area = "Spires of Deshar", info = "Sisters of Garukhan Shrine", pobKey = "questAct 2Spires of DesharSisters of Garukhan Shrine", stat = "+10% to Lightning Resistance", default = true },
	{ act = 3, area = "Azak Bog", info = "Ignagduk", pobKey = "questAct 3Azak BogIgnagduk", stat = "+30 to Spirit", default = true },
	{ act = 3, area = "Venom Crypts", info = "Venom Draught", pobKey = "questAct 3Venom CryptsVenom Draught", options = { "25% increased Stun Threshold", "30% increased Elemental Ailment Threshold", "25% increased Mana Regeneration Rate" } },
	{ act = 3, area = "Jiquani's Machinarium", info = "Blackjaw", pobKey = "questAct 3Jiquani's MachinariumBlackjaw", stat = "+10% to Fire Resistance", default = true },
	{ act = 4, area = "Eye of Hinekora", info = "Silent Hall", pobKey = "questAct 4Eye of HinekoraSilent Hall", stat = "5% increased Maximum Mana", default = true },
	{ act = 4, area = "Eye of Hinekora", info = "Tribal Medicine", pobKey = "questAct 4Eye of HinekoraTribal Medicine", options = { "30% increased Global Armour, Evasion and Energy Shield", "+15% of Armour also applies to Elemental Damage\n\tGain Deflection Rating equal to 12% of Evasion Rating\n\t12% faster start of Energy Shield Recharge" } },
	{ act = 4, area = "Halls Of The Dead", info = "Tawhoa's Test", pobKey = "questAct 4Halls Of The DeadTawhoa's Test", options = { "+5 to Dexterity", "+5% to Lightning Resistance" } },
	{ act = 4, area = "Halls Of The Dead", info = "Tasalio's Test", pobKey = "questAct 4Halls Of The DeadTasalio's Test", options = { "+5 to Intelligence", "+5% to Cold Resistance" } },
	{ act = 4, area = "Halls Of The Dead", info = "Ngamahu's Test", pobKey = "questAct 4Halls Of The DeadNgamahu's Test", options = { "+5 to Strength", "+5% to Fire Resistance" } },
	{ act = 4, area = "Abandoned Prison", info = "Goddess of Justice", pobKey = "questAct 4Abandoned PrisonGoddess of Justice", options = { "30% increased Life Recovery from Flasks", "30% increased Mana Recovery from Flasks" } },
}
