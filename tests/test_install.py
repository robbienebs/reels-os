#!/usr/bin/env python3
"""Install and update into throwaway AI OS folders: their files must survive every update.

  python3 tests/test_install.py      (from the repo root; works in temp folders only)

Variants: skills in .claude/skills; skills in .agents/skills with links; an existing projects/reels (must stop);
a path with spaces. Then a test 0.1.1 that changes, adds and retires kit files and adds a setting.
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
FAILS = []


def check(ok, what):
    print('%s %s' % ('PASS' if ok else 'FAIL', what))
    if not ok:
        FAILS.append(what)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def make_os(root, agents=False):
    (root / 'context').mkdir(parents=True)
    (root / 'references').mkdir()
    (root / 'projects' / 'example').mkdir(parents=True)
    (root / 'CLAUDE.md').write_text('# My AI OS\n\n## Map\n| Path | What |\n|---|---|\n| `projects/example` | an example |\n')
    (root / 'context' / 'business.md').write_text('# Business\nA made-up coach.\n')
    (root / 'references' / 'voice.md').write_text('# Voice\nSample one.\nSample two.\n')
    (root / 'projects' / 'example' / 'CLAUDE.md').write_text('# example\n')
    if agents:
        (root / '.agents' / 'skills' / 'onboard').mkdir(parents=True)
        (root / '.agents' / 'skills' / 'onboard' / 'SKILL.md').write_text('---\nname: onboard\n---\n')
        (root / '.claude' / 'skills').mkdir(parents=True)
        (root / '.claude' / 'skills' / 'onboard').symlink_to('../../.agents/skills/onboard')
    else:
        (root / '.claude' / 'skills' / 'onboard').mkdir(parents=True)
        (root / '.claude' / 'skills' / 'onboard' / 'SKILL.md').write_text('---\nname: onboard\n---\n')


def kit(cmd, kit_dir, *args, ok=True):
    r = subprocess.run([sys.executable, str(kit_dir / 'kit.py'), cmd] + list(args), capture_output=True, text=True)
    if ok and r.returncode:
        raise SystemExit('kit.py %s failed:\n%s%s' % (cmd, r.stdout, r.stderr))
    return r


def snapshot(root):
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob('*')) if p.is_file()}


def main():
    tmp = Path(tempfile.mkdtemp(prefix='reels-os-install-'))
    try:
        for label, agents, folder in (('claude skills', False, 'os one'), ('agents skills', True, 'os-two')):
            os_root = tmp / folder
            make_os(os_root, agents)
            before = snapshot(os_root)
            r = kit('install', KIT, '--os', str(os_root))
            check(snapshot(os_root) == before and 'dry run' in r.stdout, '%s: the dry run changes nothing' % label)
            kit('install', KIT, '--os', str(os_root), '--apply')
            proj = os_root / 'projects' / 'reels'
            check((proj / 'AGENTS.md').exists() and (proj / 'tools' / 'ramp.py').exists(), '%s: project files installed' % label)
            check((proj / 'config.json').exists() and (proj / 'rules.md').exists() and (proj / 'library' / 'hook-bank.md').exists(),
                  '%s: their starting files made' % label)
            skill = os_root / '.claude' / 'skills' / 'reels-today' / 'SKILL.md'
            check(skill.exists(), '%s: skills load from .claude/skills' % label)
            if agents:
                check((os_root / '.claude' / 'skills' / 'reels-today').is_symlink() and (os_root / '.agents' / 'skills' / 'reels-today').is_dir(),
                      '%s: skills live in .agents/skills with links' % label)
            check(sha(os_root / 'references' / 'voice.md') == before['references/voice.md'], '%s: their voice file untouched' % label)
            r = kit('install', KIT, '--os', str(os_root), '--apply', ok=False)
            check(r.returncode != 0 and 'already installed' in (r.stdout + r.stderr), '%s: a second install refuses' % label)
            check(kit('check', KIT, '--os', str(os_root), ok=False).returncode == 0, '%s: check passes (router warning allowed)' % label)

            cfg = json.loads((proj / 'config.json').read_text())
            cfg['timezone'] = 'Europe/Lisbon'
            (proj / 'config.json').write_text(json.dumps(cfg))
            with (proj / 'rules.md').open('a') as f:
                f.write('- 2027-01-05: "my rule" test\n')
            (proj / 'posts' / 'mine.json').write_text('{"mine": true}\n')
            with (proj / 'workflows' / 'daily.md').open('a') as f:
                f.write('\nTheir own note in a kit file.\n')
            with (proj / 'workflows' / 'hooks.md').open('a') as f:
                f.write('\nTheir note in a file the next version does not change.\n')
            theirs = {k: v for k, v in snapshot(proj).items() if k in ('config.json', 'rules.md', 'posts/mine.json', 'strategy.md')}

            nxt = tmp / ('kit-0.1.1-' + folder.replace(' ', '-'))
            shutil.copytree(str(KIT), str(nxt), ignore=shutil.ignore_patterns('.git', '__pycache__'))
            (nxt / 'VERSION').write_text('0.1.1\n')
            with (nxt / 'reels' / 'workflows' / 'daily.md').open('a') as f:
                f.write('\nA change in 0.1.1.\n')
            with (nxt / 'reels' / 'workflows' / 'ramp.md').open('a') as f:
                f.write('\nAnother change in 0.1.1.\n')
            (nxt / 'reels' / 'workflows' / 'new-in-011.md').write_text('# New\n')
            (nxt / 'reels' / 'workflows' / 'learn.md').unlink()
            c2 = json.loads((nxt / 'reels' / 'templates' / 'config.example.json').read_text())
            c2['new_setting'] = {'on': True}
            c2['timezone'] = 'America/Denver'
            (nxt / 'reels' / 'templates' / 'config.example.json').write_text(json.dumps(c2))

            pre = snapshot(os_root)
            r = kit('update', nxt, '--os', str(os_root))
            check(snapshot(os_root) == pre and 'dry run' in r.stdout, '%s: the update dry run changes nothing' % label)
            r = kit('update', nxt, '--os', str(os_root), '--apply')
            after = snapshot(proj)
            check(all(after.get(k) == v for k, v in theirs.items() if k != 'config.json'), '%s: rules, strategy and posts untouched' % label)
            cfg2 = json.loads((proj / 'config.json').read_text())
            check(cfg2['timezone'] == 'Europe/Lisbon' and cfg2.get('new_setting') == {'on': True}, '%s: config keeps their value and gains the new setting' % label)
            arch = list((os_root / 'archives').glob('reels-kit-*/projects/reels/workflows/daily.md'))
            check(arch and 'Their own note' in arch[0].read_text(), '%s: their changed kit file archived before the update' % label)
            check('A change in 0.1.1' in (proj / 'workflows' / 'daily.md').read_text(), '%s: the changed kit file updated' % label)
            check('Their note in a file' in (proj / 'workflows' / 'hooks.md').read_text(), '%s: their change kept where the kit did not change' % label)
            check('Another change in 0.1.1' in (proj / 'workflows' / 'ramp.md').read_text(), '%s: an untouched kit file updated' % label)
            check((proj / 'workflows' / 'new-in-011.md').exists(), '%s: a new kit file added' % label)
            check(not (proj / 'workflows' / 'learn.md').exists() and list((os_root / 'archives').glob('reels-kit-*/projects/reels/workflows/learn.md')),
                  '%s: a retired kit file moved to archives, not deleted' % label)
            inst = json.loads((proj / '.kit' / 'installed.json').read_text())
            check(inst['version'] == '0.1.1', '%s: installed.json says 0.1.1' % label)

        clash = tmp / 'os-clash'
        make_os(clash)
        (clash / 'projects' / 'reels').mkdir()
        before = snapshot(clash)
        r = kit('install', KIT, '--os', str(clash), '--apply', ok=False)
        check(r.returncode != 0 and snapshot(clash) == before, 'an existing projects/reels stops the install and changes nothing')
        inside = tmp / 'os-inside'
        make_os(inside)
        shutil.copytree(str(KIT), str(inside / 'projects' / 'reels-os-clone'), ignore=shutil.ignore_patterns('.git', '__pycache__'))
        r = kit('install', inside / 'projects' / 'reels-os-clone', '--os', str(inside), ok=False)
        check(r.returncode != 0 and 'outside' in (r.stdout + r.stderr), 'a clone inside the OS folder is refused')
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)
    if FAILS:
        print('%d FAILED' % len(FAILS))
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
