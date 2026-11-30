"""Translation latency benchmark on recorded interpreter turns (T5.4).

Reads the last N relayed turns from the database (read-only) and translates each
with several options, printing median / p90 latency and the outputs side by side.

    uv run python -m clinic_api.interpreter.bench [N] [repeats]
"""

import asyncio
import sqlite3
import statistics
import sys
import time

import httpx

from clinic_api.ai.gemini import GeminiClient, GeminiUnavailable
from clinic_api.ai.sarvam import SarvamClient
from clinic_api.config import get_settings
from clinic_api.interpreter.translate import SCHEMA, build_input, system_prompt, translate_turn


def recorded_turns(db_path, n: int) -> list[tuple[str, str, str, str]]:
    """(text, role, src, dst) for the last n relayed turns."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT t.source_text, t.role, s.doctor_lang, s.patient_lang FROM turns t "
        "JOIN sessions s ON s.id = t.session_id WHERE t.unsure = 0 ORDER BY t.id DESC LIMIT ?", (n,)
    ).fetchall()
    con.close()
    out = []
    for text, role, doc, pat in reversed(rows):
        src, dst = (doc, pat) if role == "doctor" else (pat, doc)
        out.append((text, role, src, dst))
    return out


async def timed(coro):
    t0 = time.monotonic()
    try:
        result = await coro
    except (GeminiUnavailable, Exception) as e:  # noqa: BLE001  a failed call is still a data point
        result = f"ERROR {type(e).__name__}"
    return int((time.monotonic() - t0) * 1000), result


async def main(n: int, repeats: int) -> None:
    s = get_settings()
    keep = httpx.AsyncClient(timeout=None)
    lite = s.model_copy(update={"gemini_live_model": s.gemini_live_fallback_model})
    g_fresh, g_keep, g_lite = GeminiClient(s), GeminiClient(s, http=keep), GeminiClient(lite, http=keep)
    sarvam = SarvamClient(s, http=keep)
    await g_keep.warm()
    await g_lite.warm()

    async def full_prompt(gemini, text, role, src, dst):
        res = await gemini.generate_json(build_input(text, role, []), system=system_prompt(src, dst), schema=SCHEMA, live=True)
        return res.data.get("translation")

    async def trimmed(gemini, text, role, src, dst):
        return (await translate_turn(text, src, dst, gemini, sarvam, role=role)).text

    options = {
        f"A {s.gemini_live_model} new conn, full glossary": lambda *a: full_prompt(g_fresh, *a),
        f"B {s.gemini_live_model} keep-alive, full glossary": lambda *a: full_prompt(g_keep, *a),
        f"C {s.gemini_live_model} keep-alive, trimmed": lambda *a: trimmed(g_keep, *a),
        f"D {lite.gemini_live_model} keep-alive, trimmed": lambda *a: trimmed(g_lite, *a),
        "E Sarvam translate formal, keep-alive": lambda text, role, src, dst: sarvam.translate(text, src, dst, mode="formal"),
    }
    turns = recorded_turns(s.clinic_db_path, n)
    print(f"{len(turns)} recorded turns, {repeats} run(s) each\n")
    times = {k: [] for k in options}
    outputs = {k: [] for k in options}
    for r in range(repeats):
        for text, role, src, dst in turns:
            for name, run in options.items():
                ms, out = await timed(run(text, role, src, dst))
                times[name].append(ms)
                if r == 0:
                    outputs[name].append(out)
    print(f"{'option':52} {'median':>7} {'p90':>7} {'max':>7}")
    for name, values in times.items():
        values = sorted(values)
        p90 = values[int(0.9 * (len(values) - 1))]
        print(f"{name:52} {statistics.median(values):7.0f} {p90:7d} {values[-1]:7d}")
    print("\nSide by side (first run):")
    for i, (text, role, src, dst) in enumerate(turns):
        print(f"\n[{role} {src}->{dst}] {text}")
        for name in list(options)[2:]:
            print(f"   {name[:2]} {outputs[name][i]}")
    await keep.aclose()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 20, int(sys.argv[2]) if len(sys.argv) > 2 else 2))
