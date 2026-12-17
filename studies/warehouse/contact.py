"""Measure forces at actual simulation substeps during the first 12 seconds."""
from __future__ import annotations

from verify_parents import mujoco, np, require


class Contacts:
    def __init__(self, sim, origin, trace, mu):
        self.sim = sim
        self.origin = origin
        self.dt = float(sim.model.opt.timestep)
        self.mu = mu
        self.by_id = trace.by_id
        self.f = np.empty(6)
        self.hits = []
        self.surfaces = ["tile", "wall", "shelf", "inactive_floor"]
        self.kinds = {key: dict(first_s=None, normal_ns=0., peak_n=0., by_body={})
                      for key in self.surfaces}

    def observe(self):
        d, m = self.sim.data, self.sim.model
        t = (self.sim._tick - self.origin - 1) * self.dt
        for i, (a, b) in enumerate(d.contact.geom):
            key = self.by_id.get(a)
            if key is None:
                key = self.by_id.get(b)
                if key is None:
                    continue
                a, b = b, a
            other = int(m.geom_bodyid[b])
            if other == 0:
                continue
            mujoco.mj_contactForce(m, d, i, self.f)
            fn = float(self.f[0])
            if fn <= 1e-3:
                continue
            c = d.contact[i]
            if key == 0:
                require(abs(c.friction[0]-self.mu) < 1e-12, "wrong effective traction")
            entry = self.kinds[self.surfaces[key]]
            if entry["first_s"] is None:
                entry["first_s"] = t
            entry["normal_ns"] += fn * self.dt
            entry["peak_n"] = max(entry["peak_n"], fn)
            body = m.body(other).name
            stats = entry["by_body"].setdefault(body, dict(first_s=t, normal_ns=0.))
            stats["normal_ns"] += fn * self.dt
            self.hits.append((t, key, a, b, other, c.friction[0], fn,
                              self.f[1], self.f[2], *c.pos))

    def save(self, folder):
        require(self.kinds["inactive_floor"]["first_s"] is None, "extra floor active")
        np.savez_compressed(folder/"contacts.npz", rows=np.asarray(self.hits).reshape(-1, 12),
                            columns=["t", "group", "surface_geom", "other_geom", "other_body",
                                     "mu", "normal", "tangent1", "tangent2", "x", "y", "z"])
        return self.kinds
