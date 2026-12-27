#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""I75 — Bisect assistido: que commit piorou algo?

Metade a metade nos commits de um intervalo, cada commit num APK seu
(`-PnxAppId=bs-<abrev>` no mesmo build.gradle, então cada APK tem os seus
próprios dados no aparelho e nenhum sobrescreve o outro), cada APK corrido
no telefone pelo mesmo cenário scriptado (o de ab_compare.py, C21), e a
telemetria comparada com o comparador de logs mestres (N26). O commit que
piora além do limiar é o primeiro suspeito; o relatório nomeia o par
(bom, ruim) e o primeiro suspeito.

Como roda (por commit):
    1.  git worktree add --detach <dir>/wt-<abrev> <commit>  (o
        repositório principal nem muda de branch)
    2.  cd android/app && ./gradlew --no-daemon -PnxApp=peanuts
        -PnxAppId=bs-<abrev> [-PnxPackStage=…] [-PnxGames=…] apk
        → android/app/out/nxnative-android-bs-<abrev>.apk
    3.  adb install -r <apk>
    4.  o cenário de ab_compare.py neste pacote: grava files/env-<título>.txt
        com o DM_KEYS do cenário (--keys), am start, espera do master-*.jsonl
        novo, --seconds, force-stop, adb pull do log
    5.  adb uninstall do pacote (--keep-installed deixa os de teste no
        aparelho; sem ele, cada commit sai do aparelho ao acabar)

A busca:
    - commits de --from..--to (git rev-list --reverse, o mais antigo
      primeiro; --from fica de fora, como no git);
    - o commit mais antigo do intervalo é a referência (roda-se primeiro;
      um build que falha aquipara o bisect: sem referência não há o que
      comparar — exit 2);
    - o commit mais novo roda em seguida: se ele não piorou que a
      referência além de --worse %, o intervalo está limpo (exit 0) —
      nada no caminho piorou o que o mais novo tem;
    - senão, bisect clássico (git bisect) entre a referência (boa) e o
      mais novo (ruim): roda-se o commit do meio; se ele piorou que a
      referência além de --worse %, o suspeito está na metade mais nova
      (hi = mid); senão, na metade mais velha (lo = mid). Vale a
      suposição de monotonicidade do bisect. Cada commit roda --reps
      vezes (alternadas com --cooldown entre elas, como o ab_compare) e
      vale a mediana das reps;
    - "piorou" na métrica de --metric (a mesma do N26): nas que "maior é
      melhor" (fps), ruim é abaixo de (1 - worse/100)× a referência; nas
      outras (p95, CPU, RAM…), acima de (1 + worse/100)×;
    - um commit que não builda ou não corre conta como ruim (o bisect desce
      para o lado bom: um build quebrado no meio aparece como primeiro
      suspeito);
    - sem nenhum commit piorando além do limiar: "nenhum commit piorou" e
      exit 0; com diferença: o primeiro suspeito e o par (bom, ruim) no
      report e na tela, exit 3;
    - --resume <report.json> recomeça de onde parou: os passos já rodados
      (com os logs em --out) valem, só os faltantes rodam.

Uso:
    python3 peanuts/scripts/bisect_commits.py --title 040074A01BF12000 \
        --game /storage/emulated/0/Switch2/DonkeyKongBananza \
        --from v0.1.7 --to HEAD [--metric present_fps_mean --worse 10] \
        [--keys '15:A*38/2'] [--seconds 120] [--reps 1] [--cooldown 90] \
        [--pack-stage DIR] [--games ID,ID] [--serial SERIAL] [--user N] \
        [--save CAMINHO] [--package dev.nxnative.android] [--out DIR] \
        [--resume report.json] [--keep-installed] [--keep-apks] [--dry-run]

Saída: --out (padrão bisect-<título>-<data-hora>/) com o log mestre de cada
corrida (<abrev>-<n>.jsonl), steps.tsv e report.md/report.json; na tela o
plano, o progresso e o veredicto. Com --keep-apks os APKs ficam em
--out/apk/. --dry-run imprime o plano (commits, comandos) e não toca em
nada.

