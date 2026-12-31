"""Decides what the voice coach says. Pure logic: ui/video.py feeds it each frame, ui/voice.py speaks the line."""
from analysis import FrameResult

QUIET_CUES = ("", "Good rep", "Set saved. Rest")


class Coach:
    def __init__(self) -> None:
        self.reps, self.tens = 0, 0
        self.quiet_until = 0.0              # no cues right after a count, so they do not cut it off
        self.cue_at = -1e9                  # when the last form cue was spoken
        self.said: dict[str, float] = {}    # cue -> when it was last spoken
        self.lost_since: float | None = None
        self.hint_at = -1e9

    def next_line(self, r: FrameResult, now: float) -> str | None:
        """The sentence to speak for this frame, or None."""
        line = None
        if r.completed:
            line = "Set done. Rest."
        elif r.rep_count > self.reps:
            line = str(r.rep_count)
        elif int(r.hold_seconds // 10) > self.tens:
            line = f"{int(r.hold_seconds // 10) * 10} seconds"
        self.reps, self.tens = r.rep_count, int(r.hold_seconds // 10)

        if r.tracking:
            self.lost_since = None
        elif self.lost_since is None:
            self.lost_since = now
        if line:
            self.quiet_until = now + 1.0
            return line

        cue = r.feedback
        if not r.tracking:
            if cue and now - self.lost_since >= 2 and now - self.hint_at >= 10:
                self.hint_at = now
                return cue
            return None
        if cue not in QUIET_CUES and now >= self.quiet_until and now - self.cue_at >= 4 and now - self.said.get(cue, -1e9) >= 8:
            self.cue_at = self.said[cue] = now
            return cue
        return None
