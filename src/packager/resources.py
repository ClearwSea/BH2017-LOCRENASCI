"""Extract and adapt client resources; retain supplied baseline artwork exactly."""
import hashlib
from pathlib import Path
import shutil
import struct
import zipfile
from .core import ROOT, BuildError, read_json, write_json, safe_relative
from .splice import apply

# 2.4 -> 1.9 structural translation for Equip_EX3_GarlandOfFire (Chacha 2-piece set):
# translates ModifySelfParameterByPropertyMixin tag 128->120, ConfigAbilityModifier 30->29,
# SpawnPropObject 26->24, DamageByAttackValue, etc. (966 -> 946 bytes).
_GARLAND_OF_FIRE_EDITS = (
    (8, 10, b'x'), (26, 28, b'x'), (44, 46, b'x'), (62, 64, b'x'), (190, 191, b''),
    (165, 168, b'\xdc\x00\x1d'), (226, 227, b'\x10'), (238, 239, b''), (213, 216, b'\xdc\x00\x1d'),
    (279, 280, b''), (282, 283, b'\r'), (291, 292, b'#'), (295, 296, b','), (303, 304, b','),
    (311, 312, b','), (321, 322, b'\r'), (330, 331, b'0'), (334, 335, b'#'), (338, 339, b','),
    (346, 347, b','), (354, 355, b','), (261, 264, b'\xdc\x00\x1d'), (407, 408, b''),
    (384, 387, b'\xdc\x00\x1d'), (455, 456, b''), (459, 461, b'{'), (476, 477, b''),
    (477, 478, b''), (461, 464, b'\xdc\x00\x18'), (496, 497, b'\r'), (430, 433, b'\xdc\x00\x1d'),
    (551, 552, b''), (555, 557, b'{'), (572, 573, b''), (573, 574, b''),
    (557, 560, b'\xdc\x00\x18'), (526, 529, b'\xdc\x00\x1d'), (636, 637, b''), (639, 640, b'Y'),
    (651, 652, b'-'), (656, 657, b''), (652, 655, b'\xdc\x00\x18'), (702, 703, b'8'),
    (730, 731, b'Y'), (740, 741, b'\r'), (764, 765, b';'), (611, 614, b'\xdc\x00\x1d'),
    (841, 842, b''), (849, 850, b'-'), (854, 855, b''), (850, 853, b'\xdc\x00\x18'),
    (792, 795, b'\xdc\x00\x1d'), (901, 902, b'\r'), (912, 913, b'\r'),
)

# 2.4 -> 1.9 structural translation for Equip_EX6_HomBlewHimself (Homu 2-piece set):
# translates ConfigAbilityModifier 30->29, SpawnPropObject 26->24, DamageByAttackValue 25->24,
# tag 0x28 first field [None, key, None]->key, and polymorphic tags 0x6e->0x68, 0x0e->0x0d,
# 0x36->0x34, 0x2c->0x28, 0x62->0x59, 0x3e->0x38 (385 -> 375 bytes).
_HOM_BLEW_HIMSELF_EDITS = (
    (39, 42, b'\xdc\x00\x1d'), (52, 53, b'h'), (58, 59, b'\r'), (70, 71, b''),
    (99, 102, b'\xdc\x00\x1d'), (120, 121, b''), (128, 133, b'{\xdc\x00\x18'),
    (155, 156, b''), (156, 157, b''), (163, 164, b'4'), (180, 181, b'('),
    (182, 184, b''), (187, 188, b''), (192, 193, b'4'),
    (228, 231, b'\xdc\x00\x1d'), (249, 250, b''),
    (257, 258, b'Y'), (269, 270, b'8'), (291, 295, b'-\xdc\x00\x18'),
    (305, 306, b''), (367, 368, b'\r'),
)

_BAKED_ABILITY_PATCHES = (
    ('Equip_EX3_GarlandOfFire', 966, _GARLAND_OF_FIRE_EDITS),
    ('Equip_EX6_HomBlewHimself', 385, _HOM_BLEW_HIMSELF_EDITS),
)