Códigos de saída: 0 nenhum commit piorou além do limiar (ou --dry-run);
1 entrada inválida (git/adb ausentes, intervalo vazio, métrica errada,
--from não é um commit); 2 a referência falhou e o bisect não pôde
decidir (o report diz qual); 3 achou: o primeiro suspeito está no report.

Só biblioteca padrão. Precisa de git e (para correr no aparelho) do adb no
PC; o jogo precisa estar adicionado a cada APK de teste (o --game é o
caminho do dump no aparelho, o mesmo para todos: cada bs-<abrev> tem os
seus dados, então o jogo é adicionado uma vez por APK — o runner de teste
finge isso). Os APKs de teste são do mesmo build.gradle do repositório
(-PnxApp=peanuts), então o pack stage (--pack-stage) vale para todos.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ab = _load('ab_compare', HERE / 'ab_compare.py')
cml = _load('compare_master_logs', HERE / 'compare_master_logs.py')

SLEEP = time.sleep          # injetável nos testes (peanuts/tests/test_bisect.py)
RUNNER_FACTORY = None       # (args, ctx) -> runner; None = o de adb de verdade
DEFAULT_PACKAGE = 'dev.nxnative.android'
# métricas em que "maior é melhor" (as do N26): piorar é cair
HIGHER_IS_BETTER = {name: v[0] for name, v in cml.METRICS.items()}


class BisectError(Exception):
    """Erro com código de saída próprio (1 = entrada, 2 = passo falhou)."""

    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


def q(s):
    return ab.q(s)


def env_text(tag, dm_keys):
    """O texto do env-<título>.txt de um passo: cabeçalho e, com --keys, a linha DM_KEYS do cenário."""
    lines = [f'# gravado por peanuts/scripts/bisect_commits.py (I75): {tag}']
    if dm_keys:
        lines.append(f'DM_KEYS={dm_keys}')
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------- git


def git(args, cwd=None, timeout=180):
    p = subprocess.run(['git'] + args, cwd=cwd, capture_output=True, timeout=timeout)
    if p.returncode != 0:
        err = (p.stderr or b'').decode('utf-8', 'replace').strip()
        raise BisectError(f'git {" ".join(args[:2])}… deu {p.returncode}: {err[:300]}')
    return p.stdout.decode('utf-8', 'replace')


def rev_parse(rev, cwd=None):
    """O SHA de uma revisão (um commit; --verify --quiet: vazio quando não é)."""
    out = git(['rev-parse', '--verify', '--quiet', rev + '^{commit}'], cwd=cwd).strip()
    if not out:
        raise BisectError(f'{rev} não é um commit')
    return out


def commits_between(frm, to, cwd=None):
    """Os commits de frm..to (frm fica de fora), do mais antigo ao mais novo."""
    out = git(['rev-list', '--reverse', f'{frm}..{to}'], cwd=cwd)
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def short(sha):
    return sha[:10]


# ---------------------------------------------------------------- o passo: build + install + corrida


def build_apk(commit, workdir, out_apk, pack_stage=None, games=None, extra=None, log=print):
    """Um APK do commit: git worktree add --detach, gradlew -PnxAppId=bs-<abrev> apk, copia o APK para out_apk.

    Devolve o caminho do APK; BisectError(code 2) quando o build falha ou não
    produce o APK. O worktree fica em <workdir>/wt-<abrev>."""
    abrev = short(commit)
    wt = Path(workdir) / f'wt-{abrev}'
    if not (wt / 'android' / 'app' / 'build.gradle').is_file():
        git(['worktree', 'add', '--detach', str(wt), commit])
    apk_name = f'nxnative-android-bs-{abrev}.apk'
    cmd = ['./gradlew', '--no-daemon', '-PnxApp=peanuts', f'-PnxAppId=bs-{abrev}']
    if pack_stage:
        cmd.append(f'-PnxPackStage={pack_stage}')
    if games:
        cmd.append(f'-PnxGames={games}')
    cmd += (extra or []) + ['apk']
    log(f'[build] {abrev}: (cd android/app && {" ".join(cmd)})')
    p = subprocess.run(cmd, cwd=str(wt / 'android' / 'app'), capture_output=True, text=True, timeout=3600)
    if p.returncode != 0:
        tail = ((p.stdout or '') + (p.stderr or ''))[-2000:]
        raise BisectError(f'build de {abrev} falhou:\n{tail}', 2)
    src = wt / 'android' / 'app' / 'out' / apk_name
    if not src.is_file():
        raise BisectError(f'build de {abrev} não produziu {apk_name}', 2)
    out_apk = Path(out_apk)
    out_apk.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, out_apk)
    return out_apk


