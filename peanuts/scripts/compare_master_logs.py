#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""N26 — Comparador de logs de dois APKs.

Lê dois ficheiros master-*.jsonl (a telemetria que o MasterTelemetry.java gravá,
uma linha JSON por amostra de ~2 s) e diz, com estatística, qual dos dois lados
foi melhor: fps, ritmo (stutter), p95, 1% low, CPU, RAM (PSS), térmico e bateria.

Uso:
    python3 peanuts/scripts/compare_master_logs.py logA.jsonl logB.jsonl \
        [--label-a "v0.1.7" --label-b "v0.1.10"] [--json] [--quiet]

O teste de significância é Mann-Whitney U (aproximação normal, com correção de
empates), só biblioteca padrão — corre igual no CI e no PC. Linha malformada é
saltada e contada; campos null (o Java emite "null" para NaN) são ignorados.

Códigos de saída: 0 comparou; 1 entrada inválida; 2 amostras de menos demais.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter

# Métricas: nome -> (maior é melhor?, rótulo, unidade)
METRICS = {
    "present_fps_mean":  (True,  "fps apresentados (média)", ""),
    "native_fps_mean":   (True,  "fps nativos (média)", ""),
    "frame_med_ms_med":  (False, "tempo de frame mediano (mediana)", "ms"),
    "p95_ms_worst":      (False, "p95 de frame (pior amostra)", "ms"),
    "one_low_min":       (True,  "1% low (pior)", "fps"),
    "stutter_mean":      (False, "travadas (% dos frames)", ""),
    "stutter_max":       (False, "travadas (pior amostra, %)", ""),
    "cpu_mean":          (False, "CPU do processo (média)", "%"),
    "pss_mean":          (False, "RAM PSS (média)", "kB"),
    "pss_last":          (False, "RAM PSS (última amostra)", "kB"),
    "gpu_mean":          (False, "GPU (média)", "ms"),
    "thermal_max":       (False, "estado térmico (pior)", ""),
    "headroom_min":      (True,  "margem térmica (pior)", ""),
    "drain_pct_per_h":   (False, "bateria consumida", "%/h"),
}
# Métricas primárias para o veredicto geral
PRIMARY = ["present_fps_mean", "p95_ms_worst", "stutter_mean", "pss_mean", "drain_pct_per_h"]
# Métricas com teste de significância (por amostra)
TESTED = {
    "present_fps_mean": "present_fps",
    "stutter_mean": "stutter_rate_pct",
    "pss_mean": "process_pss_kb",
}


def parse_log(path):
    """Lê um .jsonl; devolve {'path','start','samples','pressure','end','bad','bad_lines'}."""
    out = {"path": path, "start": None, "samples": [], "pressure": [], "end": None, "bad": 0}
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for ln, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                out["bad"] += 1
                continue
            if not isinstance(rec, dict) or "type" not in rec:
                out["bad"] += 1
                continue
            kind = rec.get("type")
            if kind == "session_start":
                out["start"] = rec
            elif kind == "sample":
                out["samples"].append(rec)
            elif kind == "memory_pressure":
                out["pressure"].append(rec)
            elif kind == "session_end":
                out["end"] = rec
    out["bad_lines"] = out["bad"]
    return out


def _vals(samples, key):
    v = []
    for s in samples:
        x = s.get(key)
        if isinstance(x, (int, float)) and math.isfinite(x):
            v.append(float(x))
    return v


def _mean(v):
    return sum(v) / len(v) if v else None


def _median(v):
    if not v:
        return None
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def _min(v):
    return min(v) if v else None


def _max(v):
    return max(v) if v else None