def _patch_baked_abilities(raw_bytes, stringmap_bytes):
    """Patch known 2.4-schema abilities to 1.9 schema inside bakedabilitydata."""
    strings = stringmap_bytes.decode('utf-8', 'replace').split('\x1f')
    patches = {(strings.index(name), None): (name, expected_len, edits)
               for name, expected_len, edits in _BAKED_ABILITY_PATCHES}
    h0, h1 = struct.unpack_from('<II', raw_bytes, 0)
    pos = 8
    ne = struct.unpack_from('<I', raw_bytes, pos)[0]
    pos += 4
    entries = [struct.unpack_from('<II', raw_bytes, pos + i * 8) for i in range(ne)]
    pos += ne * 8
    no = struct.unpack_from('<I', raw_bytes, pos)[0]
    pos += 4
    overrides = [struct.unpack_from('<III', raw_bytes, pos + i * 12) for i in range(no)]
    pos += no * 12
    dlen = struct.unpack_from('<I', raw_bytes, pos)[0]
    pos += 4
    if pos + dlen != len(raw_bytes):
        raise BuildError('bakedabilitydata container length mismatch')
    data = raw_bytes[pos:]
    refs = {o: (k, None) for k, o in entries}
    refs.update({o: (k, v) for k, v, o in overrides})
    offs = sorted(refs)
    spans = {refs[o]: (o, offs[i + 1] if i + 1 < len(offs) else dlen) for i, o in enumerate(offs)}
    out, new_offs = bytearray(), {}
    for o in offs:
        ident = refs[o]
        left, right = spans[ident]
        chunk = data[left:right]
        if ident in patches:
            name, expected_len, edits = patches[ident]
            if len(chunk) != expected_len:
                raise BuildError(f'Unexpected {name} span length')
            buf = bytearray(chunk)
            for start, end, rep in sorted(edits, key=lambda x: (x[0], x[1]), reverse=True):
                buf[start:end] = rep
            chunk = bytes(buf)
        new_offs[o] = len(out)
        out.extend(chunk)
    res = bytearray(struct.pack('<III', h0, h1, ne))
    for k, o in entries:
        res.extend(struct.pack('<II', k, new_offs[o]))
    res.extend(struct.pack('<I', no))
    for k, v, o in overrides:
        res.extend(struct.pack('<III', k, v, new_offs[o]))
    res.extend(struct.pack('<I', len(out)))
    res.extend(out)
    return bytes(res)


def restore_fixed_fire_damage(payload, stringmap):
    from .material_training import adapt_ability_data

    # Skill 1601 supplies points of fire damage to a native DynamicFloat.
    # Move the parameter from ModifyDamageMixin.FireDamagePercentage to FireDamage.
    return adapt_ability_data(payload, stringmap, {
        'Himeko_BZ_AttackBonusAddFireDamage': (
            'fbc71ed113aee8955168868ec3fc65b63d71f37c85da8d73bbae7e12518a027f',
            'c29589c639bf57e6204c5c42cf4db3e2303a8a84949e818f859c4310b4548562',
            ((21, 30, bytes.fromhex('93c3c0cd2b4bc0c0c0')),),
        ),
    })