class AdbRunner:
    """O aparelho, atrás de poucos métodos (os testes trocam por um falso com a mesma cara): install, o cenário de ab_compare, uninstall."""

    def __init__(self, serial=None, package=DEFAULT_PACKAGE, dry=False):
        self.dev = ab.AdbDevice(serial)
        self.package = package
        self.dry = dry

    def wait(self, timeout=60):
        self.dev.wait_for_device(timeout=timeout)

    def install(self, apk):
        self.dev._run(['install', '-r', str(apk)], timeout=900)

    def uninstall(self):
        self.dev._run(['uninstall', self.package], timeout=120)

    def add_game(self, game):
        """O jogo adicionado a este pacote de teste (uma vez por APK: cada bs-<abrev> tem os seus dados).

        O aplicativo de teste adiciona o jogo pelo intent (o mesmo do am
        start do cenário): --es game <caminho> sem --ez run, que só adiciona.
        Um APK reinstalado por cima (install -r) mantém o jogo; um novo
        bs-<abrev> não tem, então adiciona-se aqui."""
        self.dev.shell(f'am start -n {q(self.package + "/.MainActivity")} --es game {q(game)}')

    def run_scenario(self, ctx, seconds, boot_timeout, outdir, tag):
        """Uma corrida do cenário (o de ab_compare.py) neste pacote: o env com o DM_KEYS do cenário, am start --ez run,
        espera do master-*.jsonl novo, seconds, force-stop, pull do log. Devolve o caminho do log puxado.

        O commit do passo é ctx['commit'] (o runner o põe antes de cada corrida): o log puxado sai com o SHA
        completo no nome, para o resume saber a que commit cada log pertence."""
        sha = ctx.get('commit') or tag
        files_dir = f'/storage/emulated/0/Android/data/{self.package}/files'
        logs_dir = files_dir + '/logs'
        env_remote = f'{files_dir}/env-{ctx["title"]}.txt'
        env_local = Path(outdir) / f'env-{tag}.txt'
        env_local.write_text(env_text(tag, ctx['dm_keys']), encoding='utf-8')
        self.dev.force_stop(self.package)
        SLEEP(1)
        self.dev.mkdir(files_dir)
        self.dev.mkdir(logs_dir)
        before = set(self.dev.ls(logs_dir + '/master-*.jsonl'))
        self.dev.push(env_local, env_remote)
        self.dev.chmod(env_remote)
        self.dev.am_start(self.package, ctx['game'], save=ctx.get('save'), user=ctx.get('user'))
        deadline = time.monotonic() + boot_timeout
        new = []
        while time.monotonic() < deadline:
            SLEEP(2)
            now = set(self.dev.ls(logs_dir + '/master-*.jsonl'))
            new = sorted(now - before)
            if new:
                break
        if not new:
            raise BisectError(f'{tag}: nenhum master-*.jsonl novo em {boot_timeout} s (o jogo não started? o caminho do --game?)', 2)
        SLEEP(seconds)
        self.dev.force_stop(self.package)
        log_local = Path(outdir) / f'{sha}.jsonl'
        self.dev.pull(new[-1], str(log_local))
        return log_local


# ---------------------------------------------------------------- a decisão


def metric_key(metric):
    if metric not in HIGHER_IS_BETTER:
        raise BisectError(f'métrica {metric} não é do comparador (N26): {", ".join(sorted(HIGHER_IS_BETTER))}')
    return metric


