#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C21 — Comparador A/B no aparelho: o mesmo cenário, duas configurações, lado a lado.

Rodina um cenário scriptado no telefone (o mesmo jogo, a mesma entrada, a mesma janela
de tempo) com dois conjuntos de chaves, um de cada vez, e compara a telemetria das duas
configurações com o comparador de logs mestres (N26, compare_master_logs.py): fps,
ritmo, p95, 1% low, CPU, RAM, GPU, térmico e bateria, com Mann-Whitney e veredicto.

Como roda cada lado (por corrida):
    1.  am force-stop  (processo morto: estado limpo, arquivo mestre novo)
    2.  grava  files/env-<título>.txt  com as chaves da configuração (+ DM_KEYS do cenário)
        — esse arquivo é o último lido pelo GameActivity, então vence as configurações
        do jogo e o env.txt; o env-<título>.txt que existia é copiado e devolvido no fim
    3.  am start -n <pacote>/.MainActivity --es game <caminho> --ez run true
    4.  espera o master-*.jsonl novo aparecer (o jogo started; --boot-timeout)
    5.  deixa o cenário rodar --seconds
    6.  am force-stop, puxa o log para --out

Com --runs N as corridas se alternam (A1 B1 A2 B2 …), com --cooldown entre elas, para o
calor do aparelho pesar igual nos dois lados (como o scripts/bench.py do host Mac).
A comparação junta as amostras de todas as corridas de cada lado antes do Mann-Whitney.

Uso:
    python3 peanuts/scripts/ab_compare.py --title 040074A01BF12000 \
        --game /storage/emulated/0/Switch2/DonkeyKongBananza \
        --config-a 'base:' --config-b 'chunk:DM_VK_CHUNK=1' \
        [--keys '15:A*38/2'] [--seconds 120] [--runs 1] [--cooldown 90] \
        [--boot-timeout 120] [--save <caminho>] [--serial SERIAL] [--user N] \
        [--package dev.nxnative.android] [--out DIR] [--json] [--quiet] \
        [--keep-going] [--dry-run]

    --config-a / --config-b: 'rótulo:CHAVE=VALOR,CHAVE=VALOR' ou só 'CHAVE=VALOR,…'
    (rótulo padrão A/B; vazio = configuração sem chaves extras). Chaves duplicadas:
    a última linha vence, como no env.txt do aparelho. Chaves protegidas do jogo
    (DM_SAVE, DM_ROMFS, DM_TEMP, DM_ROOT, DM_AOC_DIR, DM_GUEST_VULKAN, HOME) e DM_KEYS
    são recusadas aqui: DM_SAVE é --save, DM_KEYS é --keys.
    --keys: os passos DM_KEYS do cenário (a mesma linha nos dois lados); sem ela o
    cenário é só a janela de tempo, e a entrada de cada lado pode diferir.
    --seconds: duração do cenário depois que o jogo started (padrão 120).
    --dry-run: imprime o plano (configs, env de cada lado, sequência adb) e não toca
    no aparelho.

Saída: --out (padrão ab-<título>-<data-hora>/) com o log mestre de cada corrida,
env-<lado>-<n>.txt (o que foi gravado), report.md e report.json; na tela, a tabela
de corridas e a comparação lado a lado do N26 com o veredicto.

Cuidados (também no report):
    - force-stop mata o processo: o session_end quase nunca é gravado; a duração de
      cada lado sai da última amostra (o comparador já faz isso).
    - com --runs > 1 a linha de bateria do comparador não é confiável (o delta de
      bateria inclui o cooldown entre corridas); a tabela de corridas traz o drain
      de cada corrida, que é.
    - as últimas amostras podem faltar: a telemetria grava em bloco (4 registros) e o
      force-stop não dá tempo de gravar o bloco corrente.
    - o telefone esquenta: o veredicto vale com --cooldown generoso e os dois lados
      na mesma condição de tomada (o comparador avisa se um lado estava plugado).

Códigos de saída: 0 comparou; 1 entrada inválida (adb ausente, configuração ruim);
2 uma corrida falhou (ou faltam amostras) e não deu para comparar.