def summarize(side):
    """Métricas agregadas de um lado (dict parse_log)."""
    s = side["samples"]
    start, end = side["start"], side["end"]
    m = {"n_samples": len(s), "n_bad_lines": side["bad"], "n_pressure": len(side["pressure"])}
    m["title_id"] = (start or {}).get("title_id")
    m["sdk"] = (start or {}).get("sdk")
    m["abi"] = (start or {}).get("abi")
    m["version"] = (start or {}).get("version")
    m["commit"] = (start or {}).get("commit")
    m["model"] = (start or {}).get("model")
    dur = (end or {}).get("duration_ms")
    if not isinstance(dur, (int, float)) and s:
        dur = s[-1].get("t_ms")
    m["duration_s"] = (dur / 1000.0) if isinstance(dur, (int, float)) else None
    m["present_fps_mean"] = _mean(_vals(s, "present_fps"))
    m["native_fps_mean"] = _mean(_vals(s, "native_fps"))
    m["frame_med_ms_med"] = _median(_vals(s, "median_ms"))
    m["p95_ms_worst"] = _max(_vals(s, "p95_ms"))
    m["one_low_min"] = _min(_vals(s, "one_percent_low_fps"))
    m["stutter_mean"] = _mean(_vals(s, "stutter_rate_pct"))
    m["stutter_max"] = _max(_vals(s, "stutter_rate_pct"))
    m["cpu_mean"] = _mean(_vals(s, "process_cpu_pct"))
    m["pss_mean"] = _mean(_vals(s, "process_pss_kb"))
    pss = _vals(s, "process_pss_kb")
    m["pss_last"] = pss[-1] if pss else None
    m["gpu_mean"] = _mean(_vals(s, "gpu_ms"))
    m["thermal_max"] = _max(_vals(s, "thermal_status"))
    m["headroom_min"] = _min(_vals(s, "thermal_headroom"))
    # bateria: % consumido por hora (se houver dois extremos) e µAh/h
    bp = _vals(s, "battery_pct")
    if len(bp) >= 2 and m["duration_s"]:
        m["drain_pct_per_h"] = max(0.0, (bp[0] - bp[-1])) / (m["duration_s"] / 3600.0)
    else:
        m["drain_pct_per_h"] = None
    m["battery_plugged"] = any(s2.get("battery_plugged") for s2 in s)
    return m


def mannwhitney(xs, ys):
    """U de Mann-Whitney, aproximação normal com correção de empates. Devolve (z, p) ou None."""
    n1, n2 = len(xs), len(ys)
    if n1 < 2 or n2 < 2:
        return None
    tagged = sorted([(float(v), 0) for v in xs] + [(float(v), 1) for v in ys])
    vals = [v for v, _ in tagged]
    N = n1 + n2
    ranks = [0.0] * N
    i = 0
    while i < N:
        j = i
        while j + 1 < N and vals[j + 1] == vals[i]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[k] = avg
        i = j + 1
    r1 = sum(ranks[k] for k in range(N) if tagged[k][1] == 0)
    u1 = r1 - n1 * (n1 + 1) / 2.0
    mu = n1 * n2 / 2.0
    cnt = Counter(vals)
    tie = sum(c ** 3 - c for c in cnt.values())
    var = (n1 * n2 / 12.0) * ((N + 1) - (tie / (N * (N - 1)) if N > 1 else 0))
    if var <= 0:
        return (0.0, 1.0)
    z = (u1 - mu) / math.sqrt(var)
    p = math.erfc(abs(z) / math.sqrt(2.0))
    return z, p


def _per_sample_series(side, key):
    return _vals(side["samples"], key)