def worse_than(base, value, metric, worse_pct):
    """value piorou que base além de worse_pct? (maior-é-melhor: value < base×(1-w/100); o resto: value > base×(1+w/100))."""
    metric_key(metric)
    if base is None or value is None:
        return False
    factor = 1 - worse_pct / 100.0 if HIGHER_IS_BETTER[metric] else 1 + worse_pct / 100.0
    return value < base * factor if HIGHER_IS_BETTER[metric] else value > base * factor


def median(xs):
    s = sorted(x for x in xs if x is not None)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


# ---------------------------------------------------------------- o bisect


def bisect(commits, run_commit, metric, worse_pct, log=print):
    """O bisect em si: run_commit(commit) → {'ok': bool, 'value': métrica ou None, 'error': str ou None}.

    O caminho (git bisect, com a referência no começo do intervalo):
      1. o commit mais antigo é a referência e roda primeiro; sem ele não
         há o que comparar (falhar aqui é 'stuck', exit 2);
      2. o commit mais novo roda em seguida: se ele não piorou que a
         referência além do limiar, o intervalo está limpo ('clean', exit
         0) — nada no caminho piorou o que o mais novo tem;
      3. senão, bisect clássico entre a referência (boa, commits[0]) e o
         mais novo (ruim, commits[-1]): roda-se o do meio; piorou, o
         suspeito está na metade mais nova (hi = mid); não piorou, na mais
         velha (lo = mid). Ao fim lo é o último bom conhecido e lo+1 o
         primeiro suspeito ('found', exit 3).

    Vale a suposição de monotonicidade do bisect: um commit ruim faz o
    bisect descer para o lado ruim, mesmo que um commit mais novo tenha
    recuperado (o relatório diz os dois commits para correr de novo). Um
    commit que não builda ou não corre conta como ruim. Devolve
    (steps, verdict, first_bad, good_commit): os passos na ordem em que
    rodaram (a referência e o mais novo incluídos)."""
    steps = []
    if not commits:
        return steps, 'clean', None, None
    first = run_commit(commits[0])
    steps.append({'commit': commits[0], **first})
    if not first['ok'] or first['value'] is None:
        return steps, 'stuck', commits[0], None
    if len(commits) == 1:
        return steps, 'clean', None, commits[0]
    last = run_commit(commits[-1])
    steps.append({'commit': commits[-1], **last})
    if last['ok'] and last['value'] is not None and not worse_than(first['value'], last['value'], metric, worse_pct):
        return steps, 'clean', None, commits[-1]
    lo, hi = 0, len(commits) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        res = run_commit(commits[mid])
        steps.append({'commit': commits[mid], **res})
        if not res['ok'] or res['value'] is None or worse_than(first['value'], res['value'], metric, worse_pct):
            hi = mid
        else:
            lo = mid
    return steps, 'found', commits[hi], commits[lo]


# ---------------------------------------------------------------- o runner de verdade


def make_runner(args, ctx):
    """O passo de um commit com adb de verdade: build (worktree + gradlew), install, o jogo adicionado, o cenário, uninstall."""

    def run(commit):
        abrev = short(commit)
        step = {'commit': commit, 'abrev': abrev, 'ok': False, 'value': None, 'error': None, 'logs': [], 'reps': []}
        try:
            apk = Path(ctx['outdir']) / 'apk' / f'bs-{abrev}.apk' if args.keep_apks else Path(ctx['workdir']) / f'bs-{abrev}.apk'
            build_apk(commit, ctx['workdir'], apk, pack_stage=args.pack_stage, games=args.games, log=ctx['log'])
            runner = ctx['runner']
            runner.install(apk)
            runner.add_game(ctx['game'])
            ctx['commit'] = commit   # o log puxado sai com o SHA completo no nome
            for k in range(1, args.reps + 1):
                if k > 1 and args.cooldown:
                    ctx['log'](f'[cooldown] {args.cooldown} s…')
                    SLEEP(args.cooldown)
                log_path = runner.run_scenario(ctx, args.seconds, args.boot_timeout, Path(ctx['outdir']), f'{abrev}-{k}')
                side, m = ab.run_metrics(str(log_path))
                if not side['samples']:
                    raise BisectError(f'{abrev} corrida {k}: o log não tem amostras (o jogo crashed no caminho?)', 2)
                step['logs'].append(str(log_path))
                step['reps'].append(m.get(args.metric))
            step['value'] = median(step['reps'])
            step['ok'] = step['value'] is not None
            if not args.keep_installed:
                runner.uninstall()
            if not args.keep_apks:
                apk.unlink(missing_ok=True)
        except BisectError as e:
            step['error'] = str(e)
            step['ok'] = False
        except subprocess.TimeoutExpired:
            step['error'] = f'{abrev}: um passo expirou (build? adb?)'
            step['ok'] = False
        return step

    return run


