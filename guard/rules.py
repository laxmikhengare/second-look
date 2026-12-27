"""All alert rules, as plain code. The same engine reads real pictures and typed frames, one picture at a time, in time order.
It never sees a later picture, so an alert is what a guard would have had at that moment.

A picture is a dict: {"frame_id", "t": datetime, "drone", "mode": "real"|"simulated", "usable": bool, "telemetry": dict|None, "telemetry_age": seconds,
  "watch": {zone: {"people": bool, "vehicles": bool}}, "urgent": "none"|"fire"|..., "described": bool,
  "things": [{"kind", "count", "zone", "site_x", "site_y", "x", "y", "colour", "detail", "doing"}]}"""
import datetime as dt
import statistics

VEHICLES = ("car", "truck", "bus")
STAY_SHARE, SPOT_SHARE = 0.8, 0.6                    # seen in this share of the pictures in which the place could be watched
AGREE = 10                                           # seconds: a sighting by one drone beats an empty picture of the other
END_PICTURES, END_SECONDS, LOST_SECONDS = 4, 45, 300 # a stay ends after 4 empty pictures and 45 s, or when nobody could watch for 5 minutes
STILL_PX, SAME_DRONE_PX, OTHER_DRONE_PX = 20, 40, 130
STILL_MIN, CROWD, SAME_ALERT_MIN = 5, 10, 10
AGAIN = {"people_stay": 10, "person_still": 30, "vehicle_stays": 30}   # minutes until the rule raises it again: no stop lasts for ever
ACTION = {"urgent": "call_emergency_services", "battery": "return_to_dock", "position": "check_drone", "blind": "check_drone", "not_watched": "send_drone", "returns": "keep_watching"}
URGENT_WORDS = {"fire": "Fire", "smoke": "Smoke", "person_down": "Person down", "weapon": "Weapon seen", "crash": "Vehicle crash", "fight": "Fight"}


class Stay:
    """something that stays: people in one zone, one person on a spot, one vehicle on a spot"""

    def __init__(self, t, frame, first_picture):
        self.start, self.last, self.first_frame, self.at_start = t, t, frame, first_picture
        self.hits, self.empty, self.counts, self.middle, self.kinds, self.fired, self.alert = 0, [], [], {}, {}, None, None

    def hit(self, t, drone=None, point=None, count=1, kind=None):
        self.empty = [e for e in self.empty if (t - e).total_seconds() > AGREE]
        self.last, self.hits = t, self.hits + 1
        self.counts.append(count)
        if kind:
            self.kinds[kind] = self.kinds.get(kind, 0) + 1
        if point is not None:
            x, y, n = self.middle.get(drone, (0, 0, 0))
            self.middle[drone] = ((x * n + point[0]) / (n + 1), (y * n + point[1]) / (n + 1), n + 1)

    def miss(self, t):
        if (t - self.last).total_seconds() > AGREE:
            self.empty.append(t)

    def over(self, t):
        gone = [e for e in self.empty if e > self.last]
        away = (t - self.last).total_seconds()
        return (len(gone) >= END_PICTURES and away >= END_SECONDS) or away > LOST_SECONDS

    def share(self):
        return self.hits / (self.hits + len(self.empty))

    def minutes(self, t):
        return (t - self.start).total_seconds() / 60

    def distance(self, drone, p):
        """-> distance to this spot divided by the allowed distance (under 1 = same spot)"""
        if drone in self.middle:
            m = self.middle[drone]
            return ((m[0] - p[0]) ** 2 + (m[1] - p[1]) ** 2) ** 0.5 / SAME_DRONE_PX
        return min((((m[0] - p[0]) ** 2 + (m[1] - p[1]) ** 2) ** 0.5 / OTHER_DRONE_PX for m in self.middle.values()), default=9)


