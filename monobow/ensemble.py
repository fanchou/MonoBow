"""Continuous phrase auditions of an unmarked score, followed by a fresh take."""

from collections import defaultdict
from dataclasses import asdict, replace

import numpy as np
from scipy.io import wavfile

from .melody import pcm
from .ode import score, verify_contacts
from .phrasing import advance, arrange, bowing, evaluate, gesture, reshape, style
from .solo import read_score
from .string import SR
from .train import write
from .violin import Violin


def memory(notes, data):
    pool = defaultdict(dict)
    saved = []
    for r in data["rows"]:
        if r["run"] or not r["audio"]["passed"]:
            continue
        i = r["index"]
        n = notes[i]
        g = gesture(r["bow"])
        a = r["audio"]
        if r["selected"]:
            if i != len(saved) or g.duration != n.duration:
                raise ValueError("Incomplete motor memory")
            saved.append(g)
        key = (g.angle, bool(g.depth), bool(g.finger))
        known = pool[n.hz, n.duration]
        if key not in known or r["utility"] > known[key][0]:
            known[key] = (r["utility"], g, a)
    if len(saved) != len(notes):
        raise ValueError("Incomplete motor memory")
    return saved, {
        key: [(g, a) for _, g, a in bins.values()] for key, bins in pool.items()
    }


def perform(rig, plan):
    waves = []
    traces = []
    for i, g in enumerate(plan):
        w, tr = rig.play(
            g,
            previous=plan[i - 1] if i else None,
            following=plan[i + 1] if i + 1 < len(plan) else None,
        )
        waves.append(w)
        traces.append(tr)
    return waves, traces


def contacts(plan, traces, all_strings):
    verify_contacts(np.vstack(traces), plan, all_strings=all_strings)
    for i, g in enumerate(plan):
        if g.join:
            window = np.vstack([traces[i - 1][-90:], traces[i][:90]])
            if np.min(window[:, 4]) <= 0.001 or np.min(window[:, 5] * g.direction) <= 0:
                raise ValueError("Interrupted slur")