# ---------------------------------------------------------------- resume e relatório


def load_resume(path):
    """Um report.json de uma corrida anterior: os passos já rodados (com os logs em --out) valem."""
    p = Path(path)
    if not p.is_file():
        raise BisectError(f'--resume: {p} não existe')
    try:
        rep = json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise BisectError(f'--resume: {p} não dá para ler: {e}') from None
    steps = rep.get('steps') or []
    out = []
    for s in steps:
        logs = [l for l in (s.get('logs') or []) if Path(l).is_file()]
        out.append({'commit': s['commit'], 'abrev': s.get('abrev') or short(s['commit']), 'ok': bool(s.get('ok')),
                    'value': s.get('value'), 'error': s.get('error'), 'logs': logs, 'reps': s.get('reps') or []})
    return rep, out


def steps_tsv(steps, metric, worse_pct):
    head = f'# commits na ordem em que rodaram; a referência é a primeira ({metric}, piorar além de {worse_pct}%)\n'
    head += 'commit\tabrev\tok\tvalor\treps\tlogs\terro\n'
    lines = [head]
    for s in steps:
        lines.append('\t'.join([s['commit'], s.get('abrev', short(s['commit'])), 'yes' if s['ok'] else 'no',
                                '' if s['value'] is None else f"{s['value']:.4g}",
                                ','.join('' if v is None else f'{v:.4g}' for v in s.get('reps') or []) or '—',
                                ' '.join(Path(l).name for l in s.get('logs') or []) or '—',
                                (s.get('error') or '').replace('\n', ' ')[:200]]) + '\n')
    return ''.join(lines)


def build_report(ctx, steps, verdict, first_bad, good_commit, metric, worse_pct):
    base = steps[0] if steps else None
    out = ['# Bisect assistido (I75)', '']
    out.append(f'- intervalo: `{ctx["frm"]}..{ctx["to"]}` ({len(ctx["commits"])} commits), referência: `{short(base["commit"]) if base else "?"}`')
    out.append(f'- cenário: {ctx["title"]} em `{ctx["game"]}`, {ctx["seconds"]} s'
               + (f', DM_KEYS `{ctx["dm_keys"]}`' if ctx['dm_keys'] else ''))
    out.append(f'- métrica: `{metric}` (maior é melhor: {HIGHER_IS_BETTER.get(metric)}), piorar além de {worse_pct}%')
    out.append(f'- reps por commit: {ctx["reps"]}, cooldown {ctx["cooldown"]} s')
    out.append('')
    out.append('## Passos')
    out.append('')
    out.append('| commit | abrev | ok | valor (mediana) | reps | erro |')
    out.append('|---|---|---|---|---|---|')
    for s in steps:
        out.append(f'| {s["commit"][:12]} | {s.get("abrev", short(s["commit"]))} | {"sim" if s["ok"] else "não"} | '
                   f'{"—" if s["value"] is None else f"{s['value']:.4g}"} | '
                   f'{", ".join("—" if v is None else f"{v:.4g}" for v in s.get("reps") or []) or "—"} | {(s.get("error") or "").replace(chr(10), " ")[:120]} |')
    out.append('')
    out.append('## Veredicto')
    out.append('')
    if verdict == 'clean':
        out.append(f'Nenhum commit piorou `{metric}` além de {worse_pct}% em relação à referência `{short(base["commit"]) if base else "?"}`.')
    elif verdict == 'stuck':
        out.append(f'A referência `{short(base["commit"]) if base else "?"}` falhou (build ou corrida): sem referência não há o que comparar. '
                   'Corrija o build dela (ou escolha outro --from) e rode de novo (--resume vale).')
    else:
        bad = next((s for s in steps if s['commit'] == first_bad), None)
        out.append(f'O primeiro suspeito é `{first_bad}` ({short(first_bad)}), logo depois do último bom `{good_commit}` ({short(good_commit)}).')
        if bad is not None and base['value'] is not None:
            out.append(f'- `{metric}`: referência {base["value"]:.4g}' + (f', suspeito {bad["value"]:.4g}' if bad['value'] is not None else ' (falhou)'))
        out.append(f'- rode de novo com `--from {good_commit} --to {first_bad}` para afunilar, ou veja os logs em `{ctx["outdir"]}`.')
    out.append('')
    out.append('Cuidados: cada APK de teste tem os seus próprios dados (`-PnxAppId=bs-<abrev>`); o jogo é adicionado a cada um antes de correr. '
               'O telefone esquenta: `--cooldown` generoso e os dois lados na mesma condição de tomada. Um commit que não builda conta como ruim.')
    return '\n'.join(out) + '\n'