Só biblioteca padrão; o aparelho precisa ter o adb no PC e o jogo já adicionado ao
aplicativo (o --game é o caminho no aparelho, como no android/TESTING.md).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load_comparator():
    spec = importlib.util.spec_from_file_location('compare_master_logs', HERE / 'compare_master_logs.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cml = _load_comparator()

DEFAULT_PACKAGE = 'dev.nxnative.android'
# as chaves que o GameActivity recusa de todo arquivo de env (guard): avisar aqui é mais barato que ver o [RED] no log
PROTECTED_KEYS = {'DM_SAVE', 'DM_ROMFS', 'DM_TEMP', 'DM_ROOT', 'DM_AOC_DIR', 'DM_GUEST_VULKAN', 'HOME'}
SLEEP = time.sleep   # injetável nos testes (peanuts/tests/test_ab_compare.py)
DEVICE_FACTORY = None   # (serial, dry) -> dispositivo; None = AdbDevice de verdade


class AbError(Exception):
    """Erro com código de saída próprio (1 = entrada, 2 = corrida)."""

    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


def q(s):
    """Aspas simples para a shell do aparelho (POSIX, mesmo no Windows: quem interpreta é o telefone)."""
    return "'" + str(s).replace("'", "'\\''") + "'"


def parse_config(spec, default_label):
    """'rótulo:K=V,K=V' ou 'K=V,K=V' ou '' -> (rótulo, [(chave, valor), …]).

    Chaves duplicadas: a última posição e o último valor (a última linha do env vence,
    como no GameActivity). Ordem: a da primeira aparição de cada chave.
    """
    label, sep, rest = (spec or '').partition(':')
    if not sep or '=' in label or ',' in label:
        label, rest = default_label, spec or ''   # sem rótulo: tudo é chave (um rótulo não leva "=" nem ",")
    label = label.strip() or default_label
    out = []
    pos = {}
    for part in [p for p in rest.split(',') if p.strip()]:
        part = part.strip()
        if '=' not in part:
            raise AbError(f'configuração inválida ({default_label.lower()}): "{part}" não é CHAVE=VALOR')
        k, _, v = part.partition('=')
        k, v = k.strip(), v.strip()
        if not k or '\n' in k or '\n' in v or '\r' in k or '\r' in v:
            raise AbError(f'configuração inválida ({default_label.lower()}): chave ou valor vazio/quebrado em "{part}"')
        if k in PROTECTED_KEYS:
            raise AbError(f'configuração inválida ({default_label.lower()}): {k} é protegida no jogo '
                          f'(DM_SAVE é --save); ela seria recusada no aparelho — {part!r}')
        if k == 'DM_KEYS':
            raise AbError(f'configuração inválida ({default_label.lower()}): DM_KEYS é o --keys do cenário, '
                          f'igual nos dois lados — não vai em --config')
        if k in pos:
            out[pos[k]] = (k, v)   # a última linha vence, na posição da primeira
        else:
            pos[k] = len(out)
            out.append((k, v))
    return label, out


def env_content(label, keys, scen_keys):
    """O texto do env-<título>.txt: comentário de cabeçalho, as chaves, e DM_KEYS do cenário."""
    lines = [f'# gravado por peanuts/scripts/ab_compare.py (C21): configuração {label}']
    lines += [f'{k}={v}' for k, v in keys]
    if scen_keys:
        lines.append(f'DM_KEYS={scen_keys}')
    return '\n'.join(lines) + '\n'


class AdbDevice:
    """O aparelho, atrás de poucos métodos (os testes trocam por um falso com a mesma cara)."""

    def __init__(self, serial=None, dry=False):
        self.base = ['adb'] + (['-s', serial] if serial else [])
        self.dry = dry

    def _run(self, args, timeout=60, binary=False):
        if self.dry:
            print('[dry] ' + ' '.join(args), flush=True)
            return b'' if binary else ''
        try:
            p = subprocess.run(self.base + args, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise AbError(f'adb {args[1] if len(args) > 1 else ""} expirou ({timeout} s)', 1) from None
        except OSError as e:
            raise AbError(f'adb falhou: {e}', 1) from None
        if p.returncode != 0:
            err = (p.stderr or b'').decode('utf-8', 'replace').strip()
            raise AbError(f'adb {args[1] if len(args) > 1 else ""} deu {p.returncode}: {err}', 1)
        return p.stdout if binary else p.stdout.decode('utf-8', 'replace')

    def wait_for_device(self, timeout=60):
        self._run(['wait-for-device'], timeout=timeout)

    def shell(self, cmd, timeout=60):
        return self._run(['shell', cmd], timeout=timeout)

    def exec_out(self, cmd, timeout=60):
        return self._run(['exec-out', cmd], timeout=timeout, binary=True)

    def push(self, local, remote):
        self._run(['push', str(local), remote], timeout=120)

    def pull(self, remote, local):
        self._run(['pull', remote, str(local)], timeout=300)

    def ls(self, glob_path):
        """Os caminhos que casam com o glob; vazio se nada casa. O glob vai SEM aspas: a shell
        do aparelho só expande glob não quoted, e o caminho é fixo (sem espaços)."""
        out = self.shell(f'ls -1 {glob_path} 2>/dev/null || true')
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def exists(self, remote):
        return self.shell(f'test -e {q(remote)} && echo y || true').strip() == 'y'

    def rm(self, remote):
        self.shell(f'rm -f {q(remote)}')

    def mkdir(self, remote_dir):
        self.shell(f'mkdir -p {q(remote_dir)}')

    def chmod(self, remote, mode='666'):
        self.shell(f'chmod {mode} {q(remote)}')

    def force_stop(self, pkg):
        self.shell(f'am force-stop {q(pkg)}')

    def am_start(self, pkg, game, save=None, user=None):
        cmd = f'am start{" --user " + str(user) if user is not None else ""} -n {q(pkg + "/.MainActivity")} --es game {q(game)} --ez run true'
        if save:
            cmd += f' --es save {q(save)}'
        self.shell(cmd)


def run_once(dev, ctx, side, k):
    """Uma corrida de um lado: grava o env, starts o jogo, espera o cenário, force-stop, puxa o log.

    Devolve o dict da corrida (com 'error' quando falhou; o chamador decide abortar ou seguir).
    """
    row = {'side': side, 'run': k, 'log': None, 'samples': 0, 'duration_s': None, 'error': None}
    pkg, title = ctx['package'], ctx['title']
    files_dir = f"/storage/emulated/0/Android/data/{pkg}/files"
    logs_dir = files_dir + '/logs'
    env_remote = f'{files_dir}/env-{title}.txt'
    env_local = Path(ctx['outdir']) / f'env-{side}-run{k}.txt'
    env_local.write_text(ctx['env_texts'][side], encoding='utf-8')

    def say(msg):
        if not ctx['quiet']:
            print(msg, flush=True)

    try:
        say(f'[corrida {ctx["cursor"]}/{ctx["total"]}] lado {side.upper()} #{k}: force-stop…')
        dev.force_stop(pkg)
        SLEEP(1)
        dev.mkdir(files_dir)
        dev.mkdir(logs_dir)
        before = set(dev.ls(logs_dir + '/master-*.jsonl'))
        dev.push(env_local, env_remote)
        dev.chmod(env_remote)   # o app só lê o env gravado por adb com 666 (android/TESTING.md)
        say(f'[corrida {ctx["cursor"]}/{ctx["total"]}] lado {side.upper()} #{k}: iniciando o jogo…')
        dev.am_start(pkg, ctx['game'], save=ctx['save'], user=ctx['user'])
        say(f'[corrida {ctx["cursor"]}/{ctx["total"]}] lado {side.upper()} #{k}: esperando o log mestre (até {ctx["boot_timeout"]} s)…')
        deadline = time.monotonic() + ctx['boot_timeout']
        new = []
        while time.monotonic() < deadline:
            SLEEP(2)
            now = set(dev.ls(logs_dir + '/master-*.jsonl'))
            new = sorted(now - before)
            if new:
                break
        if not new:
            row['error'] = f'nenhum master-*.jsonl novo em {ctx["boot_timeout"]} s (o jogo não started? caminho do --game? aplicativo instalado?)'
            return row
        log_remote = new[-1]   # o ls já devolve os caminhos completos
        say(f'[corrida {ctx["cursor"]}/{ctx["total"]}] lado {side.upper()} #{k}: cenário de {ctx["seconds"]} s…')
        SLEEP(ctx['seconds'])
        dev.force_stop(pkg)
        row['log'] = f'{side}-run{k}.jsonl'
        dev.pull(log_remote, str(Path(ctx['outdir']) / row['log']))
        return row
    except AbError as e:
        row['error'] = str(e)
        return row


def pool_runs(parsed):
    """Junta os lados parseados de todas as corridas (as amostras em ordem de corrida).

    Um lado com uma corrida só é o próprio parse (comportamento idêntico ao N26). Com
    várias: o session_start é o da primeira, o session_end é sintético com a duração
    somada (o force-stop quase nunca grava o de cada corrida), e as linhas ruins somam.
    """
    if not parsed:
        return None
    if len(parsed) == 1:
        return parsed[0]
    out = {'path': ' + '.join(p['path'] for p in parsed), 'start': None, 'samples': [], 'pressure': [], 'end': None, 'bad': 0}
    total, total_ok = 0.0, False
    for p in parsed:
        if out['start'] is None:
            out['start'] = p['start']
        out['samples'].extend(p['samples'])
        out['pressure'].extend(p['pressure'])
        out['bad'] += p['bad']
        dur = (p['end'] or {}).get('duration_ms')
        if isinstance(dur, (int, float)):
            total += float(dur)
            total_ok = True
        elif p['samples']:
            t = p['samples'][-1].get('t_ms')
            if isinstance(t, (int, float)):
                total += float(t)
                total_ok = True
    if total_ok and total > 0:
        out['end'] = {'type': 'session_end', 'duration_ms': total, 'synthetic': True, 'runs': len(parsed)}
    return out


def run_metrics(path):
    """As primárias de uma corrida parseada (para a tabela de corridas); None sem amostras."""
    side = cml.parse_log(path)
    m = cml.summarize(side)
    return side, m


def runs_table(rows):
    """A tabela de corridas (markdown), com as primárias de cada uma."""
    head = '| lado | corrida | amostras | duração (s) | fps apresentados | p95 (ms) | travadas (%) | PSS médio (kB) | erro |'
    sep = '|---|---|---|---|---|---|---|---|---|'
    out = [head, sep]
    for r in rows:
        if r.get('error') and not r.get('parsed'):
            out.append(f"| {r['side'].upper()} | {r['run']} | — | — | — | — | — | — | {r['error']} |")
            continue
        m = r['metrics']
        def f(x, un=''):
            return '—' if x is None else (f'{x:,.1f}{un}' if isinstance(x, float) else f'{x}{un}')
        out.append(f"| {r['side'].upper()} | {r['run']} | {m['n_samples']} | {f(m['duration_s'])} | {f(m['present_fps_mean'])} | "
                   f"{f(m['p95_ms_worst'])} | {f(m['stutter_mean'])} | {f(m['pss_mean'])} | |")
    return '\n'.join(out)


def build_report(ctx, rows, rep):
    """O report.md: configurações, cenário, corridas, comparação pooled e cuidados."""
    caveats = [
        'force-stop mata o processo: o session_end quase nunca é gravado; a duração sai da última amostra (ou da soma delas, com --runs > 1).',
        'as últimas amostras podem faltar: a telemetria grava em blocos de 4 registros e o force-stop não espera o bloco corrente.',
    ]
    if ctx['runs'] > 1:
        caveats.append('com --runs > 1 a linha de bateria do comparador não é confiável (o delta inclui o cooldown entre corridas); o drain de cada corrida está na tabela acima.')
    caveats.append('o env-<título>.txt gravado para o teste é devolvido ao estado anterior no fim (backup em env-backup.txt quando existia).')
    cfg = ctx['configs']
    lines = [
        f"# Comparação A/B — {ctx['title']}",
        '',
        f"- jogo: `{ctx['game']}`" + (f" (save: `{ctx['save']}`)" if ctx['save'] else ''),
        f"- aplicativo: `{ctx['package']}`" + (f", serial `{ctx['serial']}`" if ctx['serial'] else ''),
        f"- cenário: {ctx['seconds']} s" + (f", DM_KEYS `{ctx['keys']}`" if ctx['keys'] else ' (sem --keys: entrada não scriptada)') + f", {ctx['runs']} corrida(s) por lado, cooldown {ctx['cooldown']} s",
        f"- configuração A: **{cfg['a']['label']}** — " + (', '.join(f'`{k}={v}`' for k, v in cfg['a']['keys']) or '(sem chaves extras)'),
        f"- configuração B: **{cfg['b']['label']}** — " + (', '.join(f'`{k}={v}`' for k, v in cfg['b']['keys']) or '(sem chaves extras)'),
        '',
        '## Corridas',
        '',
        runs_table(rows),
        '',
        '## Comparação (amostras de todas as corridas juntas)',
        '',
        '```',
        cml.render(rep, quiet=True),
        '```',
        '',
        '## Cuidados',
        '',
    ]
    lines += [f'- {c}' for c in caveats]
    return '\n'.join(lines) + '\n'


def plan_lines(ctx):
    """O plano impresso no --dry-run: o que seria feito, comando por comando."""
    out = ['plano (--dry-run: nada foi executado)', '']
    for side in ('a', 'b'):
        c = ctx['configs'][side]
        out.append(f'lado {side.upper()} — {c["label"]}:')
        out.append(ctx['env_texts'][side].rstrip())
        out.append('')
    out.append('sequência por corrida (fora o cooldown e o force-stop inicial):')
    files_dir = f"/storage/emulated/0/Android/data/{ctx['package']}/files"
    out.append(f"  adb shell mkdir -p {q(files_dir + '/logs')}")
    out.append(f"  adb push env-<lado>-<n>.txt {q(files_dir + '/env-' + ctx['title'] + '.txt')}")
    out.append(f"  adb shell chmod 666 {q(files_dir + '/env-' + ctx['title'] + '.txt')}")
    cmd = f"am start -n {q(ctx['package'] + '/.MainActivity')} --es game {q(ctx['game'])} --ez run true"
    if ctx['save']:
        cmd += f" --es save {q(ctx['save'])}"
    out.append(f'  adb shell {q(cmd)}')
    out.append(f'  (espera master-*.jsonl novo, até {ctx["boot_timeout"]} s; cenário de {ctx["seconds"]} s; force-stop; adb pull do log)')
    out.append('')
    order = [f'{s.upper()}{k}' for k in range(1, ctx['runs'] + 1) for s in ('a', 'b')]
    out.append('ordem das corridas (alternadas, o calor pesa igual nos dois lados): ' + ' '.join(order))
    return '\n'.join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Comparador A/B no aparelho: o mesmo cenário, duas configurações (C21).',
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--title', required=True, help='o ID do jogo (como em dm/games/<id>/): nomeia o env-<id>.txt')
    ap.add_argument('--game', required=True, help='o caminho do jogo NO APARELHO (como no android/TESTING.md)')
    ap.add_argument('--config-a', default='', help="a configuração A: 'rótulo:CHAVE=VALOR,…' ou 'CHAVE=VALOR,…' ou '' ")
    ap.add_argument('--config-b', default='', help='a configuração B (o mesmo formato)')
    ap.add_argument('--keys', default='', help='os passos DM_KEYS do cenário (a mesma linha nos dois lados)')
    ap.add_argument('--seconds', type=int, default=120, help='duração do cenário depois que o jogo started (padrão 120)')
    ap.add_argument('--runs', type=int, default=1, help='corridas por lado, alternadas (padrão 1)')
    ap.add_argument('--cooldown', type=int, default=90, help='segundos entre corridas, para o calor assentar (padrão 90)')
    ap.add_argument('--boot-timeout', type=int, default=120, help='segundos esperando o log mestre novo depois do am start (padrão 120)')
    ap.add_argument('--save', default=None, help='o caminho do save NO APARELHO (--es save), igual nos dois lados')
    ap.add_argument('--serial', default=None, help='o serial do adb (-s)')
    ap.add_argument('--user', default=None, help='o usuário do am start (--user N), se o aparelho precisar')
    ap.add_argument('--package', default=DEFAULT_PACKAGE, help=f'o pacote do aplicativo (padrão {DEFAULT_PACKAGE})')
    ap.add_argument('--out', default=None, help='a pasta de saída (padrão ab-<título>-<data-hora>/ no diretório atual)')
    ap.add_argument('--json', action='store_true', help='o report também em JSON na tela')
    ap.add_argument('--quiet', action='store_true', help='sem o progresso das corridas')
    ap.add_argument('--keep-going', action='store_true', help='uma corrida falhou: seguir com as que deram (precisa de ao menos uma por lado)')
    ap.add_argument('--dry-run', action='store_true', help='imprime o plano e não toca no aparelho')
    args = ap.parse_args(argv)

    if args.seconds <= 0 or args.runs < 1 or args.cooldown < 0 or args.boot_timeout < 10:
        print('erro: --seconds > 0, --runs >= 1, --cooldown >= 0 e --boot-timeout >= 10', file=sys.stderr)
        return 1
    if '\n' in args.keys or '\r' in args.keys:
        print('erro: --keys não pode ter quebra de linha', file=sys.stderr)
        return 1
    try:
        label_a, keys_a = parse_config(args.config_a, 'A')
        label_b, keys_b = parse_config(args.config_b, 'B')
    except AbError as e:
        print(f'erro: {e}', file=sys.stderr)
        return 1

    outdir = Path(args.out) if args.out else Path.cwd() / f"ab-{args.title}-{time.strftime('%Y%m%d-%H%M%S')}"
    ctx = {
        'title': args.title, 'game': args.game, 'save': args.save, 'package': args.package,
        'serial': args.serial, 'user': args.user, 'keys': args.keys, 'seconds': args.seconds,
        'runs': args.runs, 'cooldown': args.cooldown, 'boot_timeout': args.boot_timeout,
        'outdir': str(outdir), 'quiet': args.quiet,
        'configs': {'a': {'label': label_a, 'keys': keys_a}, 'b': {'label': label_b, 'keys': keys_b}},
    }
    ctx['env_texts'] = {'a': env_content(label_a, keys_a, args.keys), 'b': env_content(label_b, keys_b, args.keys)}

    if args.dry_run:
        print(plan_lines(ctx))
        return 0

    if shutil.which('adb') is None:
        print('erro: o adb não está no PATH (Android platform-tools)', file=sys.stderr)
        return 1

    outdir.mkdir(parents=True, exist_ok=True)
    dev = (DEVICE_FACTORY(args.serial, False) if DEVICE_FACTORY else AdbDevice(args.serial))
    try:
        dev.wait_for_device()
    except AbError as e:
        print(f'erro: {e}', file=sys.stderr)
        return 1

    # o env-<id>.txt que já existia é copiado e devolvido no fim (o teste não deixa o aparelho sujo)
    files_dir = f'/storage/emulated/0/Android/data/{args.package}/files'
    env_remote = f'{files_dir}/env-{args.title}.txt'
    backup = None
    try:
        if dev.exists(env_remote):
            backup = outdir / 'env-backup.txt'
            backup.write_bytes(dev.exec_out(f'cat {q(env_remote)}'))
    except AbError:
        pass   # sem backup: no fim o arquivo é só removido

    rows, parsed = [], {'a': [], 'b': []}
    ctx['total'] = args.runs * 2
    ctx['cursor'] = 0
    abort = None
    for k in range(1, args.runs + 1):
        for side in ('a', 'b'):
            ctx['cursor'] += 1
            if ctx['cursor'] > 1 and args.cooldown:
                if not args.quiet:
                    print(f'[cooldown] {args.cooldown} s…', flush=True)
                SLEEP(args.cooldown)
            row = run_once(dev, ctx, side, k)
            rows.append(row)
            if row['error']:
                print(f'erro na corrida {side.upper()}{k}: {row["error"]}', file=sys.stderr)
                if not args.keep_going:
                    abort = 2
                    break
                continue
            try:
                side_parsed, m = run_metrics(str(outdir / row['log']))
            except (OSError, ValueError) as e:
                row['error'] = f'o log puxado não dá para ler: {e}'
                print(f'erro na corrida {side.upper()}{k}: {row["error"]}', file=sys.stderr)
                if not args.keep_going:
                    abort = 2
                    break
                continue
            if not side_parsed['samples']:
                row['error'] = 'o log não tem amostras de "sample" (o jogo crashed no caminho? o session_start não chegou a ser gravado?)'
                print(f'erro na corrida {side.upper()}{k}: {row["error"]}', file=sys.stderr)
                if not args.keep_going:
                    abort = 2
                    break
                continue
            row['parsed'] = side_parsed
            row['metrics'] = m
            parsed[side].append(side_parsed)
        if abort:
            break

    # devolve o env como estava, antes de qualquer saída
    try:
        if backup is not None:
            dev.push(backup, env_remote)
            dev.chmod(env_remote)
        else:
            dev.rm(env_remote)
    except AbError as e:
        print(f'aviso: não deu para devolver o env-<título>.txt: {e} — devolva na mão: '
              f'adb shell rm {q(env_remote)} (ou o backup em {outdir})', file=sys.stderr)

    if abort:
        print('não deu para comparar: corrija o que está no report e rode de novo (com --keep-going dá para seguir com as corridas válidas).', file=sys.stderr)
        (outdir / 'report.json').write_text(json.dumps({'runs': [{k: v for k, v in r.items() if k != 'parsed'} for r in rows],
                                                        'configs': ctx['configs'], 'scenario': {kk: ctx[kk] for kk in ('title', 'game', 'seconds', 'runs', 'cooldown', 'keys')}},
                                                       ensure_ascii=False, indent=1, default=str), encoding='utf-8')
        return abort

    good_a = [r for r in rows if r['side'] == 'a' and r.get('parsed')]
    good_b = [r for r in rows if r['side'] == 'b' and r.get('parsed')]
    if not good_a or not good_b:
        print('erro: um dos lados não tem corrida válida', file=sys.stderr)
        return 2

    side_a = pool_runs(parsed['a'])
    side_b = pool_runs(parsed['b'])
    rep = cml.compare(side_a, side_b, label_a, label_b)
    if ctx['runs'] > 1:
        rep['warnings'].append(f'{args.runs} corridas por lado: a linha de bateria do comparador inclui o cooldown entre elas — não vale')

    report = {
        'tool': 'peanuts/scripts/ab_compare.py (C21)',
        'date': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'title': args.title, 'game': args.game, 'save': args.save, 'package': args.package, 'serial': args.serial,
        'scenario': {'seconds': args.seconds, 'keys': args.keys, 'runs': args.runs, 'cooldown': args.cooldown, 'boot_timeout': args.boot_timeout},
        'configs': ctx['configs'],
        'runs': [{k: v for k, v in r.items() if k != 'parsed'} for r in rows],
        'comparison': rep,
    }
    (outdir / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    (outdir / 'report.md').write_text(build_report(ctx, rows, rep), encoding='utf-8')

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    else:
        if not args.quiet:
            print(runs_table(rows))
            print()
        print(cml.render(rep))
        print(f'\nreport: {outdir / "report.md"}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except AbError as e:
        print(f'erro: {e}', file=sys.stderr)
        sys.exit(e.code)
    except KeyboardInterrupt:
        print('\nestourado: o env-<título>.txt pode ter ficado no aparelho — devolva o backup (env-backup.txt) ou remova-o.', file=sys.stderr)
        sys.exit(130)