"""Who the kiosk invites: a face 1.2-2.0 m away, once, without opening a session.

A session opens only under `presence_distance_m` (PresencePolicy); this reads the same Visual
presence events and decides when Trend says its prerecorded invite to a person who faces the kiosk
from farther away (spec 2026-11-18, docs/superpowers/specs/2026-11-18-kiosk-invite-design.md).
"""

NEAR_M = 1.2
FAR_M = 2.0
DWELL_SECONDS = 0.3  # a face stays in the band this long before it is invited
COOLDOWN_SECONDS = 10.0  # the kiosk invites at most once in this time
REARM_SECONDS = 10.0  # after an invite, the band must be empty this long before the next one
FRESHNESS_SECONDS = 1.5  # an event older than this is not about the people there now
REMEMBERED_TRACKS = 256


class InvitePolicy:
    def __init__(
        self,
        near_m=NEAR_M,
        far_m=FAR_M,
        dwell_seconds=DWELL_SECONDS,
        cooldown_seconds=COOLDOWN_SECONDS,
        freshness=FRESHNESS_SECONDS,
        rearm_seconds=REARM_SECONDS,
    ):
        self.near_m, self.far_m = near_m, far_m
        self.dwell_seconds, self.cooldown_seconds = dwell_seconds, cooldown_seconds
        self.freshness = freshness
        self.rearm_seconds = rearm_seconds
        self.rearmed = True  # false after an invite until the band has been empty a while
        self.empty_since = None
        self.since = {}  # track -> when it entered the band
        self.invited = {}  # tracks never invited again (a dict keeps their order)
        self.last = None  # when the kiosk last invited, or was told to be quiet

    def observe(self, event, now, wall, *, busy):
        """The (track_id, distance_m) to invite now, or None.

        Only faces count (a measured `distance_m`, never `body_m`): a face means the person looks
        at the kiosk. *busy* (a session, one starting, someone waiting to open one, no speaker)
        only suppresses the invite; dwell times go on, and nobody is marked.
        """
        captured = event.get("captured_at")
        if type(captured) not in (int, float) or wall - captured > self.freshness:
            return None
        inside = {}
        for person in event.get("tracks") or []:
            track, distance = person.get("track_id"), person.get("distance_m")
            if (
                type(track) is int
                and type(distance) in (int, float)
                and self.near_m <= distance <= self.far_m
            ):
                inside[track] = distance
        self.since = {track: self.since.get(track, now) for track in inside}
        # Visual gives a face hidden for a second a new track id, so one person who stays in the
        # band would otherwise be invited again with each id: after an invite the band must be
        # empty for a while, whoever stands in it.
        if inside:
            self.empty_since = None
        elif self.empty_since is None:
            self.empty_since = now
        if not self.rearmed and self.empty_since is not None:
            self.rearmed = now - self.empty_since + 1e-6 >= self.rearm_seconds
        if not self.rearmed:
            return None
        if busy or (self.last is not None and now - self.last + 1e-6 < self.cooldown_seconds):
            return None
        for track, distance in inside.items():
            if track not in self.invited and now - self.since[track] + 1e-6 >= self.dwell_seconds:
                self._mark(track)
                self.last, self.rearmed, self.empty_since = now, False, None
                return track, distance
        return None

    def hold(self, now, track=None):
        """Starts the quiet period now; *track* (a guest who just left) is never invited."""
        self.last = now
        if track is not None:
            self._mark(track)

    def _mark(self, track):
        self.invited[track] = None
        while len(self.invited) > REMEMBERED_TRACKS:
            del self.invited[next(iter(self.invited))]