def plan_lines(ctx, commits):
    out = ['plano (nada toca no aparelho nem no repositório):', '']
    out.append(f'  commits de {ctx["frm"]}..{ctx["to"]}: {len(commits)}')
    for c in commits[:12]:
        out.append(f'    {short(c)}  {c[:40]}')
    if len(commits) > 12:
        out.append(f'    … e mais {len(commits) - 12}')
    out.append('')
    out.append('  por commit:')
    out.append(f'    git worktree add --detach <workdir>/wt-<abrev> <commit>')
    out.append(f'    (cd android/app && ./gradlew --no-daemon -PnxApp=peanuts -PnxAppId=bs-<abrev>'
               + (f' -PnxPackStage={ctx["pack_stage"]}' if ctx['pack_stage'] else '')
               + (f' -PnxGames={ctx["games"]}' if ctx['games'] else '') + ' apk)')
    out.append('    adb install -r out/nxnative-android-bs-<abrev>.apk')
    out.append('    o cenário de ab_compare.py: env-<título>.txt com o DM_KEYS do cenário, am start --ez run, espera do log, '
               f'{ctx["seconds"]} s, force-stop, pull')
    out.append('    adb uninstall (sem --keep-installed)')
    out.append('')
    out.append(f'  bisect: referência = o commit mais antigo; o mais novo em seguida (bom = intervalo limpo); senão, bisect clássico '
               f'até o primeiro commit que piora `{ctx["metric"]}` além de {ctx["worse"]}% (mediana de {ctx["reps"]} reps, cooldown {ctx["cooldown"]} s)')
    return '\n'.join(out)


# ---------------------------------------------------------------- main


