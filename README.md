A fork of 010 binary templates (https://github.com/three-houses-research-team/010-binary-templates) from Three Houses Research Team

This fork is based on Triabolical's edits to the Three Houses Research Team's 010 binary template, which I cloned and made edits to for my personal use, so things such as the "Category: Reichard" was meant to organize the templates neatly in the templates selection list, not meant as taking ownership of the entire work.

This fork includes some updated information and files discovered by Triabolical ( https://github.com/triabolicals ) and myself, and I later plan to add just the new information/files (without the personal modifications) to the original repository.

In general it was refactored to improve file parsing speed, used clones of enums of different data sizes to be more accurate to the game code (which sometimes revealed some unknown functionality), attempting to clean up and be consistent, replacing char[numChars] with string, etc.

---

**niltwill:** I forked this to make it include everything from the original templates as well (so everything is in one place), to separate the scripts (.1sc format) from the rest, and to include some new ones. Feel free to reuse/include whatever you need. I didn't do a very thorough testing and experimentation - any updates & corrections are welcome.

Here is the list of the new/updated files:

* Archive-Related/INFO1.bt
* Audio-Related/KTSR.bt
* Container-Related/EntryBlock.bt
* Container-Related/FE3H_Containers.bt
* Container-Related/KTSlotContainer.bt
* Effect-Related/EffectSlots_5914.bt
* Effect-Related/EffectTable.bt
* Effect-Related/MapGimmickShot_5893.bt
* Effect-Related/UnitHighlight_5908.bt
* Effect-Related/VfxArchive.bt
* Enum/MonasteryNameID_enum.bt
* Enum/Misc.bt
* Map-Related/DCL0.bt
* Map-Related/G1SharedStructures.bt
* Map-Related/LightPresets_555.bt
* Map-Related/MDLK.bt
* Map-Related/MonasteryAreaMap.bt
* Map-Related/OBJD.bt
* Map-Related/Ramp_554.bt
* Map-Related/River.bt
* Map-Related/Scen.bt
* Map-Related/SLO.bt
* Map-Related/StageInfo.bt
* Map-Related/StagePackage.bt
* Model-Related/G2S.bt
* Model-Related/KPS3.bt
* Scripts/SaveEntry_UpdateChecksum-RunTemplate.1sc
* Scripts/SaveSystem_UpdateChecksum-RunTemplate.1sc
* Scripts/save_updatechecksum.py
* tools/fe3h_containers.py
* tools/kt_gz.py
* 37.bt
* BinGz.bt
* fixed_areadata.bt
* fixed_castle_regon_data.bt
* fixed_cut_in.bt
* fixed_gallery.bt
* fixed_onlinedata.bt
* fixed_scenario_abyss.bt
* fixed_stagedata.bt
* fixed_StageEnvInfo.bt
* fixed_tutorial.bt
* fixed_warpdata.bt
* ktgz.bt
* MapSpawnData_bai.bt
* MonasterySpawnData_bai.bt
* MonasteryTextData.bt
* person_monitor.bt
* saveSystem.bt
* Tile.bt

The most important addition (and what I was missing the most) would be the **MonasterySpawnData_bai.bt** - so now you can change the entities' (character) parameters during the monastery explorations. For example, to hide someone (e.g. NPCs that clash with each other on their routes), set the "unavailable_flag" to 1. *Important:* you must re-enter the monastery exploration phase from the calendar (use an earlier save at the calendar), because using an existing save file during the exploration phase (of the chapter you're in) will not apply your changes (because it's already stored/cached in the save data - where exactly and how to nullify it is unknown for now).

**To be done:** update the event files on the basis of RE (or better yet, just use my GUI event editor). Eventually, do more RE and analysis of the model stuff too, besides G2S - that's quite hard though.
