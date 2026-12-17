"""What each clay firearm_target is, shared by the Firearms and Clayshooting pages.

A new clay target has to be added here: to the round type it uses and to a
discipline. Whether it is shot without live ammunition (VR, simulator) is not listed
here; that is firearm_target.simulated.
"""

# Which table holds an end's shot-by-shot record. Any target not listed keeps its
# shots in firearm_shot.
TRAP_TARGET_IDS = {16, 18, 19, 25, 26, 34}           # trap_round -> trap_shot
DOUBLE_TRAP_TARGET_IDS = {22, 32}                    # double_trap_round -> double_trap_shot
SKEET_TARGET_IDS = {21, 23, 24, 27, 28, 30, 31, 33}  # skeet_round -> skeet_shot

# Clay discipline -> firearm_target ids. Each firearm_end on one of these targets is one round.
DISCIPLINE_TARGETS = [
    ("ATA Trap", [16, 18, 26]),
    ("International Trap", [19, 25]),
    ("NSSA Skeet", [21, 28]),
    ("International Skeet", [23, 24, 27]),
    ("ATA Trap Doubles", [22]),
    ("ATA Trap (VR)", [34]),
    ("NSSA Skeet (VR)", [31]),
    ("International Skeet (VR)", [30]),
    ("ATA Trap Doubles (VR)", [32]),
    ("International Skeet (simulator)", [33]),
]