def main(argv=None):
    ap = argparse.ArgumentParser(description='Bisect assistido (I75): que commit piorou algo? Metade a metade nos commits, cada um num APK seu, corrido no telefone pelo mesmo cenário.',
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--title', required=True, help='o ID do jogo (como em dm/games/<id>/): nomeia o env-<id>.txt')
    ap.add_argument('--game', required=True, help='o caminho do jogo NO APARELHO (o mesmo para todos os APKs de teste)')
    ap.add_argument('--from', dest='frm', required=True, help='o commit de onde se parte (fica de fora, como no git)')
    ap.add_argument('--to', dest='to', default='HEAD', help='o commit até onde (padrão HEAD)')
    ap.add_argument('--metric', default='present_fps_mean', help='a métrica do N26 a comparar (padrão present_fps_mean): ' + ', '.join(sorted(HIGHER_IS_BETTER)))
    ap.add_argument('--worse', type=float, default=10.0, help='quanto piorar em %% (além disso o commit é suspeito; padrão 10)')
    ap.add_argument('--keys', default='', help='os passos DM_KEYS do cenário (a mesma linha em todo commit)')
    ap.add_argument('--seconds', type=int, default=120, help='duração do cenário depois que o jogo started (padrão 120)')
    ap.add_argument('--reps', type=int, default=1, help='corridas por commit, com --cooldown entre elas (padrão 1)')
    ap.add_argument('--cooldown', type=int, default=90, help='segundos entre as reps, para o calor assentar (padrão 90)')
    ap.add_argument('--boot-timeout', type=int, default=120, help='segundos esperando o log mestre novo depois do am start (padrão 120)')
    ap.add_argument('--save', default=None, help='o caminho do save NO APARELHO (--es save), igual em todo commit')
    ap.add_argument('--serial', default=None, help='o serial do adb (-s)')
    ap.add_argument('--user', default=None, help='o usuário do am start (--user N), se o aparelho precisar')
    ap.add_argument('--package', default=DEFAULT_PACKAGE, help=f'o pacote base do aplicativo (padrão {DEFAULT_PACKAGE}; cada commit sai com -PnxAppId=bs-<abrev>)')
    ap.add_argument('--pack-stage', default=None, help='o pack stage do Android (android/ondevice/build.sh), igual para todos os APKs')
    ap.add_argument('--games', default=None, help='-PnxGames=<id>,<id> para o build (menor APK); padrão: todos do gradle.properties')
    ap.add_argument('--out', default=None, help='a pasta de saída (padrão bisect-<título>-<data-hora>/ no diretório atual)')
    ap.add_argument('--workdir', default=None, help='a pasta dos worktrees e dos APKs (padrão <out>/work)')
    ap.add_argument('--resume', default=None, help='um report.json de uma corrida anterior: os passos já rodados valem, só os faltantes rodam')
    ap.add_argument('--keep-installed', action='store_true', help='não desinstala os APKs de teste do aparelho no fim')
    ap.add_argument('--keep-apks', action='store_true', help='guarda os APKs em <out>/apk/ (padrão: apagados depois de cada commit)')
    ap.add_argument('--dry-run', action='store_true', help='imprime o plano e não toca no repositório nem no aparelho')
    args = ap.parse_args(argv)

    if args.seconds <= 0 or args.reps < 1 or args.cooldown < 0 or args.boot_timeout < 10 or args.worse < 0:
        print('erro: --seconds > 0, --reps >= 1, --cooldown >= 0, --boot-timeout >= 10 e --worse >= 0', file=sys.stderr)
        return 1
    if '\n' in args.keys or '\r' in args.keys:
        print('erro: --keys não pode ter quebra de linha', file=sys.stderr)
        return 1
    try:
        metric_key(args.metric)
    except BisectError as e:
        print(f'erro: {e}', file=sys.stderr)
        return 1
    if shutil.which('git') is None:
        print('erro: o git não está no PATH', file=sys.stderr)
        return 1

    try:
        frm = rev_parse(args.frm, cwd=os.getcwd())
        to = rev_parse(args.to, cwd=os.getcwd())
        commits = commits_between(frm, to, cwd=os.getcwd())
    except BisectError as e:
        print(f'erro: {e}', file=sys.stderr)
        return 1
    if not commits:
        print(f'erro: {args.frm}..{args.to} não tem commits', file=sys.stderr)
        return 1

    outdir = Path(args.out) if args.out else Path.cwd() / f'bisect-{args.title}-{time.strftime("%Y%m%d-%H%M%S")}'
    workdir = Path(args.workdir) if args.workdir else outdir / 'work'
    ctx = {'title': args.title, 'game': args.game, 'frm': args.frm, 'to': args.to, 'commits': commits,
           'dm_keys': args.keys,   # os passos DM_KEYS do cenário: a mesma linha em todo commit
           'seconds': args.seconds, 'reps': args.reps, 'cooldown': args.cooldown,
           'boot_timeout': args.boot_timeout, 'outdir': str(outdir), 'workdir': str(workdir),
           'metric': args.metric, 'worse': args.worse, 'pack_stage': args.pack_stage, 'games': args.games,
           'log': lambda m: print(m, flush=True) and None or None}

    if args.dry_run:
        print(plan_lines(ctx, commits))
        return 0

    if shutil.which('adb') is None:
        print('erro: o adb não está no PATH (Android platform-tools)', file=sys.stderr)
        return 1

    outdir.mkdir(parents=True, exist_ok=True)
    workdir.mkdir(parents=True, exist_ok=True)
    # --resume: os passos de um report.json anterior valem (o commit já tem
    # valor e logs em --out); o caminho do bisect é o mesmo, só que esses
    # commits não rodam de novo. A lista de commits não muda: a referência e
    # o mais novo continuam onde estão.
    resume_by_commit = {}
    if args.resume:
        try:
            _rep, resume_steps = load_resume(args.resume)
        except BisectError as e:
            print(f'erro: {e}', file=sys.stderr)
            return 1
        resume_by_commit = {s['commit']: s for s in resume_steps}
        ctx['log'](f'[resume] {len(resume_by_commit)} passos já rodados valem; o bisect corre só os faltantes')

    runner = (RUNNER_FACTORY(args, ctx) if RUNNER_FACTORY else AdbRunner(args.serial, args.package))
    ctx['runner'] = runner
    try:
        runner.wait()
    except ab.AbError as e:
        print(f'erro: {e}', file=sys.stderr)
        return 1

    def run_commit(commit):
        old = resume_by_commit.get(commit)
        if old is not None:
            ctx['log'](f'[passo] {short(commit)}: vale do resume '
                       f'({args.metric} = {"—" if old["value"] is None else f"{old['value']:.4g}"})')
            return old
        step = make_runner(args, ctx)(commit)
        ctx['log'](f'[passo] {short(commit)}: {"ok" if step["ok"] else "falhou"} '
                   f'({args.metric} = {"—" if step["value"] is None else f"{step['value']:.4g}"})'
                   + (f' — {step["error"]}' if step['error'] else ''))
        return step

    steps, verdict, first_bad, good_commit = bisect(commits, run_commit, args.metric, args.worse, log=ctx['log'])
    all_steps = steps

    (outdir / 'steps.tsv').write_text(steps_tsv(all_steps, args.metric, args.worse), encoding='utf-8')
    report = {
        'tool': 'peanuts/scripts/bisect_commits.py (I75)',
        'date': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'title': args.title, 'game': args.game, 'from': args.frm, 'to': args.to, 'from_sha': frm, 'to_sha': to,
        'scenario': {'seconds': args.seconds, 'keys': args.keys, 'reps': args.reps, 'cooldown': args.cooldown, 'boot_timeout': args.boot_timeout},
        'metric': args.metric, 'worse_pct': args.worse,
        'commits': commits, 'verdict': verdict, 'first_bad': first_bad, 'good': good_commit,
        'steps': [{k: v for k, v in s.items()} for s in all_steps],
    }
    (outdir / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    (outdir / 'report.md').write_text(build_report(ctx, all_steps, verdict, first_bad, good_commit, args.metric, args.worse), encoding='utf-8')

    if verdict == 'clean':
        print(f'\nnenhum commit piorou {args.metric} além de {args.worse}% — o intervalo está limpo.')
        print(f'report: {outdir / "report.md"}')
        return 0
    if verdict == 'stuck':
        print(f'\na referência falhou: o bisect não pôde decidir (veja {outdir / "report.md"}).', file=sys.stderr)
        return 2
    print(f'\no primeiro suspeito é {first_bad} ({short(first_bad)}), logo depois do último bom {good_commit} ({short(good_commit)}).')
    print(f'report: {outdir / "report.md"}  (logs: {outdir})')
    return 3


if __name__ == '__main__':
    try:
        sys.exit(main())
    except BisectError as e:
        print(f'erro: {e}', file=sys.stderr)
        sys.exit(e.code)
    except KeyboardInterrupt:
        print('\nestourado: os worktrees em <out>/work ficam; remova com git worktree remove.', file=sys.stderr)
        sys.exit(130)