def search_phrase(
    out, ns, start, offset, ref, pool, last, rig, rng, rounds, records, reference
):
    """Fork identical physics for alternatives and continue from the winning snapshot."""
    trials = []

    def audition(raw, label, connect=True, blocked=(), priority=()):
        proposal = bowing(raw, rig.x, blocked, connect, priority)
        if not proposal:
            return None
        moves = (
            advance(proposal, last)
            if connect
            else [replace(g, lead=0.0) for g in proposal]
        )
        if any(moves == r[0] for r in trials):
            return None
        test = rig.fork()
        try:
            waves, traces = perform(test, moves)
            contacts(moves, traces, False)
        except (ValueError, RuntimeError) as e:
            print("safety", start, label, e, flush=True)
            return None
        clips = [pcm(w) for w in waves]
        reports = evaluate(ns, moves, clips)
        # Preserve periodic motion discovered by ear in the earlier lesson.
        # No duration, note name or target fingering in this comparison.
        for a, earlier in zip(reports, reference, strict=True):
            if earlier["fit"] >= 0.8 and earlier["depth"] >= 6:
                a["preserved"] = bool(
                    a["fit"] >= 0.8
                    and abs(a["rate"] - earlier["rate"]) <= 0.6
                    and abs(a["depth"] - earlier["depth"]) <= 2
                )
                a["passed"] = a["passed"] and a["preserved"]
        rank = style(moves, reports, last)
        ok = all(a["passed"] for a in reports)
        print(
            start,
            label,
            "%.2f" % rank,
            "ok" if ok else "miss",
            sum(b.join for b in moves),
            [i + 1 for i, a in enumerate(reports) if not a["passed"]],
            sum(a["frames"] - a["hits"] for a in reports),
            flush=True,
        )
        record = dict(
            bar=start,
            first=offset,
            method=label,
            accepted=ok,
            selected=False,
            score=rank,
            actions=[asdict(b) for b in moves],
            reports=reports,
        )
        np.savez_compressed(
            out / f"pass-{len(records)}.npz",
            wave=np.concatenate(clips),
            trace=np.vstack(traces)[::10],
        )
        records.append(record)
        item = (moves, reports, rank, ok, test, record)
        trials.append(item)
        return item

    def best():
        return max(trials, key=lambda q: (q[3], q[2]))

    audition(ref, "逐音动作 · 分弓", False)
    proposal = arrange(ns, ref, pool, last)
    chosen = audition(proposal, "整句规划 · 指法与连弓")
    if chosen:
        adjusted = list(proposal)
        for i, a in enumerate(chosen[1]):
            crossing = a.get("join_in")
            if crossing and not crossing["ok"]:
                error = (crossing["new_ms"] + crossing["old_ms"]) / 2000
                adjusted[i] = replace(
                    adjusted[i], transfer=max(-0.020, min(0.020, error))
                )
        if adjusted != proposal:
            retried = audition(adjusted, "按过拍偏差调整换指时刻")
            if retried and (retried[3], retried[2]) > (chosen[3], chosen[2]):
                chosen = retried
                proposal = adjusted
    if not chosen or not chosen[3]:
        bad = set()
        if chosen:
            for i, a in enumerate(chosen[1]):
                if not a["passed"]:
                    bad.update([i, i + 1])
        audition(proposal, "拆开失稳的连弓", bool(bad), bad)
    audition(ref, "保留原指法 · 比较连弓")
    for k in range(rounds):
        if not trials:
            break
        parent = best() if k != 0 or not chosen else chosen
        moves, heard = parent[:2]
        change = reshape(moves, heard, rng)
        blocked = set()
        for i, a in enumerate(heard):
            if not a["passed"]:
                change[i] = ref[i]
                blocked.update([i, i + 1])
        result = audition(change, "听音调整力度与弓段", True, blocked)
        if result and not result[3]:
            retry = list(result[0])
            for i, a in enumerate(result[1]):
                if not a["passed"]:
                    retry[i] = best()[0][i]
                    blocked.update([i, i + 1])
            audition(retry, "局部修正后整句重试", True, blocked)
    # A critical note can require a particular direction. Pay for the
    # return stroke elsewhere in the phrase before changing its speed.
    critical = set()
    for step in range(10):
        if trials and best()[3] and all(a["stable"] == 1 for a in best()[1]):
            break
        retry = list(ref)
        if trials:
            moves, heard = best()[:2]
            retry = list(moves)
            for i, a in enumerate(heard):
                if not a["passed"] or a["stable"] < 1:
                    critical.add(i)
                    retry[i] = ref[i]
                    if step % 3 == 1:
                        retry[i] = replace(ref[i], direction=-moves[i].direction)
                    if step > 1:
                        variants = pool[ns[i].hz, ns[i].duration]
                        v, _ = variants[(step // 2) % len(variants)]
                        if bool(v.depth) == bool(ref[i].depth):
                            retry[i] = v
                        s = retry[i].stroke
                        retry[i] = replace(
                            retry[i],
                            stroke=replace(s, speed=s.speed * rng.uniform(0.94, 1.05)),
                        )
        if step >= 3:
            retry = [
                g if i in critical else replace(g, direction=int(rng.choice([-1, 1])))
                for i, g in enumerate(retry)
            ]
        audition(
            retry,
            "重排弓向与行程",
            step < 3,
            critical | {i + 1 for i in critical},
            critical,
        )
    if not trials or not best()[3]:
        write(out / "failed.json", records)
        raise RuntimeError(f"No feasible phrase at bar {start}")
    moves, heard, _, _, rig, winner = best()
    winner["selected"] = True
    return moves, heard, rig, winner


def learn(out, data, seed=17, rounds=2):
    notes = read_score(data["score"])
    saved, pool = memory(notes, data)
    reference = [r["audio"] for r in data["rows"] if not r["run"] and r["selected"]]
    plan = []
    rig = Violin()
    rng = np.random.default_rng(seed)
    records = []
    for start in range(1, notes[-1].bar + 1, 2):
        offset = len(plan)
        ns = [n for n in notes if start <= n.bar < start + 2]
        ref = saved[offset : offset + len(ns)]
        last = plan[-1] if plan else None
        moves, heard, rig, winner = search_phrase(
            out,
            ns,
            start,
            offset,
            ref,
            pool,
            last,
            rig,
            rng,
            rounds,
            records,
            reference[offset : offset + len(ns)],
        )
        plan += moves
        print(
            "WIN",
            start,
            winner["method"],
            round(winner["score"], 2),
            sum(b.join for b in moves),
            [round(a["level"], 1) for a in heard],
            flush=True,
        )
        write(out / "search.json", records)
    return plan, records


def verify(out, data, plan):
    notes = read_score(data["score"])
    fresh = Violin()
    waves, traces = perform(fresh, plan)
    wave = np.concatenate(waves)
    if abs(fresh.d.time - len(wave) / SR) > 1e-5 or np.max(abs(wave)) >= 1:
        raise RuntimeError("Invalid take")
    contacts(plan, traces, data["score"]["bars"] == score()[0]["bars"])
    wavfile.write(out / "take.wav", SR, pcm(wave))
    sr, recording = wavfile.read(out / "take.wav")
    assert sr == SR and np.array_equal(pcm(wave), recording)
    clips = np.split(recording, np.cumsum([round(n.duration * SR) for n in notes])[:-1])
    reports = evaluate(notes, plan, clips, certify=True)
    np.savez_compressed(out / "performance.npz", trace=np.vstack(traces))
    write(
        out / "take.json",
        dict(score=data["score"], actions=[asdict(b) for b in plan], reports=reports),
    )
    print(
        "FINAL",
        sum(a["passed"] for a in reports),
        sum(a["legacy_passed"] for a in reports),
        sum(a["hits"] for a in reports),
        sum(g.join for g in plan),
        [i + 1 for i, a in enumerate(reports) if not a["passed"]],
        flush=True,
    )
    if all(a["passed"] for a in reports):
        (out / "take.wav").rename(out / "performance.wav")
