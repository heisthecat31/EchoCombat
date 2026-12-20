"""Stage every DOT / drone / gun patch, repack both Echo installs, then launch a test session.

1. Stage into `build/stage` (wiped first), in an order where each step builds on
   the last:
     fix_dot.py --base <gun patch> --stage   gun patch tree + merged JSON (DOT preset)
   The extract-based tools read build/source: the gun patch's copy of each table
   they edit when it has one, otherwise the extract's.
     fix_drone.py                            drone registry / damage / cooldown, on that JSON
     fix_drone_script.py, fix_drone_bullet.py
     fix_drone_model.py                      DRONE: the sidearm on a CubeSat (assets/drone/Drone4.glb)
     fix_dot_stick.py, fix_dot_constraints.py, fix_dot_dampener.py, fix_dot_script.py,
     fix_shared_frisbee.py
     fix_smoke.py (+ veil_fx.py)             UMBRAL VEIL tac mod: detonator smoke clouds, no wall
     veil_sound.py                           UMBRAL VEIL smoke sound (assets/umbral_veil.wav), callout audio
     fix_vo.py                               announcer equip callouts for the gear with none (assets/vo/)
     fix_buff.py                            POWER BOOST tac mod: Repair Matrix in purplish red
     fix_point.py                            POINT tac mod: a stun field where its wall lands
     fix_party_guns.py                       CONFETTI / BUBBLE / MONEY GUN: Pulsar party guns (data half)
     fix_medigun.py                          MEDIGUN: COMET's gun with a one-teammate Repair Matrix beam
     gear_icons.py                           gear table / HUD icons for the new gear, from a texture of our own
     fix_loc_fx.py                           TRANSLOCATOR: stun field effect + sound on teleport
     fix_dot_trigger.py                      stacks onto the drone's script table
     fix_starburst_div.py                    STARBURST: no divide-by-zero log every frame
     fix_rules_terminal.py                   private Combat matches: RULES button on the podium terminal
     fix_capture_points.py                   RULES starting scores = capture-point starting points
     fix_rules_pages.py                      RULES page 2 (LOADOUTS) behind RESTART = NEXT
     fix_rules_netsettings.py                Combat levels get a synced rules-settings actor (paged RULES)
     fix_team_ready.py                       TEAM READY works with more than one player (6fa8 flag toggle)
2. `evrtool repack` each install. QuickRepack always starts from the stock
   manifest (`manifests/<pkg>.bak`), so the stage must hold every patch you
   want live: anything left out goes back to stock.
3. `evrtool findlive` checks that the new scripts (DOT trigger, smoke) made it into each
   manifest, and its DLL is written to `bin/win10/scripts/`, which is where
   Echo actually loads script code from.
4. The DLLs (build_powerboost.bat, build_dronefix.bat, build_loader.bat, with
   MSVC; --no-build installs the ones already built in out/) go into each install:
   PowerBoost.dll, DroneFix.dll and VeilNet.dll in bin/win10/plugins/, the plugin loader as
   bin/win10/dbgcore.dll.
5. Launch the headless instances from the server install, then the VR client
   from the other install.

    python tools/deploy_and_launch.py                                 # build, deploy, launch
    python tools/deploy_and_launch.py --no-launch                     # build and deploy only
    python tools/deploy_and_launch.py --launch-only                   # skip patching

The installs come from local.json (copy local.example.json) or --server-install /
--client-install; the game files from data/extract and data/gunpatch.

Echo must not be running in either install while repacking; `--kill` closes it.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
STAGE = os.path.join(ROOT, "build", "stage")
EVRTOOL_DIR = os.path.join(ROOT, "evrtool")
EVRTOOL = os.path.join(EVRTOOL_DIR, "evrtool.exe")

sys.path.insert(0, TOOLS)
from echocombat_config import local  # noqa: E402

LOCAL = local()                       # local.json: this machine's paths (see local.example.json)
EXTRACT = LOCAL["extract"]            # the game files the build reads (default: data/extract)
GUNPATCH = LOCAL["gunpatch"]          # the combat gun patch tree (default: data/gunpatch)
SERVER_INSTALL = LOCAL["server_install"]   # Echo VR install the headless servers run from
CLIENT_INSTALL = LOCAL["client_install"]   # Echo VR install the VR client runs from
DATA_DIR = os.path.join("_data", "5932408047", "rad15", "win10")
EXE = os.path.join("bin", "win10", "echovr.exe")
PACKAGE = "48037dc70b0ecab2"
#: The install's second, small package. It may hold its own copy of a sound bank,
#: which the game then loads instead of the main package's.
SIDE_PACKAGE = "2b47aab238f60515"

#: Headless instances started from the server install. Edit to match how you
#: normally start them (region, ports, config path...).
HEADLESS_COUNT = 2
HEADLESS_ARGS = "-server -headless"
#: The VR client, started from the client install.
CLIENT_ARGS = ""

JSON_TYPE = "607d858c90268f9a"
DOT_TRIGGER_SCRIPT = "4e8af51fe7d6af8c"
#: Type folders the extract-based fix tools read and rewrite. Where the gun
#: patch carries its own copy of one of these tables, the tools start from that
#: copy instead of the pristine extract, so both sets of edits survive. Every fix
#: tool is a no-op on input it has already patched.
FIX_TYPES = [
    "5b723f040a3778ee", "dde8fffc5b4d7ad4", "f2676c58c07bab0c", "2b292830e51c4fd2",
    "92abd3e1432bf5e8", "d99f6bbd8009c92c", "4fd65c8d2b63d470", "21a09c2016d8f3e6",
    "4af215b19b297c34",                         # explosions: POINT's stun on the barrier wall (fix_point.py)
    "ea51a0d76eb90142", "96832b652460ecde",     # models, texture streaming: the DOT's field bubble (fix_dot_field.py)
]
LEVELS = ["42670f2bed45703c", "43e2da7914642604", "43e2da7a0c623a19",
          "cb9977f7fc2b4526", "df5ca7b7dfa383d4"]
SCRIPTS_TYPE = "6eace9f64204fd0"
DET_SCRIPT = "190ed14fe3da5ed1"
DOT_SCRIPT = "97d0806e6ea89130"
SHARED_SCRIPT = "190ed14fe6c74dd3"
TACMOD_CONTROLLER = "4b65d1b009973281"
BARRIER_SCRIPT = "b87ba2039b049d5e"
SMOKE_SCRIPT = "94ba7ca09dcf7b0b"
STUN_SCRIPT = "190ed14ff6dc4ad8"
SOUND_BANK_TYPE, VEIL_BANK = "6d358eef7bb85a98", "3f1464db1fe49b5"
POINT_SOUND_BANK = "c823e2c9bc0168ad"           # the stun field's sounds, copied into the veil bank
WALL_SCRIPT = "ac4e9374a146d3a4"
#: (no longer used: the networked UMBRAL VEIL once read its params with this script's query)
QUERY_SCRIPT = "c3178dbdb1250dce"
HEAL_SCRIPT = "6a0f689e5b91c666"
BUFF_SCRIPT = "4b65d1b0088d2682"
POINT_SCRIPT = "94ba7ca39fc97e1a"
PARTICLE_TYPES = ("3ae7c41914252baa", "be45c22fa8c2d3f")   # particle effect + its companion asset
BUFF_PARTICLES = ("39424707bb2df316", "be696d7d300cbaf7",   # Repair Matrix's beam and hand effects
                  "de22b615c9c69cdd")                       # the stun field (fix_buff --fx-test)
WRAITH_SCRIPT = "e1971566197d460"
LOC_SCRIPT = "9398a165c004a9c0"          # TRANSLOCATOR (fix_loc_fx.py: teleport effect + sound)
STARBURST_SCRIPT = "a9db89899292a98f"    # STARBURST gun (fix_starburst_div.py: divide-by-zero log)
TERMINAL_SCRIPT = "d4653fc2065e8184"     # private-match podium terminal (fix_rules_terminal.py: RULES in Combat)
ORB_SCRIPT = "e57332952e1cd478"          # spawn orbs (fix_orb_pause.py: PAUSE gives the pre-match orbs)
STATION_SCRIPT = "e0fdfda9a944e8ff"      # equipment station (fix_station_cells.py: LOADOUTS column changes)
COMBAT_MODE_SCRIPT = "6fa8cc9cd721a563"  # Combat game mode: keeps the RULES values (fix_capture_points.py)
CAPTURE_POINT_SCRIPT = "b7d10bcffcb2a780" # capture point: each team's points (fix_capture_points.py)
#: the private-match rules settings actor (fix_rules_netsettings.py): its level resources
#: in each patched Combat level, read beside Arena's (the source of the copies), and the
#: settings file it names (config/combat_custom_rules.json -> sourcedb uisettings)
RULES_LEVELS = ("43e2da7914642604",)      # Dyson first
ARENA_LEVEL = "576ed3f8428ebc4b"
RULES_LEVEL_TYPES = ("347869ce492dc7da", "ac05e44816844a00", "c29715d62e039402",
                     "6901365c8bb8bf50", "2a41cf1c1d9e5d32")
RULES_NETUI_TYPE = "515bf2b6e2687c68"
#: CONFETTI / BUBBLE / MONEY GUN (fix_party_guns.py, fix_party_fx.py): unfinished, not built.
#: (Their Pulsar script caves called PowerBoost through the RULES mailbox +40h, which is the
#: veil's use counter, 0x2104F00: a veil use corrupted the pointer and the next Pulsar shot
#: crashed, 2026-11-07. Move that slot before turning this on.)
PARTY_GUNS = False
#: the levels with a loadout terminal: fix_party_guns.py adds the confetti to their archives
PARTY_FX_SOURCES = ("1432f4f2b0f840df", "7676880776a1f757")   # the round-win confetti (orange, blue)
PULSAR_SCRIPT = "cff4557b7d2ce426"       # the Pulsar's weapon script (fix_party_fx.py: gated, and copied as the party gun script)
PARTY_GUN_LEVELS = ("cb9977f7fc2b4526", "43e2da7914642604", "42670f2bed45703c", "df5ca7b7dfa383d4", "43e2da7a0c623a19")
RULES_SETTINGS = "combat_custom_rules.json"
#: Off: the paged RULES screen is the podium's own (fix_rules_pages.py), so the settings actor is
#: not needed (and it is the suspect for a black screen on a Dyson client, 2026-11-04).
RULES_SETTINGS_ACTOR = False
#: the post-match terminal's map buttons (fix_map_terminal.py): copies of its REMATCH button in
#: these levels, rows added to each table the button's actors own
MAP_TERMINAL_LEVELS = ("43e2da7914642604", "42670f2bed45703c", "df5ca7b7dfa383d4", "43e2da7a0c623a19")
MAP_TERMINAL_TYPES = ("347869ce492dc7da", "142026f469321d54", "22f9fcb2d5e52e3c", "2464c4ed290f3268",
                      "7f49abae39aaf2aa", "92abd3e1432bf5e8", "ca5a03d5a497238c", "d99f6bbd8009c92c",
                      "e9b24ea816dece48", "4127ff2ffe6be26a", "822fd4ccb42e8a3c")
#: The RULES mailbox (fix_capture_points.py, fix_rules_pages.py, VeilNet.dll): 0x30 spare bytes
#: past echovr.exe's .data, this far below the veil's mailbox (veil_fx.mailbox_rva): page end
#: - 0x140, 0x2104EC0 on the current exe, clear of every fixed rva the other patches use (the
#: veil's LAST_TAKE_RVA sits at page end - 0x20).
RULES_MAILBOX_BELOW_VEIL = 0x130
VO_SCRIPT = "7c10e713aec2f12b"           # the announcer's equip callouts (fix_vo.py)
DRONE_SCRIPT = "221a0a3a2e56d247"        # the drone's own script (fix_drone_fx.py: its death effect)
GLOBAL_LEVEL = "3f9915d3001dc28e"
#: gear icons (gear_icons.py): the stock icon atlases (descriptor + DDS) -- the HUD's
#: gear sheet and the shared UI sheet the equipment station uses -- and their canvases
GEAR_ICON_ATLASES = ("d8b84ca5707d3bd2", "9ec57c5df16fef80", "7da6dd100d552a00")   # last: spectator HUD
GEAR_ICON_TEXTURE_TYPES = ("4a4c32c49300b8a0", "beac1969cb7b8861")
GEAR_ICON_CANVAS_TYPE = "59a9bd6e4525ecc4"
GEAR_ICON_CANVASES = ("1e5d2a97184cad81", "2262b1c4c25c734e", "6083f456d52ef5f1", "b138c20e60e662a1",
                      "13361c4773e07b3e", "2d06e14794a11e31", "8fcec01d07930956", "f4cc172339347e8b",
                      "5546fc45ea60c419", "6705b33841b53ba3", "8839cd82f4f101e7", "6705ba254cb733b1",
                      "d97d0f6bb809966d",    # the spectator HUD's gear slots / name plates / kill ticker
                      "72e4349798ae3ea1")    # the last: the station's element index (gear_icons.INDEX_CANVAS)
SOURCE = os.path.join(ROOT, "build", "source")
#: what fix_dot_field.py copies the DOT's red field bubble from: the arc mine's bubble model
#: (eight files) and its two materials
DOT_BUBBLE_SOURCES = [(t, m) for m in ("7e824dad4cd4ef3",) for t in (
    "230554bc3beca38c", "4e426f88c1b5d7ac", "73d312a620da3824", "7b9a4c9fd03f37eb", "a388ea69e5108f4c",
    "b7d338793fa37832", "c2434c5a99e139ce", "e642bfb1abcf76df")] + [
    ("e3e0266f1911dafa", "4a9b00b6ec40fbfa"), ("e3e0266f1911dafa", "7ac7845083d5e9a6")]
#: what tools/fix_drone_model.py builds the drone's CubeSat from (its source_files())
DRONE_MODEL_SOURCES = [(t, "171942614d4df2b3") for t in (
    "230554bc3beca38c", "73d312a620da3824", "7b9a4c9fd03f37eb", "b7d338793fa37832",
    "4e426f88c1b5d7ac", "a388ea69e5108f4c",
    "c2434c5a99e139ce")] + [                          # (the blank keeps the donor's texture streaming)
    (t, "c0fb34e681a628f1") for t in ("4984e2bbb2ddb256", "43ddbd692282a6a7")] + [
    ("4a4c32c49300b8a0", "d8b84ca5707d3bd2"),
    ("b7d338793fa37832", "3ce2965d2a7b3975")]              # the ordnance shell's collision (the hitbox)
#: what tools/rm_preview/buff_assets.py copies from: Repair Matrix's cross mesh (four assets)
#: and the beam sparks' colour texture (two)
BUFF_ARROW_SOURCES = [(t, "c90ff12470c68d3b") for t in ("37102e4b27955a14", "73d312a620da3824",
                                                          "c2434c5a99e139ce", "e7a8ab5ceaef49cb")] +                      [(t, "3f39c6f7d0747367") for t in ("beac1969cb7b8861", "4a4c32c49300b8a0")]


def run(cmd, **kw):
    print(">", " ".join(cmd))
    r = subprocess.run(cmd, **kw)
    if r.returncode:
        sys.exit(f"failed ({r.returncode}): {' '.join(cmd)}")


def tool(name, *args):
    run([sys.executable, os.path.join(TOOLS, name), *args])


def gunpatch_root(path: str) -> str:
    """The folder holding 607d858c90268f9a/, at `path` or one level down."""
    if os.path.isdir(os.path.join(path, JSON_TYPE)):
        return path
    subs = [os.path.join(path, d) for d in os.listdir(path)] if os.path.isdir(path) else []
    hits = [d for d in subs if os.path.isdir(os.path.join(d, JSON_TYPE))]
    if len(hits) == 1:
        return hits[0]
    sys.exit(f"{path} has no {JSON_TYPE}/ folder (extract the zip and point at the folder holding it)")


def overlay(base: str, extract: str):
    """build/source: the tables the fix tools read, gun patch copy first, else the extract."""
    from_patch = set()
    wanted = [(t, lvl) for t in FIX_TYPES for lvl in LEVELS] + [(SCRIPTS_TYPE, DET_SCRIPT), (SCRIPTS_TYPE, DOT_SCRIPT),
                                                    (SCRIPTS_TYPE, SHARED_SCRIPT),
                                                    (SCRIPTS_TYPE, TACMOD_CONTROLLER),
                                                    (SCRIPTS_TYPE, BARRIER_SCRIPT),
                                                    (SCRIPTS_TYPE, STUN_SCRIPT),
                                                    (SOUND_BANK_TYPE, VEIL_BANK),
                                                    (SOUND_BANK_TYPE, POINT_SOUND_BANK),
                                                    (SCRIPTS_TYPE, WALL_SCRIPT),
                                                    (SCRIPTS_TYPE, QUERY_SCRIPT),
                                                    (SCRIPTS_TYPE, HEAL_SCRIPT),
                                                    (SCRIPTS_TYPE, WRAITH_SCRIPT),
                                                    (SCRIPTS_TYPE, LOC_SCRIPT),
                                                    (SCRIPTS_TYPE, STARBURST_SCRIPT),
                                                    (SCRIPTS_TYPE, TERMINAL_SCRIPT),
                                                    (SCRIPTS_TYPE, STATION_SCRIPT),
                                                    (SCRIPTS_TYPE, ORB_SCRIPT),
                                                    (GEAR_ICON_CANVAS_TYPE, "b655c5c7eaa080d7"),   # rules page (fix_rules_terminal.py)
                                                    (SCRIPTS_TYPE, COMBAT_MODE_SCRIPT),
                                                    (SCRIPTS_TYPE, CAPTURE_POINT_SCRIPT),
                                                    (SCRIPTS_TYPE, VO_SCRIPT),
                                                    (SCRIPTS_TYPE, DRONE_SCRIPT),
                                                    ("bd1868f576836696", "42670f2bed45703c"),   # drone health (fix_drone_health.py)
                                                    ("bd1868f576836696", "43e2da7914642604"),   # drone health (fix_drone_health.py)
                                                    ("bd1868f576836696", "43e2da7a0c623a19"),   # drone health (fix_drone_health.py)
                                                    ("bd1868f576836696", "cb9977f7fc2b4526"),   # drone health (fix_drone_health.py)
                                                    ("bd1868f576836696", "df5ca7b7dfa383d4"),   # drone health (fix_drone_health.py)
                                                    ("d99f6bbd8009c92c", GLOBAL_LEVEL),
                                                    ("1ad01a2a91709a1a", GLOBAL_LEVEL)] + [    # OVERCHARGE's own heal bubble (fix_buff.py)
        (t, fx) for t in PARTICLE_TYPES for fx in BUFF_PARTICLES] + [   # POWER BOOST's gold beam / hand
        (t, a) for t, a in BUFF_ARROW_SOURCES] + [                     # OVERCHARGE's arrows / sparks (buff_assets.py)
        (t, a) for t, a in DOT_BUBBLE_SOURCES] + [                     # the DOT field bubble (fix_dot_field.py)
        (t, lvl) for t in RULES_LEVEL_TYPES for lvl in RULES_LEVELS + (ARENA_LEVEL,)] + [   # fix_rules_netsettings.py
        (RULES_NETUI_TYPE, ARENA_LEVEL)] + [
        (t, lvl) for t in MAP_TERMINAL_TYPES for lvl in MAP_TERMINAL_LEVELS] + [   # fix_map_terminal.py
        ("2a41cf1c1d9e5d32", lvl) for lvl in PARTY_GUN_LEVELS] + [     # fix_party_guns.py: the confetti
        (t, fx) for t in PARTICLE_TYPES for fx in PARTY_FX_SOURCES] + [  # fix_party_fx.py: the burst's sources
        (SCRIPTS_TYPE, PULSAR_SCRIPT)] + [                             # ... and the Pulsar's muzzle node
        (t, a) for t, a in DRONE_MODEL_SOURCES] + [                    # the drone's CubeSat (fix_drone_model.py)
        (GEAR_ICON_CANVAS_TYPE, c) for c in GEAR_ICON_CANVASES] + [     # gear icons (gear_icons.py)
        (t, atlas) for t in GEAR_ICON_TEXTURE_TYPES for atlas in GEAR_ICON_ATLASES]
    for t, asset in wanted:
        src = os.path.join(base, t, asset)
        if os.path.exists(src):
            from_patch.add(t)
        else:
            src = os.path.join(extract, t, asset)
            if not os.path.exists(src):
                sys.exit(f"missing {t}/{asset} in both the gun patch and {extract}")
        os.makedirs(os.path.join(SOURCE, t), exist_ok=True)
        shutil.copy2(src, os.path.join(SOURCE, t, asset))
    if from_patch:
        print("starting from the gun patch's copy of:", ", ".join(sorted(from_patch)))


def veil_mailbox(installs) -> str:
    """The spare bytes in echovr.exe both UMBRAL VEIL scripts share (veil_fx.mailbox_rva).
    The staged scripts are the same for both installs, so their exes must agree."""
    sys.path.insert(0, TOOLS)
    from veil_fx import mailbox_rva
    rvas = {install: mailbox_rva(open(os.path.join(install, EXE), "rb").read()) for install in installs}
    if len(set(rvas.values())) != 1:
        sys.exit(f"the installs' echovr.exe builds differ ({rvas}); drop --veil-anchor-sound")
    return hex(next(iter(rvas.values())))


def stage(gunpatch: str, extract: str, preset: str, drone: bool, damping: float, smoke: bool = True,
          veil: tuple = (), fx_preview: int = 0, veil_sound: bool = True, buff: bool = True,
          buff_dr: float = None, buff_charge: float = None, buff_fx_test: bool = False,
          buff_rez: bool = True, point: bool = True, point_sound_preview: bool = False,
          point_event: str = None, buff_purple_fx: bool = True, drone_model: bool = True,
          medigun: bool = True, points_mailbox: int = 0):
    base = gunpatch_root(gunpatch)
    for d in (STAGE, SOURCE):
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d)
    overlay(base, extract)
    tool("fix_dot.py", "--base", base, "--preset", preset, "--stage", STAGE)
    src = ["--src", SOURCE, "--out", STAGE]
    if drone:
        tool("fix_drone.py", "--base", STAGE, "--out", STAGE)
        tool("fix_drone_script.py", *src)
        tool("fix_drone_bullet.py", *src)
        tool("fix_drone_health.py", *src)    # health, so it can be shot down
        tool("fix_drone_fx.py", *src)        # an explosion where it is shot down
        if drone_model:                       # the CubeSat look; DroneFix.dll fires from its gun
            tool("fix_drone_model.py", *src)
    # UMBRAL VEIL (smoke tac mod): registered, own script, fifth controller branch.
    if smoke:
        point = point and buff and "--mailbox" not in veil
        tool("fix_smoke.py", "--base", STAGE, *src, *veil, *(("--with-buff",) if buff else ()),
             *(("--with-point",) if point else ()),
             *(("--point-sound-preview",) if point and point_sound_preview else ()),
             *(("--point-event", point_event) if point and point_event else ()))
        if buff:                              # OVERCHARGE: Repair Matrix in purple, sixth tac mod
            tool("fix_buff.py", "--base", STAGE, *src,
                 *(("--dr", str(buff_dr)) if buff_dr is not None else ()),
                 *(("--charge", str(buff_charge)) if buff_charge is not None else ()),
                 *(("--fx-test",) if buff_fx_test else ()), *(() if buff_rez else ("--no-rez",)),
                 *(("--purple-fx",) if buff_purple_fx else ()))
        if point:                             # POINT: a stun field where its wall lands, seventh tac mod
            tool("fix_point.py", "--base", STAGE, *src)
        if veil_sound:                        # its smoke sound, in the unused 14 s sound slot
            tool("veil_sound.py", *src)       # (and the announcer callouts' audio, fix_vo.py)
            tool("fix_vo.py", *src)           # the announcer's listeners for those callouts
    # MEDIGUN: a COMET-looking gun with Repair Matrix's beam (its own heal bubble and script;
    # PowerBoost.dll drives it). After fix_buff: stacks on its global level tables.
    # CONFETTI / BUBBLE / MONEY GUN: Pulsar party guns. UNFINISHED and left out of the build
    # (PARTY_GUNS False): no gear entries, no confetti, the Pulsar script stays stock.
    # (PowerBoost.dll's side is behind ECHOCOMBAT_PARTY_GUNS.)
    if PARTY_GUNS:
        tool("fix_party_guns.py", "--base", STAGE, *src)
        tool("fix_party_fx.py", *src, "--mailbox", hex(points_mailbox))
    if medigun:
        tool("fix_medigun.py", "--base", STAGE, *src)
    # TRANSLOCATOR: the stun field's burst and a sound when the player teleports (its sound
    # event is added to the sound bank by veil_sound.py above).
    tool("fix_loc_fx.py", "--src", SOURCE, "--out", STAGE)
    # Gear icons: a texture of our own for the new gear (test colours for now), used by
    # the gear table / HUD canvases.
    tool("gear_icons.py", "--src", SOURCE, "--out", STAGE)
    tool("fix_dot_stick.py", *src)
    tool("fix_dot_constraints.py", *src)
    tool("fix_dot_dampener.py", *src, "--damping", str(damping))
    # fix_dot_frisbee.py is deliberately not run: with the frisbee component the
    # DOT glides on instead of slowing to a stop like the arc mine. Instead the
    # shared script skips enabling it for the DOT, as it already does for the arc.
    tool("fix_shared_frisbee.py", *src)
    tool("fix_dot_script.py", *src)
    tool("fix_dot_field.py", *src)            # after the dampener and fix_dot_script: builds on their output
    tool("fix_dot_trigger.py", *src)          # after fix_drone_script: stacks on its table
    # STARBURST: its script's divide-by-zero log, written every frame while the gun is out.
    tool("fix_starburst_div.py", *src)
    # Private Combat matches: the podium terminal's RULES button is pressable (it reads Arena).
    tool("fix_rules_terminal.py", *src)
    # ... and its starting scores become each team's capture-point points at round start,
    # passed through spare bytes of echovr.exe (the RULES mailbox, RULES_MAILBOX_BELOW_VEIL).
    tool("fix_capture_points.py", *src, "--mailbox", hex(points_mailbox))
    # ... and POINT RATE: a multiplier on how fast a held point's points rise (mailbox +2Dh)
    tool("fix_point_rate.py", *src, "--mailbox", hex(points_mailbox))
    # ... and a second RULES page (LOADOUTS) behind RESTART, which reads NEXT there.
    tool("fix_rules_pages.py", *src, "--mailbox", hex(points_mailbox))
    # LOADOUTS changes the equipment station's columns while the match runs: its unused grid
    # cells go off the canvas (cell counts from VeilNet.dll in the same mailbox)
    tool("fix_station_cells.py", *src, "--mailbox", hex(points_mailbox))
    # after fix_station_cells.py, whose cave it replaces: short last rows centred, the guns' grid lowered
    tool("fix_station_layout.py", os.path.join(STAGE, SCRIPTS_TYPE, STATION_SCRIPT))
    # PAUSE: the orbs read pre_match while paused, and say whether the match is live
    tool("fix_orb_pause.py", *src, "--mailbox", hex(points_mailbox))
    # ... and Combat's clocks (6fa8: game_timer, countdown_timer, lobbylock_timer) stand still while paused
    tool("fix_clock_pause.py", *src, "--mailbox", hex(points_mailbox))
    # TEAM READY with more than one player: the ready handlers set the team flag instead of flipping it
    tool("fix_team_ready.py", *src)
    # ... and a synced rules-settings actor in the Combat levels, for the paged RULES screen.
    if RULES_SETTINGS_ACTOR:
        tool("fix_rules_netsettings.py", *src, *(a for lvl in RULES_LEVELS for a in ("--level", lvl)))
    # The post-match terminal: three map buttons (the other maps; copies of REMATCH) beside LOBBY / REMATCH.
    # After every other level-table fix: it appends rows to the staged tables.
    tool("fix_map_terminal.py", *src, *(a for lvl in MAP_TERMINAL_LEVELS for a in ("--level", lvl)))
    # last: every value in config/mp_weapon_settings.json into the packed settings
    tool("apply_config.py", "--base", STAGE, "--out", STAGE)
    # Particle effect preview: each stun mine shows the next effect (for UMBRAL VEIL's smoke).
    if fx_preview:
        tool("fx_preview.py", *src, "--start", str(fx_preview))


#: payload maps' settings JSONs (balance; spawn_timers = the orb timers): Fission, Gauss
PAYLOAD_MAP_SETTINGS = ("e885fd337739bea3", "158ef86fd84ef3dd")


def zero_orb_timers(extract: str):
    """TEST ONLY (--zero-orb-timers): every spawn_timers value of the payload maps' settings
    staged as 0 (same length: "10.0" -> "0.00"), so players spawn at once."""
    import re
    for h in PAYLOAD_MAP_SETTINGS:
        b = open(os.path.join(extract, JSON_TYPE, h), "rb").read()
        i = b.find(b'"spawn_timers"')
        j = b.find(b"}", i)
        if i < 0 or j < 0:
            sys.exit(f"{h}: no spawn_timers")
        seg = re.sub(rb'(_time":)(\d+\.\d+)', lambda m: m.group(1) + b"0." + b"0" * (len(m.group(2)) - 2), b[i:j])
        os.makedirs(os.path.join(STAGE, JSON_TYPE), exist_ok=True)
        open(os.path.join(STAGE, JSON_TYPE, h), "wb").write(b[:i] + seg + b[j:])
        print(f"   {h}: orb timers 0 (test): {seg.decode()}")


def evrtool():
    newest = max(os.path.getmtime(os.path.join(EVRTOOL_DIR, f))
                 for f in os.listdir(EVRTOOL_DIR) if f.endswith((".go", ".mod", ".sum")))
    if not os.path.exists(EVRTOOL) or newest > os.path.getmtime(EVRTOOL):
        print("building evrtool.exe")
        run(["go", "build", "-o", EVRTOOL, "."], cwd=EVRTOOL_DIR)
    return EVRTOOL


def echo_running() -> bool:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq echovr.exe"],
                         capture_output=True, text=True).stdout
    return "echovr.exe" in out.lower()


def repack(install: str):
    data = os.path.join(install, DATA_DIR)
    if not os.path.exists(os.path.join(data, "manifests", PACKAGE)):
        sys.exit(f"no manifest under {data}")
    print(f"\n== repacking {install}")
    run([evrtool(), "repack", data, STAGE])
    for script in (DOT_TRIGGER_SCRIPT,) + tuple(s for s in (SMOKE_SCRIPT, BUFF_SCRIPT, POINT_SCRIPT) if os.path.exists(
            os.path.join(STAGE, "991421b41de58370", s))):
        out = subprocess.run([evrtool(), "findlive", data, script], capture_output=True, text=True).stdout
        for t in ("6eace9f64204fd0", "991421b41de58370"):     # DLL + CScriptResource
            if f"{t}/{script}" not in out:
                sys.exit(f"script {script} ({t}) missing from {install}'s manifest after repack")
    print("   new scripts present: DOT trigger, smoke, buff, point")
    for lvl in RULES_LEVELS if RULES_SETTINGS_ACTOR else ():   # the rules settings actor's new resource
        out = subprocess.run([evrtool(), "findlive", data, lvl], capture_output=True, text=True).stdout
        if f"{RULES_NETUI_TYPE}/{lvl}" not in out:
            sys.exit(f"{RULES_NETUI_TYPE}/{lvl} missing from {install}'s manifest after repack")
    if RULES_SETTINGS_ACTOR:
        print("   rules settings resource present")
    staged_bank = os.path.join(STAGE, SOUND_BANK_TYPE, VEIL_BANK)
    if os.path.exists(staged_bank):
        want = os.path.getsize(staged_bank)
        out = subprocess.run([evrtool(), "findlive", data, VEIL_BANK], capture_output=True, text=True).stdout
        sizes = [int(line.split()[1]) for line in out.splitlines() if SOUND_BANK_TYPE in line]
        if want not in sizes:
            sys.exit(f"sound bank {VEIL_BANK} in {install}'s manifest is {sizes}, not the patched {want} bytes")
        print(f"   UMBRAL VEIL sound bank present ({want} bytes)")
        # Read it back through the live manifest, as the game does: the size in
        # the manifest is not proof the package holds the patched bytes.
        check = os.path.join(ROOT, "build", "readback")
        shutil.rmtree(check, ignore_errors=True)
        os.makedirs(check)
        lst = os.path.join(check, "list.txt")
        open(lst, "w").write(f"{SOUND_BANK_TYPE}/{VEIL_BANK}\n")
        subprocess.run([evrtool(), "getlive", data, lst, check], capture_output=True, text=True)
        got_path = os.path.join(check, f"{int(SOUND_BANK_TYPE, 16):016x}", f"{int(VEIL_BANK, 16):016x}")
        got = open(got_path, "rb").read() if os.path.exists(got_path) else b""
        staged = open(staged_bank, "rb").read()
        stock = open(os.path.join(SOURCE, SOUND_BANK_TYPE, VEIL_BANK), "rb").read()
        if got == staged:
            print("   read back from the package: the patched bank")
        elif got[:len(stock)] == stock:
            print("   WARNING: the package returns the ORIGINAL bank under the new size: the repack "
                  "updated the size but not the data")
        else:
            print(f"   WARNING: the package returns {len(got)} bytes that match neither the patched "
                  f"nor the original bank")


def wwise_caches(install: str) -> list[str]:
    """Folders the game writes sound banks out to (`%s/_temp/wwise/`): under the
    install, and under any rad/echo folder in %LOCALAPPDATA% or %TEMP%."""
    roots = [install]
    for env in ("LOCALAPPDATA", "TEMP", "APPDATA"):
        base = os.environ.get(env)
        if base and os.path.isdir(base):
            roots += [os.path.join(base, d) for d in os.listdir(base)
                      if any(k in d.lower() for k in ("rad", "echo", "r14"))]
    found = []
    for root in roots:
        top = root.rstrip(os.sep).count(os.sep)
        for path, dirs, _ in os.walk(root):
            if path.count(os.sep) - top >= 6:
                dirs[:] = []
            if os.path.basename(path).lower() == "wwise" and \
                    os.path.basename(os.path.dirname(path)).lower() == "_temp":
                found.append(path)
                dirs[:] = []
    return found


def clear_wwise_cache(install: str):
    """A sound bank cached on disk from before the repack would be played instead
    of the patched one (UMBRAL VEIL's sound), so the cache is emptied; the game
    writes it again."""
    caches = wwise_caches(install)
    for cache in caches:
        shutil.rmtree(cache, ignore_errors=True)
        print(f"   cleared sound bank cache {cache}")
    if not caches:
        print("   no _temp/wwise sound bank cache found")


def evr(args: list, package: str = PACKAGE, **kw) -> subprocess.CompletedProcess:
    env = dict(os.environ, EVR_PKG=package)
    return subprocess.run([evrtool(), *args], env=env, capture_output=True, text=True, **kw)


def patch_side_package(install: str):
    """If the side package carries its own copy of UMBRAL VEIL's sound bank, the
    game plays that one (the original audio), so it gets the patched bank too."""
    data = os.path.join(install, DATA_DIR)
    staged_bank = os.path.join(STAGE, SOUND_BANK_TYPE, VEIL_BANK)
    if not (os.path.exists(staged_bank) and os.path.exists(os.path.join(data, "manifests", SIDE_PACKAGE))):
        return
    listing = evr(["list", data, SOUND_BANK_TYPE], SIDE_PACKAGE).stdout.split()
    print(f"   side package {SIDE_PACKAGE}: {len(listing)} sound bank(s)")
    found = evr(["findlive", data, VEIL_BANK], SIDE_PACKAGE).stdout
    if SOUND_BANK_TYPE not in found:
        print(f"   side package has no copy of the UMBRAL VEIL bank")
        return
    print(f"   side package HAS its own copy of the UMBRAL VEIL bank ({found.strip()}): patching it too")
    side = os.path.join(ROOT, "build", "stage_side")
    shutil.rmtree(side, ignore_errors=True)
    os.makedirs(os.path.join(side, SOUND_BANK_TYPE))
    shutil.copy2(staged_bank, os.path.join(side, SOUND_BANK_TYPE, VEIL_BANK))
    r = evr(["repack", data, side], SIDE_PACKAGE)
    print("   " + r.stdout.strip().replace("\n", "\n   "))
    if r.returncode:
        sys.exit(f"repack of {SIDE_PACKAGE} failed: {r.stderr}")
    check = os.path.join(ROOT, "build", "readback_side")
    shutil.rmtree(check, ignore_errors=True)
    os.makedirs(check)
    lst = os.path.join(check, "list.txt")
    open(lst, "w").write(f"{SOUND_BANK_TYPE}/{VEIL_BANK}\n")
    evr(["getlive", data, lst, check], SIDE_PACKAGE)
    got = os.path.join(check, f"{int(SOUND_BANK_TYPE, 16):016x}", f"{int(VEIL_BANK, 16):016x}")
    ok = os.path.exists(got) and open(got, "rb").read() == open(staged_bank, "rb").read()
    print("   side package read back: " + ("the patched bank" if ok else "NOT the patched bank"))


#: (build script, the DLL it writes to out/, where it goes under bin/win10)
DLLS = [("build_powerboost.bat", "PowerBoost.dll", os.path.join("plugins", "PowerBoost.dll")),
        ("build_dronefix.bat", "DroneFix.dll", os.path.join("plugins", "DroneFix.dll")),
        ("build_veilnet.bat", "VeilNet.dll", os.path.join("plugins", "VeilNet.dll")),
        ("build_combatbots.bat", "CombatBots.dll", os.path.join("plugins", "CombatBots.dll")),
        ("build_loader.bat", "dbgcore.dll", "dbgcore.dll")]


def build_dlls():
    """Build the plugins and the plugin loader with MSVC (the build_*.bat scripts).
    A DLL that fails to build falls back to the committed copy in out/."""
    print("\n== building DLLs")
    for bat, dll, _ in DLLS:
        r = subprocess.run(["cmd", "/c", os.path.join(ROOT, bat)], cwd=ROOT, capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip()
        if r.returncode:
            print(f"   {bat} FAILED ({r.returncode}); using the previous out/{dll}\n      "
                  + out.replace("\n", "\n      "))
        else:
            print(f"   built out/{dll}")
        if not os.path.exists(os.path.join(ROOT, "out", dll)):
            sys.exit(f"out/{dll} missing and could not be built")


def is_plugin_loader(data: bytes) -> bool:
    return b"plugins\0" in data and b"LoadLibrary" in data


def install_dlls(install: str):
    """PowerBoost.dll, DroneFix.dll and VeilNet.dll into bin/win10/plugins/, and the plugin loader as
    bin/win10/dbgcore.dll (echovr.exe loads it at startup; it loads plugins/). A
    dbgcore.dll from another mod is moved into plugins/ so it still loads; an older
    plugin loader is replaced (kept as dbgcore.dll.bak) so nothing loads twice."""
    bin_dir = os.path.join(install, "bin", "win10")
    plugins = os.path.join(bin_dir, "plugins")
    os.makedirs(plugins, exist_ok=True)
    for _, dll, dest in DLLS:
        src = open(os.path.join(ROOT, "out", dll), "rb").read()
        dst = os.path.join(bin_dir, dest)
        if dll == "dbgcore.dll" and os.path.exists(dst):
            old = open(dst, "rb").read()
            if old != src:
                if is_plugin_loader(old):
                    shutil.copy2(dst, dst + ".bak")
                    print(f"   replacing an older plugin loader (kept as {dst}.bak)")
                else:
                    moved = os.path.join(plugins, "dbgcore.dll")
                    if os.path.exists(moved) and open(moved, "rb").read() != old:
                        moved = os.path.join(plugins, "dbgcore_previous.dll")
                    shutil.copy2(dst, moved)
                    print(f"   moved the existing dbgcore.dll to {moved} so the loader still loads it")
        open(dst, "wb").write(src)
        if open(dst, "rb").read() != src:
            sys.exit(f"{dst} did not keep what was written (antivirus? Echo running?)")
        print(f"   wrote {dst}")
    # PowerBoost.ini from config/mp_weapon_settings.json (OVERCHARGE's plugin-side values)
    from echocombat_config import powerboost_ini
    ini = os.path.join(plugins, "PowerBoost.ini")
    with open(ini, "w", encoding="ascii", newline="\r\n") as fh:
        fh.write(powerboost_ini())
    print(f"   wrote {ini}")
    # CombatBots' per-map war room orbs and routes (tools/record_nav.py)
    nav_dir = os.path.join(ROOT, "data", "nav")
    for name in sorted(os.listdir(nav_dir)) if os.path.isdir(nav_dir) else []:
        if name.endswith(".json"):
            dst = os.path.join(plugins, f"CombatBots_{name}")
            shutil.copy2(os.path.join(nav_dir, name), dst)
            print(f"   wrote {dst}")


def install_rules_settings(install: str):
    """The Combat rules settings file, where the engine reads a level's R15NetUISettings
    file from: sourcedb/rad15/json/r14/config/uisettings/<name>.json."""
    folder = os.path.join(install, "sourcedb", "rad15", "json", "r14", "config", "uisettings")
    os.makedirs(folder, exist_ok=True)
    dst = os.path.join(folder, RULES_SETTINGS)
    shutil.copy2(os.path.join(ROOT, "config", RULES_SETTINGS), dst)
    print(f"   wrote {dst}")

def install_script_dlls(install: str):
    """Echo loads script code from bin/win10/scripts/<hash>.dll, not from the package,
    so every staged script (the new DOT trigger script, the sound-patched DOT script)
    is written there too. An original DLL is kept once as <hash>.dll.orig.
    The detonator's DLL on disk is checked against its packaged asset first, to be
    sure the two hold the same image."""
    folder = os.path.join(install, "bin", "win10", "scripts")
    os.makedirs(folder, exist_ok=True)
    det = open(os.path.join(SOURCE, SCRIPTS_TYPE, DET_SCRIPT), "rb").read()
    det_dll = os.path.join(folder, f"{DET_SCRIPT}.dll")
    if os.path.exists(det_dll) and open(det_dll, "rb").read() != det[det.find(b"MZ"):]:
        print(f"   warning: {det_dll} differs from the packaged detonator script")
    staged = set(os.listdir(os.path.join(STAGE, SCRIPTS_TYPE)))
    # A script patched by an earlier deploy but not this one goes back to stock.
    for orig in sorted(f for f in os.listdir(folder) if f.endswith(".dll.orig")):
        name = orig[:-len(".dll.orig")]
        if name not in staged:
            shutil.copy2(os.path.join(folder, orig), os.path.join(folder, f"{name}.dll"))
            print(f"   restored {name}.dll from its .orig")
    for name in sorted(staged):
        asset = open(os.path.join(STAGE, SCRIPTS_TYPE, name), "rb").read()
        dest = os.path.join(folder, f"{name}.dll")
        if os.path.exists(dest) and not os.path.exists(dest + ".orig") and name != DOT_TRIGGER_SCRIPT:
            shutil.copy2(dest, dest + ".orig")
        open(dest, "wb").write(asset[asset.find(b"MZ"):])
        print(f"   wrote {dest}")


def launch(install: str, args: str, label: str):
    exe = os.path.join(install, EXE)
    print(f"launching {label}: {exe} {args}")
    subprocess.Popen([exe, *shlex.split(args, posix=False)], cwd=os.path.dirname(exe),
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


def main(argv) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--gunpatch", default=GUNPATCH, help="extracted combat gun patch folder")
    ap.add_argument("--extract", default=EXTRACT)
    ap.add_argument("--server-install", default=SERVER_INSTALL)
    ap.add_argument("--client-install", default=CLIENT_INSTALL)
    # stick_to_geo stops the field on its first contact after release, which is
    # the thrower's own hand, so the trigger preset leaves it off.
    ap.add_argument("--preset", default="trigger-nostick", help="fix_dot.py activation preset")
    ap.add_argument("--dot-damping", type=float, default=25.0,
                    help="how fast a thrown DOT slows down (higher = stops sooner); 25 = arc mine")
    ap.add_argument("--no-smoke", action="store_true",
                    help="leave UMBRAL VEIL out (stock tac mod controller), e.g. to A/B a tac mod")
    # UMBRAL VEIL's particle load is clouds x emission x life (7 x 8 x 8 cost ~45 fps);
    # fewer, bigger, more opaque puffs keep the cover at about 1/7 of the particles.
    ap.add_argument("--veil-count", default=None, help="UMBRAL VEIL smoke clouds per use")
    ap.add_argument("--veil-scale", default=None, help="UMBRAL VEIL cloud size (detonator's is about 2)")
    ap.add_argument("--veil-life", default=None, help="UMBRAL VEIL smoke lifetime, x the detonator's")
    ap.add_argument("--veil-spread", default=None, help="UMBRAL VEIL metres between clouds")
    ap.add_argument("--veil-emission", default=None, help="UMBRAL VEIL particles per cloud, x the detonator's")
    ap.add_argument("--veil-puff", default=None, help="UMBRAL VEIL size of each smoke puff")
    ap.add_argument("--veil-alpha", default=None, help="UMBRAL VEIL opacity multiplier")
    ap.add_argument("--veil-shade", default=None, help="UMBRAL VEIL colour multiplier (lower = darker)")
    ap.add_argument("--fx-preview", type=int, default=0, metavar="N",
                    help="stun mines show particle effects N, N+1, ... one per mine (see fx_preview.py --list)")
    ap.add_argument("--veil-anchor-sound", action="store_true",
                    help="EXPERIMENTAL, not working yet: UMBRAL VEIL's sound from an invisible smoke wall left "
                         "where it went off (walls run their start-up nodes when the pool is made, not when "
                         "placed, so the sound came ~20 s late, from the player). Default: on the player")
    ap.add_argument("--veil-stock-sound", action="store_true",
                    help="UMBRAL VEIL plays the slot's original audio (to tell a silent event from silent audio)")
    ap.add_argument("--no-buff", action="store_true", help="leave POWER BOOST out (and POINT, whose branch follows it)")
    ap.add_argument("--no-point", action="store_true", help="leave POINT out")
    ap.add_argument("--point-event", help="POINT plays this sound event instead (a number), e.g. the translocator's 2819690668 to test POINT's sound path")
    ap.add_argument("--point-sound-preview", action="store_true",
                    help="each POINT use plays the next sound: 1st the stun field's (a check), then the arc mine's 9, to pick POINT's")
    ap.add_argument("--buff-dr", type=float, default=None,
                    help="OVERCHARGE damage reduction (0.09 = 9%% less damage taken); default: config/mp_weapon_settings.json")
    ap.add_argument("--buff-charge", type=float, default=None,
                    help="OVERCHARGE recharge time in seconds; default: config/mp_weapon_settings.json")
    ap.add_argument("--no-buff-rez", action="store_true",
                    help="POWER BOOST without cheat death for linked teammates")
    ap.add_argument("--no-buff-purple-fx", action="store_true",
                    help="OVERCHARGE shows Repair Matrix's stock look instead of its own purple one (fix_buff --purple-fx)")
    ap.add_argument("--buff-fx-test", action="store_true",
                    help="test: POWER BOOST's beam shows the stun field effect instead (is the beam copy used?)")
    ap.add_argument("--no-drone", action="store_true", help="leave the drone fixes out")
    ap.add_argument("--no-medigun", action="store_true", help="leave the MEDIGUN out")
    ap.add_argument("--no-drone-model", action="store_true",
                    help="keep the drone's stock look instead of fix_drone_model.py's CubeSat")
    ap.add_argument("--no-build", action="store_true",
                    help="do not build the DLLs with MSVC; install the ones already built in out/")
    ap.add_argument("--headless", type=int, default=HEADLESS_COUNT)
    ap.add_argument("--headless-args", default=HEADLESS_ARGS)
    ap.add_argument("--bots", type=int, metavar="N",
                    help="EchoRelay game servers: add N AI bots (any team, up to 16) to each session once it's "
                         "in game (adds -noovr -bots N to their command line)")
    ap.add_argument("--client-args", default=CLIENT_ARGS)
    ap.add_argument("--kill", action="store_true", help="close running echovr.exe first")
    ap.add_argument("--no-launch", action="store_true")
    ap.add_argument("--zero-orb-timers", action="store_true",
                    help="TEST: Fission / Gauss orb (spawn) timers all 0")
    ap.add_argument("--launch-only", action="store_true")
    args = ap.parse_args(argv[1:])
    missing = [f"--{k.replace('_', '-')}" for k in ("server_install", "client_install") if not getattr(args, k)]
    if missing:
        sys.exit(f"no Echo VR install given ({', '.join(missing)}): copy local.example.json to "
                 "local.json and set server_install / client_install, or pass them on the command line")

    if not args.launch_only:
        if echo_running():
            if not args.kill:
                sys.exit("echovr.exe is running; close it or pass --kill")
            subprocess.run(["taskkill", "/IM", "echovr.exe", "/F"])
            time.sleep(3)
        if not args.no_build:
            build_dlls()
        stage(args.gunpatch, args.extract, args.preset, not args.no_drone, args.dot_damping,
              not args.no_smoke, tuple(a for flag, v in (
                  ("--count", args.veil_count), ("--scale", args.veil_scale), ("--life", args.veil_life),
                  ("--spread", args.veil_spread), ("--emission", args.veil_emission),
                  ("--particle-scale", args.veil_puff), ("--alpha", args.veil_alpha),
                  ("--shade", args.veil_shade)) if v is not None for a in (flag, v))  # default: the config
              + (() if not args.veil_anchor_sound else
                 ("--mailbox", veil_mailbox((args.server_install, args.client_install)))), args.fx_preview,
              not args.veil_stock_sound, not args.no_buff, args.buff_dr, args.buff_charge, args.buff_fx_test,
              not args.no_buff_rez, not args.no_point, args.point_sound_preview, args.point_event,
              not args.no_buff_purple_fx, not args.no_drone_model, not args.no_medigun,
              int(veil_mailbox((args.server_install, args.client_install)), 0) - RULES_MAILBOX_BELOW_VEIL)
        if args.zero_orb_timers:
            zero_orb_timers(args.extract)
        for install in (args.server_install, args.client_install):
            repack(install)
            patch_side_package(install)
            install_script_dlls(install)
            if RULES_SETTINGS_ACTOR:
                install_rules_settings(install)
            clear_wwise_cache(install)
            install_dlls(install)

    if args.no_launch:
        return 0
    print()
    headless_args = args.headless_args
    if args.bots:
        headless_args += ("" if "-noovr" in headless_args.split() else " -noovr") + f" -bots {args.bots}"
    for i in range(args.headless):
        # each server its own session API port (they all default to 6719, so only the
        # first got one): CombatBots.dll reads the bots' world from it
        extra = "" if "-httpport" in headless_args else f" -httpport {6730 + i}"
        launch(args.server_install, headless_args + extra, f"headless {i + 1}")
        time.sleep(5)
    time.sleep(5)
    launch(args.client_install, args.client_args, "VR client")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