def restore_stigmata_battle_abilities(baked_dir):
    """Project audited 2.4 stigmata abilities to the 1.9 battle schema."""
    from .material_training import adapt_ability_data

    target = baked_dir / 'bakedabilitydata'
    # Rebase union tags, remove empty later-only fields and unwrap fixed global
    # keys where 1.9 reads a string. Every retained typed value was verified.
    repaired = adapt_ability_data(target.read_bytes(), (baked_dir / 'stringmap.txt').read_bytes(), {
        # Move the fixed 1800 shield caps into Server19_MaxShieldValue, which
        # the V0.3.0 ARM overlay applies before initializing each shield.
        'Equip_EX_ShieldOnBeHit': (  # Skill 229
            '3c4fb4702767b19e9f9e8c5505a926f727146ab1b8158b75873a3194173694ef',
            'a9c49037c66fbd78c5099a5c49dfa3b22029e9bd82a8ea0b897c40516a839adc',
            ((7, 35, bytes.fromhex('84cd340102ca41200000cd49e802ca3e99999acd1c9302ca41700000cd579802ca44e10000')),
             (39, 42, b'\xdc\x00\x1d'), (62, 63, b''), (65, 66, b'\x0d'), (96, 99, b'\xdc\x00\x1d'),
             (114, 115, b'\x45'), (115, 118, b'\xdc\x00\x12'), (124, 132, b''), (137, 138, b'\x5f'),
             (163, 164, b'\x38'), (193, 194, b''), (196, 197, b'\x13'), (230, 233, b'\xdc\x00\x1d'),
             (248, 249, b''), (254, 255, b'\x0d'), (291, 292, b'\x0d'),),
        ),
        'Equip_EX_NewtonSecondLaw': (  # Skill 3002
            'c8c5104cd964c4c75c2c666be47328640d85f290d8c877e65348716407022f7c',
            '4e87d7f3ba2345f7d69e5d00b36f97475149a36de54d07c95112c28a6efcfb35',
            ((7, 35, bytes.fromhex('84cd3e1302ca3f800000cd49e802ca3e4ccccdcd340102ca40c00000cd579802ca44e10000')),
             (39, 42, b'\xdc\x00\x1d'), (57, 58, b''), (63, 64, b'\x0d'), (83, 84, b'\x0d'),
             (103, 104, b'\x0d'), (123, 124, b'\x5f'), (160, 163, b'\xdc\x00\x1d'), (202, 203, b''),
             (225, 228, b'\xdc\x00\x1d'), (243, 244, b'\x45'), (244, 247, b'\xdc\x00\x12'), (253, 261, b''),
             (266, 267, b'\x5f'), (292, 293, b'\x38'), (322, 323, b''), (325, 326, b'\x13'),
             (359, 362, b'\xdc\x00\x1d'), (384, 385, b''), (388, 389, b'\x0d'), (418, 419, b'\x0d'),),
        ),
        'Equip_EX9_ShieldOfSoul': (  # Skill 3143
            'a7cf05b7e6c4944190f2ed2751d5376d78033c5ceac6836a0be1de6c6241a6a6',
            '888d4198df8f6bd4c2c0b889238e7311c278aa4454c46f3046daba23c7c55a93',
            ((7, 35, bytes.fromhex('84cd3ad602ca3f800000cd49e802ca3e99999acd1c9302ca41700000cd579802ca44e10000')),
             (39, 42, b'\xdc\x00\x1d'), (66, 67, b''), (89, 92, b'\xdc\x00\x1d'), (102, 103, b'\x45'),
             (103, 106, b'\xdc\x00\x12'), (112, 120, b''), (125, 126, b'\x0d'), (151, 152, b'\x38'),
             (181, 182, b''), (184, 185, b'\x13'), (218, 221, b'\xdc\x00\x1d'), (241, 242, b''),
             (244, 245, b'\x5f'), (256, 257, b'\x0d'), (286, 287, b'\x0d'), (297, 298, b'\x0d'),),
        ),
        # Skill 127. Preserve CDModifier and its combat actions; omit the two
        # presentation-only CustomBuff3001 actions and the later UI ID.
        'Equip_Pt2_TimeChargeAttackUp': (
            '38feaf5e1a3f16e67b28d3f0e30ab2ec0556ef55f7f7f383ec2021c5bba4fb2b',
            'af3fcae1cdfaf260bc316e5cf519816b4597067f79bd0b96ea168e5c7c139dc3',
            ((39, 42, b'\xdc\x00\x1d'), (52, 53, b'\x6f'), (53, 56, b'\xdc\x00\x21'),
             (93, 94, b''), (94, 95, b''), (95, 96, b''), (96, 97, b''),
             (100, 101, b'\x38'), (122, 123, b'\x0d'), (133, 134, b'\x0d'),
             (158, 159, b''), (161, 162, b'\x13'), (195, 198, b'\xdc\x00\x1d'),
             (220, 221, b''), (224, 225, b'\x5f'), (254, 257, b'\xdc\x00\x1d'),
             (277, 280, b''), (280, 281, b'\x90'), (281, 289, b''),
             (289, 290, b'\x91'), (291, 292, b'\x0d'), (301, 309, b''),
             (329, 332, b'\xdc\x00\x1d'), (347, 348, b''), (350, 351, b'\x0d'),
             (381, 382, b'\x0d')),
        ),
        # 时雨绮罗（上）, skill 3066. Remove CustomBuffID and remap ApplyModifier.
        'Equip_EX4_AttackWithDamageByMaxHP': (
            '0ff068889a42292661930716df5353e822c52ab6214f3e2c636a47f1efe68ecd',
            'eea90a6e5f92a105b15b60046926ca69478cd61e22513b4dc2ab0eaa1f74b37b',
            ((21, 24, b'\xdc\x00\x1d'), (66, 67, b''), (89, 90, b'\x0d')),
        ),
        # 里纳尔多（下）, skill 3086. Remap critical-hit actions and predicates,
        # and remove the later modifier's empty CustomBuffID.
        'Equip_EX5_CriticalCauseHealHP': (
            '229548ca499a4dae9597539473eb8c8497b0c33630da13383c7c40355775eca3',
            '6328f9dd7266f804419d4addf759ebe2f6c1d319b95e13bcb3e281682bab686a',
            ((8, 9, b'\x3e'), (12, 13, b'\x59'), (24, 25, b'\x3d'),
             (44, 45, b'\x0d'), (59, 60, b'\x23'), (63, 64, b'\x2c'),
             (100, 103, b'\xdc\x00\x1d'), (123, 124, b'')),
        ),
        'Equip_Pt1_SPMaxRatioUpSmall': (  # Skill 19
            '5a14db0f9d5650f8e99316bdc5053b32e5df4a0d4e420a31f03afe15a23f2039',
            '1fe6ffa2e282d217dadf710e65f4f834e35617102b7ac349ef4fa205ce1f0bf0',
            ((21, 24, b'\xdc\x00\x1d'), (48, 49, b''), (71, 72, b'\x0d'),),
        ),
        'Equip_EX_HPRecoverUp': (  # Skill 3010
            '82e137fb2b4aad290e430f9c36e9e1d1f1bcbb4e023a165d9a0577626618573a',
            '7cc1c6e91b94b569b110406844f79de458c036da10cad4fd8b1546daa045b73d',
            ((30, 33, b'\xdc\x00\x1d'), (53, 54, b''), (61, 62, b'\x3d'), (96, 97, b'\x0d'),),
        ),
        'Equip_EX_HPRatioDefenceUp': (  # Skill 3012
            '1849987e3199afdbb3889dd9604fc713ba468cffd8fdbaaed8abbdc26147b317',
            'dbd0c29aeb088060374a4de69a3f528fbea49b8c9083fe82b569b506f15f7eac',
            ((8, 9, b'\x5e'), (45, 48, b'\xdc\x00\x1d'), (72, 73, b''), (75, 76, b'\x13'),),
        ),
        'Equip_EX3_SPRatioMoreSpeedUp': (  # Skill 3023
            'bbbe164122b9f973664db88bf7200820366903693356d8c7fb567f4b7bd016ce',
            '11648306836ddd24bc89f31b5c2d29d3c8050def457494bdaddbdb60f52af079',
            ((30, 33, b'\xdc\x00\x1d'), (43, 45, b'\xcc\xa4'), (64, 65, b''),
             (87, 90, b'\xdc\x00\x1d'), (114, 115, b''), (137, 138, b'\x0d'),),
        ),
        'Equip_EX3_AttackCastDamage': (  # Skill 3033
            '78b40258a99cf45d374838a56faf117c635f684d1ab088764c49b0595b40bf07',
            '11a10981855660977e9816775e42ba6499b3d36816964d4138db0c981b6f3692',
            ((39, 42, b'\xdc\x00\x1d'), (57, 58, b''), (64, 65, b'\x59'), (74, 75, b'\x2d'),
             (75, 78, b'\xdc\x00\x18'), (79, 80, b''), (119, 120, b'\x38'),
             (151, 152, b'\x0d'), (162, 163, b'\x5f'), (203, 206, b'\xdc\x00\x1d'),
             (226, 227, b''), (230, 231, b'\x0d'), (260, 261, b'\x0d'),),
        ),
        'Equip_EX11_FlamePuppet': (  # Skill 3164
            'a6c2885c9b57ac1c14cdf18bf3e9ac079632bac0fd67b2184aa2fd6886b581bc',
            '74c269154c30bd93c12b5f9276d22ae84bedb24373e545aafcd971671410a922',
            ((30, 33, b'\xdc\x00\x1d'), (43, 44, b'\x6f'), (44, 47, b'\xdc\x00\x21'),
             (79, 80, b''), (80, 81, b''), (81, 82, b''), (82, 83, b''), (89, 90, b'\x40'),
             (102, 103, b''), (109, 110, b'\x0d'), (140, 143, b'\xdc\x00\x1d'),
             (163, 164, b''), (186, 187, b'\x0d'),),
        ),
        'Equip_EX11_GuardPuppet': (  # Skill 3165
            '069bfddefe1fc1a33662ce77c30f5be584c67cbc6f12d1dded64deb8cd5f69a0',
            '81d79067bb2e12ecc147bf54ad903b628afce84fcc525802b7196e6f851c4ce3',
            ((8, 9, b'\x6f'), (9, 12, b'\xdc\x00\x21'), (44, 45, b''), (45, 46, b''),
             (46, 47, b''), (47, 48, b''), (91, 94, b'\xdc\x00\x1d'), (109, 110, b''),
             (116, 117, b'\x59'), (128, 129, b'\x07'), (138, 144, b'\xcd\x45\x7d'),
             (153, 154, b'\x0d'), (162, 163, b'\x34'), (179, 180, b'\x23'),
             (183, 184, b'\x2c'), (193, 194, b'\x0d'), (212, 213, b'\x23'),
             (216, 217, b'\x2c'), (242, 245, b'\xdc\x00\x1d'), (267, 268, b''),
             (290, 293, b'\xdc\x00\x1d'), (315, 316, b''), (338, 341, b'\xdc\x00\x1d'),
             (370, 371, b''), (373, 374, b'\x13'), (387, 388, b'\x0d'), (398, 399, b'\x28'),
             (400, 406, b'\xcd\x45\x7d'), (432, 433, b'\x0d'),),
        ),
        'Equip_EX11_InspirePuppet': (  # Skill 3166
            'f4efd6ab2527bd5280b7e4f62fcde9702d0d02d06d96dac147d220ace78eb261',
            '692324cd7ae49657a5585f706a49c7382f0c353802f9a53833631000afe6f970',
            ((8, 10, b'\xcc\xa2'), (18, 19, b'\x0d'), (27, 28, b'\x23'), (31, 32, b'\x2c'),
             (41, 42, b'\x0d'), (50, 51, b'\x23'), (54, 55, b'\x2c'),
             (97, 100, b'\xdc\x00\x1d'), (122, 123, b''), (145, 148, b'\xdc\x00\x1d'),
             (185, 186, b''), (188, 189, b'\x0d'), (219, 222, b'\xdc\x00\x1d'),
             (242, 243, b''), (245, 246, b'\x13'),),
        ),
        'Equip_EX5_CallinHomoKing': (  # Skill 4047
            '7789567677655669d0d9d6b92acfd446282abac3a44fb7b1bb1fa8e7689a96eb',
            '732fe5fb60de74d95caecd8cd8712163ede0794a9a347ff17395974656f257d7',
            ((39, 42, b'\xdc\x00\x1d'), (57, 58, b''), (60, 61, b'\x13'), (78, 79, b'\x59'),
             (88, 90, b'\x7b'), (90, 93, b'\xdc\x00\x18'), (107, 108, b''), (108, 109, b''),
             (127, 128, b'\x0d'), (138, 139, b'\x0d'), (147, 148, b'\x2c'),
             (157, 158, b'\x5f'), (190, 193, b'\xdc\x00\x1d'), (213, 214, b''),
             (217, 218, b'\x0d'), (247, 250, b'\xdc\x00\x1d'), (279, 280, b''),
             (282, 283, b'\x13'), (301, 302, b'\x2d'), (302, 305, b'\xdc\x00\x18'),
             (306, 307, b''), (372, 373, b'\x0d'),),
        ),
        'Equip_EX7_SpearofPunished': (  # Skill 4069
            '8fddce5329d395652ff2af642d517d5747f1130637c8ba6a54db38432f63f409',
            '124a6d87c19e0950b7b7c7cf11316b9f6a58c5ff9550f58eabf9c5dde5704a8e',
            ((39, 42, b'\xdc\x00\x1d'), (57, 58, b''), (64, 65, b'\x59'), (76, 77, b'\x07'),
             (86, 92, b'\xcd\x45\x8a'), (101, 102, b'\x0d'), (110, 111, b'\x34'),
             (129, 130, b'\x0d'), (144, 145, b'\x23'), (148, 149, b'\x2c'),
             (160, 161, b'\x23'), (190, 193, b'\xdc\x00\x1d'), (215, 216, b''),
             (238, 241, b'\xdc\x00\x1d'), (263, 264, b''), (286, 289, b'\xdc\x00\x1d'),
             (299, 300, b'\x6f'), (300, 303, b'\xdc\x00\x21'), (330, 331, b''),
             (331, 332, b''), (332, 333, b''), (333, 334, b''), (337, 338, b'\x0d'),
             (348, 349, b'\x0d'), (359, 360, b'\x0d'), (377, 378, b'\x23'),
             (381, 382, b'\x2c'), (396, 397, b''), (399, 400, b'\x13'),
             (433, 436, b'\xdc\x00\x1d'), (458, 459, b''), (462, 463, b'\x5f'),
             (473, 474, b'\x28'), (475, 481, b'\xcd\x45\x8a'), (506, 509, b'\xdc\x00\x1d'),
             (531, 532, b''), (535, 537, b'\x7b'), (537, 540, b'\xdc\x00\x18'),
             (552, 553, b''), (553, 554, b''), (591, 594, b'\xdc\x00\x1d'),
             (609, 610, b'\x0d'), (625, 626, b'\x3d'), (629, 630, b'\x3d'),
             (633, 634, b'\x3d'), (637, 638, b'\x3d'), (653, 654, b''), (656, 657, b'\x13'),
             (670, 671, b'\x13'), (685, 686, b'\x38'), (707, 708, b'\x3b'),
             (735, 738, b'\xdc\x00\x1d'), (767, 768, b''), (790, 791, b'\x0d'),),
        ),
        'Equip_EX11_DestroyPuppet': (  # Skill 4096
            'b20b05693b58baabc2bc6340d10aba66157c266da49615ff59271ee6a36d7e8f',
            'eaa0efc34a09acc0142e600477229db3b6f2af5d98a175b424f2432686d397ae',
            ((8, 10, b'\xcc\xa2'), (18, 19, b'\x59'), (30, 31, b'\x07'),
             (40, 46, b'\xcd\x45\x77'), (55, 57, b'\x7b'), (57, 60, b'\xdc\x00\x18'),
             (76, 77, b''), (77, 78, b''), (94, 95, b'\x34'), (111, 112, b'\x23'),
             (115, 116, b'\x2c'), (164, 167, b'\xdc\x00\x1d'), (187, 188, b''),
             (210, 213, b'\xdc\x00\x1d'), (228, 229, b'\x0d'), (246, 247, b'\x3d'),
             (250, 251, b'\x3d'), (254, 255, b'\x3d'), (258, 259, b'\x3d'), (274, 275, b''),
             (277, 278, b'\x0d'), (288, 289, b'\x28'), (290, 296, b'\xcd\x45\x77'),
             (302, 303, b'\x13'), (316, 317, b'\x13'), (331, 332, b'\x38'),
             (353, 354, b'\x3b'), (381, 384, b'\xdc\x00\x1d'), (435, 436, b''),
             (438, 439, b'\x13'),),
        ),
        'Equip_EX11_PuppetCommand': (  # Skill 4097
            '2cc4efdabccdaa924d074aae687d8249c06bdb4845eff3e9799d5c0abdf8cb88',
            '7ac9dcd060895ec07dedeb23eec91022edf32260ff319c33af38676262731afe',
            ((8, 9, b'\x6f'), (9, 12, b'\xdc\x00\x21'), (44, 45, b''), (45, 46, b''),
             (46, 47, b''), (47, 48, b''), (58, 59, b'\x40'), (119, 122, b'\xdc\x00\x1d'),
             (146, 147, b''), (169, 170, b'\x0d'),),
        ),
    })
    target.write_bytes(repaired)