def compare(a_side, b_side, label_a="A", label_b="B"):
    """Compara dois lados parseados; devolve um dict de relatório."""
    a, b = summarize(a_side), summarize(b_side)
    rep = {"label_a": label_a, "label_b": label_b, "a": a, "b": b, "metrics": {}, "tests": {}, "warnings": []}
    if a["title_id"] and b["title_id"] and a["title_id"] != b["title_id"]:
        rep["warnings"].append(f"title_id diferentes: {label_a}={a['title_id']} vs {label_b}={b['title_id']} — não é a mesma comparação")
    if a["sdk"] != b["sdk"] or a["abi"] != b["abi"]:
        rep["warnings"].append(f"Android/ABI diferentes: {a['sdk']}/{a['abi']} vs {b['sdk']}/{b['abi']}")
    if min(a["n_samples"], b["n_samples"]) < 10:
        rep["warnings"].append("amostras de menos (<10 por lado) — veredicto pouco confiável")
    if a["battery_plugged"] != b["battery_plugged"]:
        rep["warnings"].append("um lado estava na tomada e o outro não — a bateria não é comparável")
    for name, (higher, rotulo, un) in METRICS.items():
        va, vb = a.get(name), b.get(name)
        ent = {"label": rotulo, "unit": un, "a": va, "b": vb, "delta": None, "pct": None, "winner": None}
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            ent["delta"] = vb - va
            if va != 0:
                ent["pct"] = 100.0 * (vb - va) / abs(va)
            # a difference below 2% of the larger value is a tie: noise, not a win
            eps = 0.02 * max(abs(va), abs(vb), 1e-9)
            if abs(vb - va) <= eps:
                ent["winner"] = None
            else:
                better = (vb > va) if higher else (vb < va)
                ent["winner"] = label_b if better else label_a
        rep["metrics"][name] = ent
    for name, key in TESTED.items():
        res = mannwhitney(_per_sample_series(a_side, key), _per_sample_series(b_side, key))
        if res:
            rep["tests"][name] = {"z": res[0], "p": res[1], "n_a": len(_per_sample_series(a_side, key)),
                                  "n_b": len(_per_sample_series(b_side, key))}
    # veredicto nas primárias (com significância quando testada)
    wins = Counter()
    for name in PRIMARY:
        ent = rep["metrics"].get(name)
        if not ent or ent["winner"] is None:
            continue
        if name in rep["tests"] and rep["tests"][name]["p"] >= 0.05:
            continue  # diferença não significante: não pontua
        wins[ent["winner"]] += 1
    rep["wins"] = dict(wins)
    if wins.most_common() and wins.most_common()[0][1] > 0:
        top = wins.most_common()[0]
        if len(wins) > 1 and top[1] == wins.most_common()[1][1]:
            rep["verdict"] = "empate técnico nas métricas primárias significantes"
        else:
            rep["verdict"] = f"{top[0]} é melhor nas métricas primárias significantes ({top[1]}/{len(PRIMARY)})"
    else:
        rep["verdict"] = "sem diferença clara nas primárias"
    return rep


def fmt_num(x, un=""):
    if x is None:
        return "—"
    if isinstance(x, float):
        if abs(x) >= 1000:
            return f"{x:,.0f}{un}"
        return f"{x:.2f}{un}"
    return f"{x}{un}"


def render(rep, quiet=False):
    la, lb = rep["label_a"], rep["label_b"]
    out = []
    for w in rep["warnings"]:
        out.append(f"⚠  {w}")
    out.append(f"{'métrica':<38}{la:>16}{lb:>16}{'Δ':>14}")
    out.append("-" * 84)
    for name, ent in rep["metrics"].items():
        t = rep["tests"].get(name)
        p = f"  (p={t['p']:.3f})" if t else ""
        sig = (name not in rep["tests"]) or (t and t["p"] < 0.05)
        star = " *" if (ent["winner"] and sig) else ""
        out.append(f"{ent['label']:<38}{fmt_num(ent['a'], ent['unit']):>16}{fmt_num(ent['b'], ent['unit']):>16}"
                   f"{fmt_num(ent['delta'], ent['unit']):>14}{star}{p}")
    out.append("-" * 84)
    out.append(f"amostras: {rep['a']['n_samples']} vs {rep['b']['n_samples']} | "
               f"linhas ruins: {rep['a']['n_bad_lines']} vs {rep['b']['n_bad_lines']} | "
               f"duração: {fmt_num(rep['a']['duration_s'], 's')} vs {fmt_num(rep['b']['duration_s'], 's')}")
    out.append(f"VEREDICTO: {rep['verdict']}   (* = vencedor da métrica; p de Mann-Whitney quando testada)")
    if not quiet:
        va = {k: rep["a"].get(k) for k in ("version", "commit", "model", "sdk", "abi")}
        vb = {k: rep["b"].get(k) for k in ("version", "commit", "model", "sdk", "abi")}
        out.append(f"{la}: {va}")
        out.append(f"{lb}: {vb}")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compara dois logs master-*.jsonl (N26).")
    ap.add_argument("log_a")
    ap.add_argument("log_b")
    ap.add_argument("--label-a", default="A")
    ap.add_argument("--label-b", default="B")
    ap.add_argument("--json", action="store_true", help="saída em JSON")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    try:
        a_side = parse_log(args.log_a)
        b_side = parse_log(args.log_b)
    except OSError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 1
    if not a_side["samples"] or not b_side["samples"]:
        print("erro: um dos lados não tem amostras de 'sample'", file=sys.stderr)
        return 2
    rep = compare(a_side, b_side, args.label_a, args.label_b)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1, default=str))
    else:
        print(render(rep, args.quiet))
    return 0


if __name__ == "__main__":
    sys.exit(main())
