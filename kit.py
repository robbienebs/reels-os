#!/usr/bin/env python3
"""Install and update reels-os inside your AI OS without ever overwriting your own files (INSTALL.md, UPDATE.md).

  python3 kit.py install --os /path/to/your-os [--name reels] [--apply]    dry run unless --apply
  python3 kit.py update  --os /path/to/your-os [--apply]                   dry run unless --apply
  python3 kit.py check   --os /path/to/your-os                             is the install whole, what did you change
  python3 kit.py manifest                                                  (maintainers) rewrite kit-manifest.json

Kit files (reels/ and skills/) are copied in. Your files are made once from reels/templates/ and never touched again:
config.json, rules.md, strategy.md, library/, posts/, and everything git-ignored (.cache, voice-data, .venv).
Update replaces a kit file only if you haven't changed it since it was installed. If you did, your copy goes to
archives/reels-kit-<date>/ in your OS first and the update tells you. config.json only gains new settings.
Keep this repo outside your OS folder (never inside projects/).
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
SKIP_DIRS = {'.git', '__pycache__', 'examples', 'tests', '.DS_Store'}
THEIRS_TEMPLATES = {
    'config.json': 'templates/config.example.json',
    'rules.md': 'templates/rules.md',
    'strategy.md': 'templates/strategy.md',
    'library/hook-bank.md': 'templates/library/hook-bank.md',
    'library/topics.md': 'templates/library/topics.md',
}
THEIRS_PREFIXES = ('config.json', 'rules.md', 'strategy.md', 'library/', 'posts/', '.cache/', 'voice-data/',
                   '.venv/', '.kit/', '.env')


def sha(p):
    h = hashlib.sha256()
    with open(str(p), 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def version():
    v = KIT / 'VERSION'
    return v.read_text().strip() if v.exists() else '0.0.0'


def kit_files():
    out = {}
    for base in ('reels', 'skills'):
        root = KIT / base
        for p in sorted(root.rglob('*')):
            rel = p.relative_to(KIT).as_posix()
            if any(part in SKIP_DIRS for part in p.relative_to(KIT).parts) or p.name == '.DS_Store' or not p.is_file():
                continue
            inner = p.relative_to(root).as_posix()
            if base == 'reels' and inner.startswith(THEIRS_PREFIXES):
                continue
            out[rel] = sha(p)
    return out


def manifest():
    files = kit_files()
    data = {'version': version(), 'files': files}
    (KIT / 'kit-manifest.json').write_text(json.dumps(data, indent=1, sort_keys=True) + '\n')
    print('kit-manifest.json: %d files, version %s' % (len(files), data['version']))


def skills_layout(os_root):
    return 'agents' if (os_root / '.agents' / 'skills').is_dir() else 'claude'


def target_of(rel, os_root, name, layout):
    base, _, inner = rel.partition('/')
    if base == 'reels':
        return os_root / 'projects' / name / inner
    skill, _, rest = inner.partition('/')
    if layout == 'agents':
        return os_root / '.agents' / 'skills' / skill / rest
    return os_root / '.claude' / 'skills' / skill / rest


def skill_names():
    return sorted(p.name for p in (KIT / 'skills').iterdir() if p.is_dir())


def looks_like_os(os_root):
    return (os_root / 'CLAUDE.md').exists() or (os_root / 'AGENTS.md').exists()


def merge_new_keys(theirs, new):
    added = []
    for k, v in new.items():
        if k not in theirs:
            theirs[k] = v
            added.append(k)
        elif isinstance(v, dict) and isinstance(theirs[k], dict):
            added += ['%s.%s' % (k, a) for a in merge_new_keys(theirs[k], v)]
    return added


def copy(src, dst, apply, log, what):
    log.append('%s %s' % (what, dst))
    if apply:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(src), str(dst))


def link_skills(os_root, layout, apply, log):
    if layout != 'agents':
        return
    for s in skill_names():
        link = os_root / '.claude' / 'skills' / s
        if link.is_symlink() or not link.exists():
            log.append('link %s -> ../../.agents/skills/%s' % (link, s))
            if apply:
                link.parent.mkdir(parents=True, exist_ok=True)
                if link.is_symlink():
                    link.unlink()
                os.symlink('../../.agents/skills/%s' % s, str(link))


def install(os_root, name, apply):
    os_root = os_root.resolve()
    if KIT == os_root or str(KIT).startswith(str(os_root) + os.sep):
        raise SystemExit('Keep the reels-os repo outside your OS folder, then point --os at the OS.')
    if not looks_like_os(os_root):
        raise SystemExit('%s has no CLAUDE.md or AGENTS.md; point --os at your AI OS folder.' % os_root)
    proj = os_root / 'projects' / name
    if proj.exists():
        if (proj / '.kit' / 'installed.json').exists():
            raise SystemExit('reels-os is already installed in %s; use: python3 kit.py update --os %s' % (proj, os_root))
        raise SystemExit('%s already exists and is not a reels-os install. Pick another --name; nothing was changed.' % proj)
    layout = skills_layout(os_root)
    clashes = []
    for s in skill_names():
        for d in (os_root / '.claude' / 'skills' / s, os_root / '.agents' / 'skills' / s):
            if d.exists() or d.is_symlink():
                clashes.append(str(d))
    if clashes:
        raise SystemExit('These skills already exist in your OS; nothing was changed:\n  ' + '\n  '.join(clashes))
    log, files = [], {}
    for rel, h in sorted(kit_files().items()):
        dst = target_of(rel, os_root, name, layout)
        copy(KIT / rel, dst, apply, log, 'add')
        files[dst.relative_to(os_root).as_posix()] = h
    for theirs, tmpl in THEIRS_TEMPLATES.items():
        dst = proj / theirs
        log.append('make yours %s (from %s)' % (dst, tmpl))
        if apply:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(KIT / 'reels' / tmpl), str(dst))
    for d in ('posts', 'voice-data/recordings'):
        log.append('make folder %s' % (proj / d))
        if apply:
            (proj / d).mkdir(parents=True, exist_ok=True)
    link_skills(os_root, layout, apply, log)
    if apply:
        (proj / '.kit').mkdir(parents=True, exist_ok=True)
        (proj / '.kit' / 'installed.json').write_text(json.dumps({
            'name': name, 'version': version(), 'installed_at': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
            'skills_layout': layout, 'files': files}, indent=1, sort_keys=True) + '\n')
    for line in log:
        print(('' if apply else '[dry run] ') + line)
    print('\n%s reels-os %s into %s (%d kit files, skills in %s).' % ('Installed' if apply else 'Would install', version(), proj,
                                                                       len(files), '.agents/skills with .claude/skills links' if layout == 'agents' else '.claude/skills'))
    if apply:
        print('Next, the judgment steps in INSTALL.md: the router line, connections.md, decisions/log.md, .env keys, then setup 01.')
    else:
        print('Nothing changed. Run again with --apply.')


def update(os_root, apply):
    os_root = os_root.resolve()
    inst = None
    for p in (os_root / 'projects').glob('*/.kit/installed.json'):
        inst = (p, json.loads(p.read_text()))
        break
    if not inst:
        raise SystemExit('No reels-os install found under %s/projects.' % os_root)
    ipath, info = inst
    name, layout, old = info['name'], info.get('skills_layout', 'claude'), info['files']
    proj = os_root / 'projects' / name
    stamp = datetime.date.today().isoformat()
    archive = os_root / 'archives' / ('reels-kit-%s' % stamp)
    log, kept, files = [], [], {}
    new = kit_files()
    for rel, h in sorted(new.items()):
        dst = target_of(rel, os_root, name, layout)
        key = dst.relative_to(os_root).as_posix()
        files[key] = h
        if not dst.exists():
            copy(KIT / rel, dst, apply, log, 'add')
            continue
        cur = sha(dst)
        if cur == h:
            continue
        if key in old and cur == old[key]:
            copy(KIT / rel, dst, apply, log, 'update')
            continue
        if key in old and h == old[key]:
            kept.append(key)
            files[key] = old[key]
            continue
        log.append('archive your changed %s -> %s' % (key, archive / key))
        if apply:
            (archive / key).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(dst), str(archive / key))
        copy(KIT / rel, dst, apply, log, 'update')
    for key in sorted(set(old) - set(files)):
        p = os_root / key
        if p.exists():
            log.append('retired from the kit, moved to %s' % (archive / key))
            if apply:
                (archive / key).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), str(archive / key))
    cfg = proj / 'config.json'
    if cfg.exists():
        theirs = json.loads(cfg.read_text())
        added = merge_new_keys(theirs, json.loads((KIT / 'reels' / 'templates' / 'config.example.json').read_text()))
        if added:
            log.append('config.json gains new settings (your values untouched): %s' % ', '.join(added))
            if apply:
                cfg.write_text(json.dumps(theirs, indent=1, ensure_ascii=False) + '\n')
    for theirs_file, tmpl in THEIRS_TEMPLATES.items():
        if not (proj / theirs_file).exists():
            log.append('make yours %s (new in this version)' % (proj / theirs_file))
            if apply:
                (proj / theirs_file).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(KIT / 'reels' / tmpl), str(proj / theirs_file))
    link_skills(os_root, layout, apply, log)
    for k in kept:
        log.append('kept your changed %s (this version does not change it)' % k)
    if apply:
        info.update({'version': version(), 'updated_at': datetime.datetime.now().astimezone().isoformat(timespec='seconds'), 'files': files})
        ipath.write_text(json.dumps(info, indent=1, sort_keys=True) + '\n')
    for line in log or ['already up to date']:
        print(('' if apply else '[dry run] ') + line)
    if not apply and log:
        print('Nothing changed. Run again with --apply.')


def check(os_root):
    os_root = os_root.resolve()
    found = list((os_root / 'projects').glob('*/.kit/installed.json'))
    if not found:
        raise SystemExit('No reels-os install found under %s/projects.' % os_root)
    info = json.loads(found[0].read_text())
    missing, changed = [], []
    for key, h in sorted(info['files'].items()):
        p = os_root / key
        if not p.exists():
            missing.append(key)
        elif sha(p) != h:
            changed.append(key)
    name = info['name']
    router = any(('projects/%s' % name) in (os_root / f).read_text() for f in ('CLAUDE.md', 'AGENTS.md') if (os_root / f).exists())
    links = [s for s in skill_names() if not (os_root / '.claude' / 'skills' / s / 'SKILL.md').exists()]
    print('reels-os %s in projects/%s (skills: %s)' % (info['version'], name, info.get('skills_layout')))
    print('%s %d kit files missing' % ('PASS' if not missing else 'FAIL', len(missing)))
    for m in missing[:20]:
        print('     missing ' + m)
    print('NOTE %d kit files you changed (an update keeps a copy of each in archives/)' % len(changed) if changed else 'PASS no kit files changed')
    for c in changed[:20]:
        print('     changed ' + c)
    print('%s router line for projects/%s in CLAUDE.md or AGENTS.md' % ('PASS' if router else 'WARN', name))
    print('%s skills Claude Code can load%s' % ('PASS' if not links else 'FAIL', (': missing ' + ', '.join(links)) if links else ''))
    sys.exit(1 if missing or links else 0)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('install')
    s.add_argument('--os', required=True)
    s.add_argument('--name', default='reels')
    s.add_argument('--apply', action='store_true')
    s = sub.add_parser('update')
    s.add_argument('--os', required=True)
    s.add_argument('--apply', action='store_true')
    s = sub.add_parser('check')
    s.add_argument('--os', required=True)
    sub.add_parser('manifest')
    a = ap.parse_args()
    if a.cmd == 'install':
        install(Path(a.os).expanduser(), a.name, a.apply)
    elif a.cmd == 'update':
        update(Path(a.os).expanduser(), a.apply)
    elif a.cmd == 'check':
        check(Path(a.os).expanduser())
    else:
        manifest()


if __name__ == '__main__':
    main()