def prepare(client19, client24, client_tables, output, extracted, supplemental_images):
    import server19_resources as resources
    import server19_baked as baked
    resources.DEFAULT19, resources.DEFAULT24 = client19, client24
    if not (extracted / 'metaconfig.txt').is_file():
        baked.extract(extracted, client24)
    recipes = read_json(ROOT / 'rules/client-resource-splices.json')
    mapping = {r['path']: r for r in resources.resource_map(client24)}
    output.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(client24) as package:
        import server19_material_training as training
        from .material_training import extract_scripts
        training_scripts = extract_scripts(package, mapping,
                            output / 'private/data/bh3-server19-resources',
                            training.ACTIVITY_IDS)
        from .exboss_resources import extract_script as extract_exboss_script
        extract_exboss_script(package, mapping, output / 'private/data/bh3-server19-resources')
        # Restore the original scripts for independently audited Befall activities.
        for befall_path in ('lua/levels/event/bosslevel01_l.lua',
                            'lua/levels/event/bosslevel03_l.lua',
                            'lua/levels/event/bosslevel02_h.lua',
                            'lua/levels/event/bosslevel04_h.lua',
                            'lua/levels/event/bosslevel05_h.lua',
                            'lua/levels/event/bosslevel06_h.lua',
                            'lua/levels/event/bosslevel07_h.lua',
                            'lua/levels/event/bosslevel08_h.lua'):
            _, raw = resources.object_bytes(package, mapping[befall_path])
            _, script = resources.text_asset(raw)
            if befall_path.endswith('bosslevel05_h.lua'):
                marker = b'level.forceweak3 = function()'
                if script.count(marker) != 2 or script.count(b'level.forceweak4 = function()') != 0:
                    raise ValueError('Changed Befall wind loop; audit source before repair')
                at = script.rfind(marker)
                script = script[:at] + script[at:].replace(marker, b'level.forceweak4 = function()', 1)
            target = output / 'private/data/bh3-server19-resources' / befall_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(script)
        for destination, spec in recipes['resources'].items():
            safe_relative(destination)
            if spec['source'] == 'baked':
                source = (extracted / str(safe_relative(spec['path']))).read_bytes()
            else:
                _, raw = resources.object_bytes(package, mapping[spec['path']])
                _, source = resources.text_asset(raw)
            target = output / 'private/data' / destination
            target.parent.mkdir(parents=True, exist_ok=True)
            rendered = apply(source, spec['operations'])
            from .sakura_exit import SCRIPTS as SAKURA_EXIT_SCRIPTS, adapt as adapt_sakura_exit
            if destination.startswith('bh3-server19-resources/lua/levels/owmission/') and target.name in SAKURA_EXIT_SCRIPTS:
                rendered = adapt_sakura_exit(target.name, rendered)
            if destination == 'bh3-server19-baked/_baked/bakedabilitydata':
                sm_spec = recipes['resources']['bh3-server19-baked/_baked/stringmap.txt']
                sm_src = (extracted / str(safe_relative(sm_spec['path']))).read_bytes()
                stringmap = apply(sm_src, sm_spec['operations'])
                rendered = _patch_baked_abilities(rendered, stringmap)
                from .material_training import adapt_ability_data
                rendered = adapt_ability_data(rendered, stringmap)
                from .exboss_resources import adapt_ability_data as adapt_exboss_ability
                rendered = adapt_exboss_ability(rendered, stringmap)
                rendered = restore_fixed_fire_damage(rendered, stringmap)
            if destination == 'bh3-server19-baked/_baked/bakedmonsterdata':
                sm_spec = recipes['resources']['bh3-server19-baked/_baked/stringmap.txt']
                sm_src = (extracted / str(safe_relative(sm_spec['path']))).read_bytes()
                stringmap = apply(sm_src, sm_spec['operations'])
                from .exboss_resources import adapt_monster_data as adapt_exboss_monster
                rendered = adapt_exboss_monster(rendered, stringmap)
            target.write_bytes(rendered)
    from .sakura_exit import verify_helper as verify_sakura_save_helper
    verify_sakura_save_helper((output / 'private/data/bh3-server19-resources/lua/base/openworldareadesign.lua').read_bytes())
    metadata = output / 'private/data/bh3-server19-metadata/_exceloutputasset'
    shutil.copytree(client_tables, metadata)
    from .recommendations import sync_tsv
    recommendation_text = output / 'private/data/bh3-server19-resources/data/_exceloutput/newbieequipadv'
    recommendation_text.write_bytes(sync_tsv(recommendation_text.read_bytes(),
                                             read_json(client_tables / 'newbieequipadv')))
    for name in ('bridge/celebration.png', 'bridge/github.png', 'gacha/dracula.png',
                 'gacha/ziyuan.png', 'announcement/teaparty.png', 'announcement/update.png'):
        target = output / 'private/data/bh3-server19-resources' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(supplemental_images / name, target)
    return len(recipes['resources']) + len(list(client_tables.iterdir())) + 15 + len(training_scripts)