def minutes_of(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


class Rules:
    def __init__(self, site):
        self.site, self.zones = site, site["zones"]
        self.open_h, self.close_h = (minutes_of(h) for h in site.get("site_hours", ["06:00", "22:00"]))
        self.alerts, self.stays, self.notes = [], [], []
        self.people, self.still, self.parked, self.crowds = {}, {}, {}, {}        # open stays
        self.entered, self.recent, self.watched_at, self.blind, self.urgents = {}, {}, {}, {}, {}
        self.first, self.missed = None, set()

    # ---- helpers
    def name(self, z):
        return self.zones[z]["name"] if z in self.zones else (z or "the property")

    def night(self, t):
        m = t.hour * 60 + t.minute
        return not self.open_h <= m < self.close_h

    def raise_(self, rule, pic, text, category, severity, zone=None, stay=None, spot=None, at=None, action="ask_guard_to_check", still=False, frame=None):
        prefix = "S" if pic["mode"] == "simulated" else "A"
        a = {"id": f"{prefix}{len(self.alerts) + 1:02d}", "mode": pic["mode"], "rule": rule, "category": category, "severity": severity, "zone": zone,
             "raised_at": at or pic["t"], "t_from": stay.start if stay else (at or pic["t"]), "t_to": at or pic["t"], "text": text, "frame_id": frame or pic["frame_id"],
             "x": spot[0] if spot else None, "y": spot[1] if spot else None, "action": action, "again": still,
             "seen": stay.hits if stay else None, "watchable": stay.hits + len(stay.empty) if stay else None,
             "usual": round(statistics.median(stay.counts)) if stay else None, "since_start": bool(stay and stay.at_start), "previous": stay.alert["id"] if stay and stay.alert else None}
        self.alerts.append(a)
        self.new.append(a)
        if stay:
            stay.fired, stay.alert = pic["t"], a
        return a

    def once(self, key, t, make):
        """the same rule at the same place within 10 minutes extends the first alert"""
        old = self.recent.get(key)
        if old and (t - old["t_to"]).total_seconds() <= SAME_ALERT_MIN * 60:
            old["t_to"] = t
            return old
        self.recent[key] = a = make()
        return a

    def due(self, stay, rule, limit, t, share):
        if stay.fired is None:
            return stay.minutes(t) >= limit and stay.share() >= share
        return (t - stay.fired).total_seconds() >= AGAIN[rule] * 60

    def close(self, stay, kind, zone):
        self.stays.append({"kind": kind, "zone": zone, "t_from": stay.start, "t_to": stay.last, "people_median": statistics.median(stay.counts), "frames_seen": stay.hits,
                           "frames_covered": stay.hits + len([e for e in stay.empty if e < stay.last]), "spot": next(iter(stay.middle.values()), (None, None))[:2],
                           "kinds": stay.kinds, "first_frame": stay.first_frame, "stay": stay})

    # ---- one picture
    def step(self, pic):
        """read one picture -> the alerts it raises"""
        self.new, t = [], pic["t"]
        if self.first is None:
            self.first = t
        self.pic, self.urgent_zones = pic, set()
        self._urgent(pic, t)
        self._drone(pic, t)
        self._not_watched(pic, t)
        if pic.get("usable", True):
            self._after_hours(pic, t)
            self._still(pic, t)
            self._people(pic, t)
            self._crowd(pic, t)
            self._vehicles(pic, t)
            self._returns(pic, t)
        self._sweep(t)
        return self.new

    def finish(self):
        self._sweep(None)

    def _sweep(self, t):
        for store, kind in ((self.people, "person"), (self.parked, None)):
            for k in [k for k, s in store.items() if t is None or s.over(t)]:
                s = store.pop(k)
                self.close(s, kind or max(s.kinds, key=s.kinds.get), k if kind else s.zone)
        for store in (self.still, self.crowds):
            for k in [k for k, s in store.items() if t is None or s.over(t)]:
                del store[k]

    def _persons(self, pic, zone=None):
        return [x for x in pic["things"] if x["kind"] == "person" and x.get("zone") and (zone is None or x["zone"] == zone)]

    def _urgent(self, pic, t):
        u = pic.get("urgent") or "none"
        if pic["mode"] == "simulated":
            sure = u != "none"
        else:
            if not pic.get("described"):
                return
            last = self.urgents.setdefault(pic["drone"], [])
            last.append(u)
            del last[:-3]
            sure = u != "none" and last.count(u) >= 2
            if u != "none" and not sure:
                self.notes.append({"frame_id": pic["frame_id"], "t": t, "text": f"{URGENT_WORDS[u]} mentioned once, unconfirmed."})
        if sure:
            z = pic.get("urgent_zone") or next((x["zone"] for x in pic["things"] if x.get("zone")), None)
            self.urgent_zones.add(z)
            place = f" at {self.name(z)}" if z else ""
            self.once(("urgent", u, z), t, lambda: self.raise_("urgent", pic, f"{URGENT_WORDS[u]}{place}, {t:%H:%M}.", "safety", "urgent", z, action=ACTION["urgent"]))

    def _drone(self, pic, t):
        tel, d = pic.get("telemetry"), pic["drone"]
        if tel and tel.get("battery") and tel["battery"]["percent"] < 25:
            p = tel["battery"]["percent"]
            self.once(("battery", d), t, lambda: self.raise_("drone_health", pic, f"Drone battery at {p}%, return to dock, {t:%H:%M}.", "drone", "warning", action=ACTION["battery"]))
        if pic.get("telemetry_age", 0) > 10:
            self.once(("position", d), t, lambda: self.raise_("drone_health", pic, f"Drone position data lost for {pic['telemetry_age']:.0f} s, {t:%H:%M}.", "drone", "warning", action=ACTION["position"]))
        if pic.get("usable", True):
            self.blind.pop(d, None)
        else:
            since = self.blind.get(d)
            if since is None or (t - since[1]).total_seconds() > 60:
                self.blind[d] = since = [t, t]
            since[1] = t
            if (t - since[0]).total_seconds() >= 20:
                self.once(("blind", d), t, lambda: self.raise_("drone_health", pic, f"Drone {d[-1]} is flying but does not see the property, {t:%H:%M}.", "drone", "warning", action=ACTION["blind"]))

    def _not_watched(self, pic, t):
        """checked against the clock: raised 10 minutes after the last picture that showed the place"""
        for z in self.site.get("must_watch", []):
            seen = self.watched_at.get(z)
            if seen and (t - seen[0]).total_seconds() > 600 and z not in self.missed:
                at = seen[0] + dt.timedelta(minutes=10)
                if not self.night(at):
                    self.missed.add(z)
                    a = self.raise_("not_watched", pic, f"{self.name(z)} not watched since {seen[0]:%H:%M}, {at:%H:%M}.", "drone", "info", z, at=at, action=ACTION["not_watched"], frame=seen[1])
                    a["t_from"], a["t_to"] = seen[0], t
            if pic["watch"].get(z, {}).get("vehicles"):
                self.watched_at[z] = (t, pic["frame_id"])
                self.missed.discard(z)

    def _after_hours(self, pic, t):
        if not self.night(t):
            for x in self._persons(pic):                       # a typed frame can say it outright; pictures are measured by people_stay
                if x.get("doing") == "loitering" and x["zone"] not in self.urgent_zones:
                    self.once(("loiter", x["zone"]), t, lambda: self.raise_("people_stay", pic, f"{who(x['count'])} loitering at {self.name(x['zone'])}, {t:%H:%M}.", "security", "warning", x["zone"]))
            return
        for z in dict.fromkeys(x["zone"] for x in self._persons(pic)):
            if z in self.urgent_zones:
                continue
            xs = self._persons(pic, z)
            n, doing = sum(x["count"] for x in xs), xs[0].get("doing")
            verb = f" {doing}" if doing in ("loitering", "walking", "running") else ""
            self.once(("after_hours", z), t, lambda: self.raise_("after_hours", pic, f"{who(n)}{verb} at {self.name(z)}, {t:%H:%M}.", "security", "warning", z, spot=(xs[0].get("x"), xs[0].get("y"))))

    def _still(self, pic, t):
        left = [x for x in self._persons(pic) if x.get("site_x") is not None]
        pairs = sorted(((((s.middle[pic["drone"]][0] - x["site_x"]) ** 2 + (s.middle[pic["drone"]][1] - x["site_y"]) ** 2) ** 0.5, k, i)
                        for k, s in self.still.items() if pic["drone"] in s.middle for i, x in enumerate(left)), key=lambda v: v[0])
        used_k, used_i = set(), set()
        for d, k, i in pairs:
            if d < STILL_PX and k not in used_k and i not in used_i:
                used_k.add(k)
                used_i.add(i)
                x, s = left[i], self.still[k]
                s.hit(t, pic["drone"], (x["site_x"], x["site_y"]))
                if self.due(s, "person_still", STILL_MIN, t, SPOT_SHARE):
                    again = s.fired is not None
                    self.raise_("person_still", pic, f"Person not moving at {self.name(x['zone'])}, {t:%H:%M}. {'Still there' if again else 'There'} since {'at least ' if s.at_start else ''}{s.start:%H:%M}, may need help.",
                                "safety", "warning", x["zone"], s, (x["x"], x["y"]), still=again)
                    p = self.people.get(x["zone"])
                    if p and p.fired is None:                  # that stay was this same person
                        del self.people[x["zone"]]
        for i, x in enumerate(left):
            if i not in used_i:
                s = Stay(t, pic["frame_id"], (t - self.first).total_seconds() < 30)
                s.zone = x["zone"]
                s.hit(t, pic["drone"], (x["site_x"], x["site_y"]))
                self.still[f"{pic['frame_id']}/{i}"] = s
                used_k.add(f"{pic['frame_id']}/{i}")
        for k, s in self.still.items():
            if k not in used_k and pic["watch"].get(s.zone, {}).get("people"):
                s.miss(t)

    def _known_still(self, pic, x):
        """is this 'person' a spot that already has its own alert?"""
        return x.get("site_x") is not None and any(s.fired and any((m[0] - x["site_x"]) ** 2 + (m[1] - x["site_y"]) ** 2 < (STILL_PX * 1.5) ** 2 for m in s.middle.values()) for s in self.still.values())

    def _people(self, pic, t):
        for z, v in self.zones.items():
            xs = [x for x in self._persons(pic, z) if not self._known_still(pic, x)]
            s = self.people.get(z)
            if xs:
                if s and s.over(t):
                    self.close(self.people.pop(z), "person", z)
                    s = None
                if s is None:
                    s = self.people[z] = Stay(t, pic["frame_id"], (t - self.first).total_seconds() < 30)
                s.hit(t, count=sum(x["count"] for x in xs))
                limit = v.get("people_min")
                if limit and self.due(s, "people_stay", limit, t, STAY_SHARE):
                    again, n = s.fired is not None, round(statistics.median(s.counts))
                    mid = sorted(xs, key=lambda x: x.get("x") or 0)[len(xs) // 2]
                    self.raise_("people_stay", pic, f"{who(n)} staying at {self.name(z)}, {t:%H:%M}. {'Still there' if again else 'There'} since {'at least ' if s.at_start else ''}{s.start:%H:%M}.",
                                "security", "warning", z, s, (mid.get("x"), mid.get("y")), still=again)
                elif s.alert:
                    s.alert["t_to"] = t
            elif s and pic["watch"].get(z, {}).get("people"):
                s.miss(t)

    def _crowd(self, pic, t):
        for z in self.zones:
            if z == "bus":
                continue
            xs = self._persons(pic, z)
            n, s = sum(x["count"] for x in xs), self.crowds.get(z)
            if n >= CROWD:
                if s is None or s.over(t):
                    s = self.crowds[z] = Stay(t, pic["frame_id"], False)
                    s.row = 0
                s.hit(t, count=n)
                s.row += 1
                if s.row >= 2 and s.fired is None:
                    self.raise_("crowd", pic, f"Crowd of about {n} people at {self.name(z)}, {t:%H:%M}.", "safety", "warning", z, s, (xs[0].get("x"), xs[0].get("y")))
                elif s.alert:
                    s.alert["t_to"] = t
            elif s and pic["watch"].get(z, {}).get("people"):
                s.miss(t)
                if s.empty and s.empty[-1] == t:
                    s.row = 0

    def _vehicles(self, pic, t):
        left = [x for x in pic["things"] if x["kind"] in VEHICLES and x.get("site_x") is not None and self.zones.get(x.get("zone"), {}).get("vehicle_min")]
        pairs = sorted(((s.distance(pic["drone"], (x["site_x"], x["site_y"])), k, i) for k, s in self.parked.items() for i, x in enumerate(left) if s.zone == x["zone"]), key=lambda v: v[0])
        used_k, used_i = set(), set()
        for d, k, i in pairs:
            if d < 1 and k not in used_k and i not in used_i:
                used_k.add(k)
                used_i.add(i)
                x, s = left[i], self.parked[k]
                s.hit(t, pic["drone"], (x["site_x"], x["site_y"]), kind=x["kind"])
                if self.due(s, "vehicle_stays", self.zones[x["zone"]]["vehicle_min"], t, SPOT_SHARE):
                    again = s.fired is not None
                    self.raise_("vehicle_stays", pic, f"Vehicle stopped at {self.name(x['zone'])}, {t:%H:%M}. {'Still there' if again else 'There'} since {'at least ' if s.at_start else ''}{s.start:%H:%M}.",
                                "security", "warning", x["zone"], s, (x["x"], x["y"]), still=again)
                elif s.alert:
                    s.alert["t_to"] = t
        for i, x in enumerate(left):
            if i not in used_i:
                s = Stay(t, pic["frame_id"], (t - self.first).total_seconds() < 60)
                s.zone = x["zone"]
                s.hit(t, pic["drone"], (x["site_x"], x["site_y"]), kind=x["kind"])
                self.parked[f"{pic['frame_id']}/{i}"] = s
                used_k.add(f"{pic['frame_id']}/{i}")
        for k, s in self.parked.items():
            if k not in used_k and pic["watch"].get(s.zone, {}).get("vehicles"):
                s.miss(t)

    def _returns(self, pic, t):
        for x in pic["things"]:
            if x["kind"] in VEHICLES and x.get("doing") == "entering" and x.get("colour"):
                key = (t.date(), x["colour"].lower(), (x.get("detail") or x["kind"]).lower())
                times = self.entered.setdefault(key, [])
                if not times or (t - times[-1]).total_seconds() >= 600:
                    times.append(t)
                    if len(times) >= 2:
                        n = {2: "twice", 3: "three times"}.get(len(times), f"{len(times)} times")
                        when = ", ".join(f"{v:%H:%M}" for v in times[:-1]) + f" and {times[-1]:%H:%M}"
                        self.raise_("returns", pic, f"A {x['colour'].lower()} {x.get('detail') or x['kind']} entered {n} today ({when}).", "security", "info", x.get("zone"), action=ACTION["returns"])


def who(n):
    return "Person" if n == 1 else f"{n} people"
