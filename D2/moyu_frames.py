"""Offline Moyu frame decoding. Account identifiers remain internal to a match."""
from audit_p71 import Reader

SIDES = ("self", "rival")
STAGES = "attack defense magic magicDefense speed accuracy evasion critical".split()


class Frame(Reader):
    def fields(self, fmt, names):
        return dict(zip(names.split(), self.take(fmt), strict=True))

    def pet(self, slot):
        p = self.fields("IBBHHH", "id level sex hp maxHp affinity")
        packed = p.pop("affinity")
        p.update(slot=slot, closeness=packed & 127, relation=(packed >> 7) & 7,
                 unknownBits=packed >> 10, panel=None)
        p["skills"] = [self.fields("HBB", "id pp heredity") for _ in range(self.n())]
        self.skip(12)  # equipment instance identifiers
        p["equipment"] = [self.fields("4B", "subValue subAttr mainValue mainAttr") for _ in range(3)]
        return p

    def start(self):
        if self.code():
            return None
        mode, can = self.take("BB")
        teams, ids = {}, {}
        for side in SIDES:
            kind, uid = self.take("BI")
            if side == "rival" and kind in (3, 9, 17, 21):
                uid ^= ids["self"]
            ids[side] = uid
            self.skip(self.n())
            flags, = self.take("B")
            pets = [self.pet(i + 1) for i in range(self.n())]
            guardian = self.fields("5H", "hp attack defense magic magicDefense")
            teams[side] = dict(type=kind, active=flags & 7, modeData=flags, pets=pets,
                               guardian=guardian, equipmentRefs=[])
        for side in SIDES:
            for pet, blood in zip(teams[side]["pets"], [self.fields("HH", "id level") for _ in range(6)]):
                pet["blood"] = blood
        for side in SIDES:
            for pet, skin in zip(teams[side]["pets"], self.take("6H")):
                pet["skin"] = skin
        for _ in range(4):
            for side in SIDES:
                teams[side]["equipmentRefs"].append(self.take("6H"))
        return ids, dict(mode=mode, canCombat=can, teams=teams)

    def who(self):
        uid, kind = self.take("IB")
        sides = [s for s in SIDES if self.ids[s] == uid]
        if len(sides) != 1:
            self.unresolved += 1
        return dict(side=sides[0] if len(sides) == 1 else None, type=kind)

    def target(self):
        return dict(**self.who(), slot=self.take("B")[0])

    def buffs(self):
        return [self.fields("BBB", "id type cause") for _ in range(self.n())]

    def vitals(self):
        return dict(**self.fields("BhH", "hits hpDelta hpLeft"),
                    props=dict(zip(STAGES, self.take("8h"))))

    def impact(self):
        target = self.target()
        pp_flag, = self.take("B")
        pp = self.take("4B")
        target.update(self.vitals())
        all_flag, = self.take("B")
        hp = self.take("6H")
        target.update(pp=pp if pp_flag == 1 else None, teamHp=hp if all_flag == 1 else None,
                      hpObserved=target["hits"] > 0 or (pp_flag != 1 and target["hpDelta"] != 0),
                      restrain=self.take("b")[0],
                      immunities=[self.fields("BBH", "type definiteId typeId") for _ in range(self.n())],
                      buffs=self.buffs())
        return target

    def action(self):
        a = dict(actor=self.target(), target=self.target())
        a.update(self.fields("BIBBBBBB", "skillType skillId form weather skillBgFlag hurt critical miss"))
        a.update(self.fields("IHHII", "proxyRaw detreatRaw intensifyRaw imBuffRaw flagsRaw"))
        a["impacts"] = [self.impact() for _ in range(self.n())]
        return a

    def buff_part(self):
        return dict(target=self.target(), buffId=self.take("B")[0], **self.vitals())

    def settlement(self):
        number, = self.take("I")
        blocks = []
        while self.pos < len(self.data):
            tag, = self.take("B")
            if tag == 1:
                item = dict(kind="action", **self.action())
            elif tag == 2:
                item = dict(kind="buff", **self.buff_part())
                remove, other = self.take("BB")
                item.update(remove=remove, other=self.buff_part() if other == 1 else None)
            elif tag == 3:
                item = dict(kind="result", **self.fields("BBI", "canCombat finished version"))
                # Exclude growth, loot, capture and account metadata from simulation input.
                for _ in range(self.n()):
                    self.skip(57)
                    self.skip(self.n() * 4 + 2)
                self.skip(self.n() * 6)
                self.skip(self.n() * 30)
                self.skip(46)
            else:
                raise ValueError("unknown block")
            blocks.append(dict(block=len(blocks), **item))
            if tag == 3:
                break
        if not blocks:
            raise ValueError("empty result")
        return dict(kind="settlement", round=number, blocks=blocks)

    def event(self, ids, cmd, sent):
        self.ids, self.unresolved = ids, 0
        if sent:
            return dict(kind="request", **self.fields("BBI", "skillType slot skillId"))
        if cmd == 3:
            return dict(kind="ack", code=self.code(), **self.fields("4B", "requestType slot skillSlot ppLeft"))
        if cmd == 7:
            return dict(kind="switch", **self.who(), **self.fields("3B", "canCombat oldSlot newSlot"),
                        buffs=self.buffs())
        return self.settlement()