def pack(resource_root, output):
    output.mkdir(parents=True, exist_ok=False)
    entries = []
    with zipfile.ZipFile(output / 'client-resources.zip', 'x', zipfile.ZIP_DEFLATED, compresslevel=1) as main, \
            zipfile.ZipFile(output / 'client-videos.zip', 'x', zipfile.ZIP_DEFLATED, compresslevel=1) as videos:
        for path in sorted(resource_root.rglob('*')):
            if not path.is_file():
                continue
            name = path.relative_to(resource_root).as_posix()
            separate = name.startswith('external/')
            raw = path.read_bytes()
            (videos if separate else main).writestr(name, raw)
            entries.append({'path': name, 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                            'pack': 'video' if separate else 'main'})
    write_json(output / 'client-resources.json', {'version': 'server19-original-inputs-1', 'entries': entries})
    return len(entries)


def repair_stage_tables(work):
    from server19_stage_reward_compat import patch_payload, patch_tsv
    from hashlib import sha256
    targets = {
        "runtime/.local-baseline/server19-dev/metadata-cg-icons-corrected/_exceloutputasset/stagedata_main": "73f5287a90d6874d8349b12141d2ee37b6cd3954f8161d43a7d79cfbedc16160",
        "runtime/server19-run/kallen-20261025/all-open-delivery/stagedata_main": "73f5287a90d6874d8349b12141d2ee37b6cd3954f8161d43a7d79cfbedc16160",
        "resources/private/data/bh3-server19-metadata/_exceloutputasset/stagedata_main": "6cc6eaf6143eedb6f32fb5c6b09f69a14a780b755034b919fde4cb0951debe66",
        "resources/private/data/bh3-server19-resources/data/_exceloutput/stagedata_main": "4d3dced8678d40a500cd26edc33d3ea0d839342c1c2660b0f4977aacb86e2aad"
}
    updates = {}
    for name, expected in targets.items():
        path = work / name
        raw = path.read_bytes()
        data = patch_tsv(raw) if "/_exceloutput/" in name else patch_payload(raw)[0]
        if sha256(data).hexdigest() != expected:
            raise BuildError("Unexpected stage reward table: " + name)
        updates[path] = data
    for path, data in updates.items():
        path.write_bytes(data)
    return len(updates)
