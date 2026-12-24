#!/usr/bin/env python3
"""Sort your transcripts into your words and everyone else's. The other voice tools read what this writes.

  python3 tools/voice/voice_ingest.py scan [--json]
      every file in voice-data/recordings (subfolders too): its format, its speaker labels with word counts,
      and what build will do with it
  python3 tools/voice/voice_ingest.py build --me "Label" [--me "Label 2"] [--not-me PATH] [--keep-duplicates]
      voice-data/corpus/me_turns.jsonl   your turns: source file, speaker, start time if known, text
      voice-data/corpus/others.txt       everyone else, one turn a line: a comparison baseline, never quoted
      voice-data/corpus/sources.csv      every file with its format, date, word counts and what happened to it

--me and --not-me are saved in voice-data/speakers.json and reused; give them again to replace the saved list.
--me matches a label without case, "Sam*" matches every label that starts with Sam, and a Fathom email works too.
A file with no speaker labels counts as yours (your own reels, voice memos, a solo podcast) unless --not-me
names it or its folder (paths relative to the recordings folder). One talk saved twice (an .srt and a .txt) is used once.

Reads .vtt .srt .sbv (with or without "Name: text"), Zoom transcript and chat .txt, "Name  00:00" headers
(Otter, Riverside, Descript, Teams), "Name: text" lines, Fathom JSON (fathom_pull.py), ElevenLabs, Whisper
and AssemblyAI JSON, .csv or .tsv with a text column, .docx, and plain .txt or .md.
"""
import argparse
import csv
import html
import io
import json
import os
import re
import sys
import zipfile
import zlib
from collections import Counter
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit_config as kc  # noqa: E402

DATA = kc.PROJECT / 'voice-data'
INBOX = DATA / 'recordings'
CORPUS = DATA / 'corpus'
ANALYSIS = DATA / 'analysis'
SPEAKERS = DATA / 'speakers.json'

GAP_S = 2.5
PASSAGE_WORDS = 40
QUOTES = {0x2018: "'", 0x2019: "'", 0x201b: "'", 0x02bc: "'", 0x201c: '"', 0x201d: '"',
          0x00a0: ' ', 0x2009: ' ', 0x202f: ' '}
INVISIBLE = re.compile('[%s]' % ''.join(chr(c) for c in (0x200b, 0x200c, 0x200d, 0x2060, 0xfeff, 0xad)))
WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*%?")
SENT = re.compile(r'(?<=[.?!])\s+|(?<=[.?!]["\')\]])\s+')
STOP = set('''a about after again all also am an and any are as at be because been before being but by can could
did do does doing don't down for from get got had has have he her here him his how i i'm if in into is it it's its
just me more most my no not now of off on one only or other our out over so some such than that that's the their
them then there these they this those through to too up us very was we were what when where which while who why
will with would you you're your'''.split())

MEDIA = {'.mp3', '.m4a', '.wav', '.aac', '.flac', '.ogg', '.opus', '.aif', '.aiff', '.caf', '.mp4', '.mov', '.m4v',
         '.webm', '.mkv', '.avi'}
IMAGES = {'.png', '.jpg', '.jpeg', '.heic', '.gif', '.webp', '.tif', '.tiff'}
SKIP_WHY = {'.pdf': 'PDF: save it as .txt or .docx', '.doc': 'old Word file: save it as .docx',
            '.rtf': 'RTF: save it as .txt or .docx', '.pages': 'Pages file: export it as .docx',
            '.odt': 'save it as .docx', '.zip': 'zip file: unzip it into the recordings folder',
            '.xlsx': 'spreadsheet: save it as .csv', '.numbers': 'spreadsheet: export it as .csv'}
SUBTITLE_EXTS = {'.vtt', '.srt', '.sbv'}
MD_EXTS = {'.md', '.markdown'}

NOT_SPEAKERS = set(x.strip() for x in '''note,notes,tip,tips,step,hook,hooks,body,cta,intro,outro,title,caption,
captions,summary,keywords,summary keywords,speakers,transcript,transcription,date,time,duration,location,subject,re,
cc,bcc,from,to,topic,topics,agenda,action items,next steps,takeaway,takeaways,key takeaways,chapter,chapters,part,
scene,shot,b-roll,broll,music,sound,sfx,text,on screen,text on screen,description,tags,hashtags,link,links,url,
website,source,sources,example,examples,warning,important,update,edit,ps,p.s,goal,goals,problem,solution,result,
results,overview,background,context,conclusion,recap,reminder,quote,idea,ideas,draft,version,option,angle,format,
length,status,owner,deadline,ingredients,method,directions,instructions,equipment,materials,why,how,what,who,when,
where,so,and,but,then,now,also,because,if,here,there,well,okay,ok,yes,no,today,tomorrow,yesterday,monday,tuesday,
wednesday,thursday,friday,saturday,sunday,morning,afternoon,evening,night,applause,laughter,laughs,laughing,
inaudible,crosstalk,silence,foreign,cheering,noise,background noise,pause,unintelligible,blank_audio,phone,email,
address,total,price,cost'''.split(','))
CONNECTORS = {'de', 'da', 'das', 'do', 'dos', 'del', 'della', 'di', 'du', 'la', 'le', 'van', 'von', 'der', 'den',
              'ter', 'bin', 'ibn', 'al', 'el', 'y', 'e', 'st', 'st.', 'and', '&'}
SPEAKERISH = re.compile(r'(?i)^(?:speaker|spk|participant|guest|host|co-?host|interviewer|interviewee|moderator|'
                        r'caller|audience(?: member)?|unknown(?: speaker)?)[\s_#-]*\w{0,3}$')

TS = r'(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?'
TSL = r'(?:\d+:)?\d{1,2}:\d{1,2}(?:[.,]\d{1,3})?'
TIMING = re.compile(r'^\s*(?P<a>%s)\s*(?:-->|,)\s*(?P<b>%s)(?:\s|$)' % (TSL, TSL))
PURE_TS = re.compile(r'^[\[(]?%s[\])]?$' % TS)
LEAD_TS = re.compile(r'^[\[(]?%s[\])]?\s*[-|]?\s*' % TS)
MD_BOLD = re.compile(r'^\*\*([^*]{1,60})\*\*')
MD_MARK = re.compile(r'^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+]\s+)')
ZOOM_CHAT = re.compile(r'^(?P<ts>%s)\s+From\s+(?P<label>.+?)(?:\s+to\s+.+?)?\s*:\s*(?P<text>.*)$' % TS)
ZOOM_HEAD = re.compile(r'^\[(?P<label>[^\]]{1,60})\]\s*(?P<ts>%s)?\s*:?$' % TS)
INLINE_TS = re.compile(r'^[\[(]?(?P<ts>%s)[\])]?\s*[-|]?\s*(?:>>\s*)?(?P<label>[^:\[\]]{1,48}?)\s*:\s+(?P<text>\S.*)$' % TS)
INLINE_TS2 = re.compile(r'^(?:>>\s*)?(?P<label>[^:\[\]()]{1,48}?)\s*[\[(](?P<ts>%s)[\])]\s*:?\s+(?P<text>\S.*)$' % TS)
HEAD_PAREN = re.compile(r'^(?P<label>[^:\[\]()]{1,48}?)\s*[\[(](?P<ts>%s)[\])]\s*:?$' % TS)
HEAD_TRAIL = re.compile(r'^(?P<label>[^:|\[\]]{1,48}?)\s*(?:\||\s-|,)?\s+(?P<ts>%s)$' % TS)
HEAD_LEAD = re.compile(r'^[\[(]?(?P<ts>%s)[\])]?\s*[-|]?\s*(?P<label>[^:\[\]]{1,48}?)\s*:?$' % TS)
BRACKET_INLINE = re.compile(r'^\[(?P<label>[^\]]{1,48})\]\s*:?\s*(?P<text>\S.*)$')
INLINE = re.compile(r'^(?:>>\s*)?(?P<label>[^:\[\]]{1,48}?)\s*:\s+(?P<text>\S.*)$')
LABEL_ONLY = re.compile(r'^(?:>>\s*)?(?P<label>[^:\[\]]{1,48}):$')
LINE_RXS = ((INLINE_TS, 'inline'), (INLINE_TS2, 'inline'), (HEAD_PAREN, 'head'), (HEAD_TRAIL, 'head'),
            (HEAD_LEAD, 'head'), (BRACKET_INLINE, 'inline'), (INLINE, 'inline'), (LABEL_ONLY, 'head'))
FOOTER = re.compile(r'(?i)^(?:transcribed by|transcript generated by|this transcript was)\b')
CHAT_NOISE = re.compile(r'^(?:Reacted to |Removed a .{0,30}reaction|Replying to )')
VOICE = re.compile(r'<v(?:\.[\w.-]+)*\s+([^>]+)>')
TAG = re.compile(r'<[^<>]{0,300}>')
ASS = re.compile(r'\{\\[^}]{0,200}\}')
SOUND = (r'laugh\w*|chuckl\w*|giggl\w*|music|applause|inaudible|crosstalk|cross talk|silence|cough\w*|sigh\w*|'
         r'pause|background noise|noise|unintelligible|indiscernible|clears throat|foreign|cheering|blank_audio|no audio')
ANNOT = re.compile(r'\[[^\]]{0,80}\]|\((?:%s)[^)]{0,30}\)|\*(?:%s)\*' % (SOUND, SOUND), re.I)
DATE_OK = re.compile(r'^\d{4}-\d{2}-\d{2}$')
PATH_DATES = (re.compile(r'(?<!\d)((?:19|20)\d{2})[-_. ](0[1-9]|1[0-2])[-_. ](0[1-9]|[12]\d|3[01])(?!\d)'),
              re.compile(r'(?<!\d)((?:19|20)\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)'))
W_NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def norm(text):
    return text.translate(QUOTES)


def tokens(text):
    return WORD.findall(norm(text).lower())


def sentences(text):
    return [s.strip() for s in SENT.split(text.strip()) if s.strip()]


def load_turns():
    p = CORPUS / 'me_turns.jsonl'
    if not p.exists():
        raise SystemExit('No corpus yet. Run: python3 tools/voice/voice_ingest.py build --me "Your label"')
    with p.open(encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def load_others():
    p = CORPUS / 'others.txt'
    return p.read_text(encoding='utf-8') if p.exists() else ''


def stamp():
    try:
        return kc.now().isoformat(timespec='seconds')
    except (OSError, ValueError):  # a missing or broken config.json must not stop the voice tools
        return datetime.now().astimezone().isoformat(timespec='seconds')


def where(t):
    return ' '.join(x for x in (t.get('date'), t.get('source'), t.get('ts')) if x)


def comma(n):
    return '{:,}'.format(n)


def read_text(path):
    raw = Path(path).read_bytes()
    if raw.startswith(b'\xef\xbb\xbf'):
        text = raw[3:].decode('utf-8', 'replace')
    elif raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = raw.decode('utf-16', 'replace')
    elif len(raw) > 3 and raw[1:2] == b'\x00' and raw[3:4] == b'\x00':
        text = raw.decode('utf-16-le', 'replace')
    else:
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError:
            text = raw.decode('cp1252', 'replace')
    return INVISIBLE.sub('', text.replace('\r\n', '\n').replace('\r', '\n'))


def parse_ts(s):
    if s is None or s == '':
        return None
    if isinstance(s, (int, float)):
        return round(float(s), 3)
    s = str(s).strip().strip('[]()').replace(',', '.')
    try:
        total = 0.0
        for part in s.split(':'):
            total = total * 60 + float(part)
        return round(total, 3)
    except ValueError:
        return None


def fmt_ts(sec):
    if sec is None:
        return ''
    sec = int(sec)
    return '%d:%02d:%02d' % (sec // 3600, sec % 3600 // 60, sec % 60)


def clean(text, markup=False):
    if markup:
        text = TAG.sub('', ASS.sub('', text))
    if '&' in text:
        text = html.unescape(text)
    return ' '.join(ANNOT.sub(' ', text).split())


def norm_label(label):
    return ' '.join(str(label).strip().strip('*').split())


def name_like(label):
    s = norm_label(label)
    low = s.casefold()
    if not s or len(s) > 48 or low in NOT_SPEAKERS or low.rstrip('.') in NOT_SPEAKERS:
        return False
    if SPEAKERISH.match(s):
        return True
    if re.search(r'[?!;"]|https?:|www\.|\.com\b', s, re.I) or not re.search(r'[^\W\d_]', s):
        return False
    words = s.split()
    if len(words) > 5:
        return False
    first = words[0].lstrip('(')
    if not first or not (first[0].isupper() or s.isupper()):
        return False
    for w in words[1:]:
        w = w.strip('()[],')
        if w and not (w[0].isupper() or w[0].isdigit() or w.casefold() in CONNECTORS):
            return False
    return True


def accept(cand, units=None):
    """Labels that are really speakers: they repeat, and in a "Name: text" file (units = its lines) they cover
    enough lines. Once one label repeats, a speaker who talked only once counts too, so their words are not
    handed to the person before them. Without units (header lines) that is always the case."""
    acc = {k for k, n in cand.items() if n >= 2}
    if not acc:
        return set()
    cover = sum(cand[k] for k in acc)
    if units and len(acc) < 2 and cover * 10 < units:
        return set()
    if not units or len(acc) >= 2 or cover * 10 >= 3 * units:
        acc |= set(cand)
    return acc


def new_seg(speaker, start, text, brk, email=''):
    return {'speaker': speaker or '', 'start': start, 'text': text or '', 'brk': bool(brk), 'email': email or ''}


def subtitle_cues(text):
    """Cues with their times and text lines. A cue id (an SRT number or a VTT name) is the line right before a
    timing line with no blank line between them; caption text can itself follow a blank-looking line (YouTube)."""
    cues, pending, state = [], [], {'cur': None, 'gap': False}
    in_block, blank = False, True

    def flush(drop_id):
        items = pending[:]
        del pending[:]
        if drop_id and items and not state['gap'] and (items[-1][1] or items[-1][0].isdigit()):
            items.pop()
        if state['cur'] is not None:
            state['cur']['lines'].extend(t for t, _ in items)

    for line in text.split('\n'):
        s = line.strip()
        m = TIMING.match(s)
        if m:
            flush(True)
            state['cur'] = {'start': parse_ts(m.group('a')), 'end': parse_ts(m.group('b')), 'lines': []}
            cues.append(state['cur'])
            in_block, blank, state['gap'] = False, False, False
            continue
        if not s:
            in_block, blank, state['gap'] = False, True, True
            continue
        if in_block:
            continue
        if blank and re.match(r'(?:NOTE|STYLE|REGION)\b', s):
            in_block = True
            continue
        if state['cur'] is None and s.upper().startswith('WEBVTT'):
            continue
        pending.append((s, blank))
        blank, state['gap'] = False, False
    flush(False)
    return cues


def subtitle_segments(cues):
    rows, cand, first, voices = [], Counter(), Counter(), False
    for c in cues:
        items = []
        for raw in c['lines']:
            v = VOICE.search(raw)
            s = TAG.sub('', ASS.sub('', raw))
            s = html.unescape(s).strip() if '&' in s else s.strip()
            change = s.startswith('>>')
            if change:
                s = s.lstrip('>').strip()
            if s.startswith('- '):
                s, change = s[2:], True
            s = s.replace('>>', ' ')
            label, rest = '', s
            if v:
                label, voices = norm_label(v.group(1)), True
            else:
                m = INLINE.match(s) or BRACKET_INLINE.match(s)
                if m and name_like(m.group('label')):
                    label, rest = norm_label(m.group('label')), m.group('text')
                    cand[label.casefold()] += 1
            items.append({'voice': bool(v), 'label': label, 'text': rest, 'raw': s, 'change': change})
        if len(items) >= 2 and not items[0]['label'] and ':' not in items[0]['raw'] and name_like(items[0]['raw']):
            first[norm_label(items[0]['raw']).casefold()] += 1
        rows.append(items)
    units = max(len(cues), 1)
    acc = accept(cand, units)
    acc_first = {k for k, n in first.items() if n >= 2}
    if sum(first[k] for k in acc_first) * 10 < 3 * units:
        acc_first = set()
    labeled = voices or bool(acc) or bool(acc_first)
    segs, cur, last, prev_end = [], '', None, None
    for c, items in zip(cues, rows):
        brk = prev_end is None or (c['start'] is not None and c['start'] - prev_end >= GAP_S)
        if c['end'] is not None:
            prev_end = c['end']
        for i, it in enumerate(items):
            text = it['raw']
            if it['voice'] or (it['label'] and it['label'].casefold() in acc):
                cur, text = it['label'], it['text']
            elif i == 0 and len(items) >= 2 and norm_label(it['raw']).casefold() in acc_first:
                cur = norm_label(it['raw'])
                continue
            elif it['change']:
                brk = True
                if labeled:
                    cur = ''
            text = clean(text)
            if not text:
                continue
            if text == last and len(text.split()) >= 3:
                continue
            last = text
            segs.append(new_seg(cur if labeled else '', c['start'], text, brk))
            brk = False
    return segs, labeled


def classify(s):
    if not s:
        return ('blank', '', None, '')
    if FOOTER.match(s) or TIMING.match(s):
        return ('noise', '', None, '')
    if PURE_TS.match(s):
        return ('ts', '', parse_ts(s), '')
    s = MD_BOLD.sub(r'\1', s)
    m = ZOOM_CHAT.match(s)
    if m and norm_label(m.group('label')).casefold() not in NOT_SPEAKERS:
        return ('chat', norm_label(m.group('label')), parse_ts(m.group('ts')), m.group('text'))
    m = ZOOM_HEAD.match(s)
    if m and norm_label(m.group('label')).casefold() not in NOT_SPEAKERS and (m.group('ts') or name_like(m.group('label'))):
        return ('zoom' if m.group('ts') else 'head', norm_label(m.group('label')), parse_ts(m.group('ts')), '')
    for rx, kind in LINE_RXS:
        m = rx.match(s)
        if m and name_like(m.group('label')):
            g = m.groupdict()
            return (kind, norm_label(g['label']), parse_ts(g.get('ts')), LEAD_TS.sub('', g.get('text') or ''))
    return ('text', '', None, s)


def text_segments(text, md=False):
    raw = [line.strip() for line in text.split('\n')]
    if md:
        raw = [MD_MARK.sub('', line) for line in raw]
    rows = [classify(s) for s in raw]
    for i in range(len(rows) - 1):
        if rows[i][0] == 'text' and rows[i + 1][0] == 'ts' and ':' not in rows[i][3] and name_like(rows[i][3]):
            rows[i] = ('head', norm_label(rows[i][3]), rows[i + 1][2], '')
            rows[i + 1] = ('noise', '', None, '')
    content = sum(1 for r in rows if r[0] not in ('blank', 'ts', 'noise')) or 1
    cand = {k: Counter() for k in ('chat', 'zoom', 'head', 'inline')}
    for kind, label, _, _ in rows:
        if kind in cand:
            cand[kind][label.casefold()] += 1
    acc = set(cand['zoom'])
    if sum(cand['chat'].values()) >= 2:
        acc |= set(cand['chat'])
    acc |= accept(cand['head'])
    acc |= accept(cand['inline'], content)
    used = {k: sum(n for key, n in cand[k].items() if key in acc) for k in cand}
    fmt = 'plain text'
    if acc:
        fmt = {'chat': 'zoom chat', 'zoom': 'zoom transcript', 'head': 'name + time headers',
               'inline': 'name: text'}[max(used, key=lambda k: used[k])]
    segs, cur, open_seg, pending, brk = [], '', None, None, True
    for (kind, label, ts, txt), s in zip(rows, raw):
        if kind == 'blank':
            brk = True
            continue
        if kind == 'noise':
            continue
        if kind == 'ts':
            pending, brk = ts, True
            continue
        if kind in cand and label.casefold() in acc:
            cur = label
            open_seg = new_seg(cur, ts if ts is not None else pending, txt, True)
            segs.append(open_seg)
            pending, brk = None, False
            continue
        line = LEAD_TS.sub('', MD_BOLD.sub(r'\1', s))
        if not line:
            continue
        if open_seg is not None and open_seg['speaker'] == cur and (not brk or not open_seg['text']):
            open_seg['text'] = (open_seg['text'] + ' ' + line).strip()
        else:
            open_seg = new_seg(cur, pending, line, brk)
            segs.append(open_seg)
        pending, brk = None, False
    out = []
    for sg in segs:
        sg['text'] = clean(sg['text'])
        if sg['text'] and not (fmt == 'zoom chat' and CHAT_NOISE.match(sg['text'])):
            out.append(sg)
    return out, bool(acc), fmt


def is_subtitles(text, by_ext):
    lines = [line for line in text.split('\n') if line.strip()]
    timing = sum(1 for line in lines if TIMING.match(line))
    return timing >= 1 if by_ext else (timing >= 2 and timing * 100 >= 15 * max(len(lines), 1))


def docx_paragraphs(path):
    with zipfile.ZipFile(str(path)) as z:
        root = ElementTree.fromstring(z.read('word/document.xml'))
    out = []
    for p in root.iter(W_NS + 'p'):
        parts = []
        for el in p.iter():
            if el.tag == W_NS + 't' and el.text:
                parts.append(el.text)
            elif el.tag == W_NS + 'tab':
                parts.append('\t')
            elif el.tag in (W_NS + 'br', W_NS + 'cr'):
                parts.append('\n')
        out.append(''.join(parts))
    return out


def speaker_name(sp):
    if isinstance(sp, bool) or sp is None:
        return ''
    if isinstance(sp, (int, float)):
        return 'speaker %d' % int(sp)
    return norm_label(sp)


def fathom_meetings(obj):
    if isinstance(obj, dict) and isinstance(obj.get('transcript'), list):
        return [obj]
    items = obj.get('items') if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        return []
    return [m for m in items if isinstance(m, dict) and isinstance(m.get('transcript'), list)]


def word_items(obj):
    items = obj.get('words') if isinstance(obj, dict) else obj
    if not isinstance(items, list) or not items:
        return None
    good = [x for x in items if isinstance(x, dict) and isinstance(x.get('text', x.get('word')), str)]
    if len(good) < 0.9 * len(items):
        return None
    if sum(len(str(x.get('text', x.get('word'))).split()) for x in good) > 2.5 * len(good):
        return None
    return good


def words_to_segments(items):
    spacing = any(x.get('type') == 'spacing' for x in items)
    segs, buf, sp, start, last_end = [], [], None, None, None

    def close():
        if buf:
            segs.append(new_seg(sp, start, ('' if spacing else ' ').join(buf), True))
        del buf[:]

    for x in items:
        kind = x.get('type')
        if kind == 'audio_event':
            continue
        text = x.get('text', x.get('word')) or ''
        if kind == 'spacing':
            if buf:
                buf.append(text)
            continue
        who = speaker_name(x.get('speaker_id', x.get('speaker')))
        st = parse_ts(x.get('start'))
        if buf and (who != sp or (st is not None and last_end is not None and st - last_end >= GAP_S)):
            close()
        if not buf:
            sp, start = who, st
        buf.append(text if spacing else text.strip())
        last_end = parse_ts(x.get('end')) if x.get('end') is not None else st
    close()
    return segs


def json_record(text):
    obj = json.loads(text)
    meetings = fathom_meetings(obj)
    if meetings:
        segs, title, day, recorder = [], '', '', None
        for m in meetings:
            title = title or m.get('title') or m.get('meeting_title') or ''
            day = day or str(m.get('recording_start_time') or m.get('scheduled_start_time') or m.get('created_at') or '')[:10]
            rb = m.get('recorded_by')
            if recorder is None and isinstance(rb, dict) and (rb.get('name') or rb.get('email')):
                recorder = (rb.get('name') or '', rb.get('email') or '')
            for e in m['transcript']:
                if not isinstance(e, dict):
                    continue
                sp = e.get('speaker')
                if isinstance(sp, dict):
                    label = sp.get('display_name') or sp.get('name') or ''
                    email = sp.get('matched_calendar_invitee_email') or sp.get('email') or ''
                else:
                    label, email = speaker_name(sp), ''
                segs.append(new_seg(norm_label(label), parse_ts(e.get('timestamp', e.get('start'))),
                                    clean(e.get('text') or ''), True, email))
        return {'format': 'fathom json', 'segments': segs, 'labeled': any(s['speaker'] for s in segs),
                'title': title, 'date': day, 'recorder': recorder}
    words = word_items(obj)
    if words:
        segs = words_to_segments(words)
        for s in segs:
            s['text'] = clean(s['text'])
        return {'format': 'words json', 'segments': segs, 'labeled': any(s['speaker'] for s in segs)}
    holder = obj if isinstance(obj, dict) else {'segments': obj}
    results = holder.get('results') if isinstance(holder.get('results'), dict) else {}
    for key, items in (('utterances', holder.get('utterances')), ('segments', holder.get('segments')),
                       ('utterances', results.get('utterances'))):
        if not isinstance(items, list) or not items or not all(isinstance(x, dict) for x in items):
            continue
        starts = [x.get('start') for x in items if isinstance(x.get('start'), (int, float))]
        ms = bool(starts) and all(isinstance(v, int) for v in starts) and max(starts) >= 10000
        segs, prev_end = [], None
        for x in items:
            st = parse_ts(x.get('start'))
            if st is not None and ms:
                st = round(st / 1000.0, 3)
            brk = prev_end is None or (st is not None and st - prev_end >= GAP_S)
            end = parse_ts(x.get('end'))
            prev_end = (end / 1000.0 if ms else end) if end is not None else st
            segs.append(new_seg(speaker_name(x.get('speaker')), st, clean(x.get('text') or x.get('transcript') or ''), brk))
        return {'format': key + ' json', 'segments': segs, 'labeled': any(s['speaker'] for s in segs)}
    for key in ('text', 'transcript'):
        if isinstance(holder.get(key), str):
            segs, labeled, fmt = text_segments(holder[key])
            return {'format': 'text json', 'segments': segs, 'labeled': labeled}
    raise ValueError('unknown JSON shape')


def csv_record(text, delim):
    rdr = csv.DictReader(io.StringIO(text), delimiter=delim)
    cols = {(f or '').strip().casefold(): f for f in (rdr.fieldnames or [])}

    def col(*names):
        return next((cols[n] for n in names if n in cols), None)

    tc = col('text', 'transcript', 'utterance', 'content', 'sentence', 'caption', 'message', 'body', 'words')
    if not tc:
        raise ValueError('no text column')
    sc = col('speaker', 'speaker name', 'speaker_name', 'speaker label', 'speaker_label', 'name', 'participant',
             'author', 'from', 'user')
    st = col('start', 'start time', 'start_time', 'starttime', 'start (s)', 'timestamp', 'time', 'begin', 'in')
    segs = []
    for row in rdr:
        t = clean(row.get(tc) or '')
        if t:
            segs.append(new_seg(norm_label(row.get(sc) or '') if sc else '', parse_ts(row.get(st)) if st else None, t, True))
    return {'format': delim == '\t' and 'tsv' or 'csv', 'segments': segs, 'labeled': any(s['speaker'] for s in segs)}


def read_any(path, ext):
    if ext == '.docx':
        paras = docx_paragraphs(path)
        joined = '\n'.join(paras)
        if is_subtitles(joined, False):
            segs, labeled = subtitle_segments(subtitle_cues(joined))
            return {'format': 'docx (timed)', 'segments': segs, 'labeled': labeled}
        segs, labeled, fmt = text_segments('\n\n'.join(paras))
        return {'format': 'docx (%s)' % fmt, 'segments': segs, 'labeled': labeled}
    if ext not in SUBTITLE_EXTS | MD_EXTS | {'.txt', '.text', '.json', '.csv', '.tsv'}:
        with open(str(path), 'rb') as f:
            if b'\x00' in f.read(4096):
                return None
    text = read_text(path)
    if ext == '.json':
        return json_record(text)
    if ext in ('.csv', '.tsv'):
        return csv_record(text, '\t' if ext == '.tsv' else ',')
    if ext in SUBTITLE_EXTS or is_subtitles(text, False):
        segs, labeled = subtitle_segments(subtitle_cues(text))
        return {'format': ext.lstrip('.') if ext in SUBTITLE_EXTS else 'subtitles in %s' % (ext or 'file'),
                'segments': segs, 'labeled': labeled}
    segs, labeled, fmt = text_segments(text, md=ext in MD_EXTS)
    return {'format': fmt, 'segments': segs, 'labeled': labeled}


def path_date(rel):
    for part in reversed(Path(rel).parts):
        for rx in PATH_DATES:
            m = rx.search(part)
            if m:
                return '%s-%s-%s' % m.groups()
    return ''


def parse_file(path):
    rel = path.relative_to(INBOX).as_posix()
    ext = path.suffix.lower()
    rec = {'rel': rel, 'path': path, 'format': ext.lstrip('.') or 'file', 'status': 'ok', 'note': '', 'segments': [],
           'labeled': False, 'solo': True, 'title': path.stem, 'date': '', 'date_source': '', 'recorder': None,
           'dup_of': '', 'not_me': False}
    why = SKIP_WHY.get(ext) or ('audio or video: transcribe it first' if ext in MEDIA else
                                'image: not a transcript' if ext in IMAGES else '')
    if not why:
        try:
            got = read_any(path, ext)
        except Exception as e:  # one unreadable file must not stop the rest; it is listed as skipped instead
            got, why = None, 'could not read it (%s: %s)' % (type(e).__name__, str(e)[:80])
        if got is None and not why:
            why = 'not a transcript format'
        if got:
            rec.update(got)
    if why:
        rec.update(status='skipped', note=why)
        return rec
    labels = {s['speaker'].casefold() for s in rec['segments'] if s['speaker']}
    if rec['labeled'] and len(labels) == 1:
        only = next(iter(labels))
        if SPEAKERISH.match(only) or len(only) <= 2:
            for s in rec['segments']:
                s['speaker'] = ''
            rec['labeled'], labels = False, set()
    rec['labeled'] = rec['labeled'] and bool(labels)
    rec['solo'] = len(labels) <= 1
    rec['words'] = sum(len(tokens(s['text'])) for s in rec['segments'])
    if not rec['words']:
        rec.update(status='empty', note='no words found')
    if DATE_OK.match(rec.get('date') or ''):
        rec['date_source'] = 'content'
    else:
        rec['date'] = path_date(rel)
        rec['date_source'] = 'file name' if rec['date'] else 'file date'
        if not rec['date']:
            rec['date'] = datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()
    return rec


def recording_files():
    INBOX.mkdir(parents=True, exist_ok=True)
    out = []
    for root, dirs, files in os.walk(str(INBOX)):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d != '__MACOSX')
        for f in sorted(files):
            if not f.startswith(('.', '~$')):
                out.append(Path(root) / f)
    return out


def in_paths(rel, entries):
    r = rel.casefold()
    for e in entries:
        e = e.strip().strip('/').casefold()
        if e and (r == e or r.startswith(e + '/')):
            return True
    return False


def mark_duplicates(recs):
    """Skip a file when 80% of its 8-word runs are already in one kept file (the same talk in two formats)."""
    index, order = {}, sorted((r for r in recs if r['status'] == 'ok'), key=lambda r: (not r['labeled'], -r['words'], r['rel']))
    for i, r in enumerate(order):
        toks = []
        for s in r['segments']:
            toks.extend(tokens(s['text']))
        sample = set()
        for j in range(len(toks) - 7):
            h = zlib.crc32(' '.join(toks[j:j + 8]).encode('utf-8'))
            if h % 8 == 0:
                sample.add(h)
        if len(sample) >= 4:
            hits = Counter(index[h] for h in sample if h in index)
            if hits:
                k, n = hits.most_common(1)[0]
                if n >= 0.8 * len(sample):
                    r.update(status='duplicate', dup_of=order[k]['rel'], note='same talk as ' + order[k]['rel'])
                    continue
        for h in sample:
            index.setdefault(h, i)


def survey(not_me, keep_duplicates=False):
    recs = [parse_file(p) for p in recording_files()]
    for r in recs:
        r['not_me'] = in_paths(r['rel'], not_me)
    if not keep_duplicates:
        mark_duplicates(recs)
    return recs


def load_speakers():
    if not SPEAKERS.exists():
        return {'me': [], 'not_me': []}
    try:
        d = json.loads(SPEAKERS.read_text(encoding='utf-8-sig'))
    except ValueError:
        raise SystemExit('%s is not valid JSON: fix it, or delete it and run build with --me again' % SPEAKERS)
    return {'me': [str(x) for x in d.get('me') or []], 'not_me': [str(x) for x in d.get('not_me') or []]}


def save_speakers(me, not_me):
    DATA.mkdir(parents=True, exist_ok=True)
    body = {'me': me, 'not_me': not_me, 'updated': stamp()}
    tmp = SPEAKERS.with_name(SPEAKERS.name + '.tmp')
    tmp.write_text(json.dumps(body, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(str(tmp), str(SPEAKERS))


def matcher(me):
    pats = [' '.join(p.split()).casefold() for p in me if p.strip()]

    def is_me(label, email=''):
        lab, em = label.casefold(), (email or '').casefold()
        for p in pats:
            if '*' in p:
                if fnmatchcase(lab, p) or (em and fnmatchcase(em, p)):
                    return True
            elif lab == p or (em and em == p):
                return True
        return False
    return is_me


def to_units(segs, solo):
    out = []
    for s in segs:
        n = len(tokens(s['text']))
        if not n:
            continue
        u = out[-1] if out else None
        if u and u['speaker'].casefold() == s['speaker'].casefold() and (not solo or not s['brk'] or u['words'] < PASSAGE_WORDS):
            u['text'] += ' ' + s['text']
            u['words'] += n
        else:
            out.append({'speaker': s['speaker'], 'email': s['email'], 'start': s['start'], 'text': s['text'], 'words': n})
    return out


def label_words(rec):
    words, shown, emails = Counter(), {}, {}
    for s in rec['segments']:
        key = s['speaker'].casefold()
        words[key] += len(tokens(s['text']))
        shown.setdefault(key, s['speaker'])
        if s['email']:
            emails.setdefault(key, s['email'])
    return words, shown, emails


def plan(rec, is_me):
    if rec['status'] != 'ok':
        return rec['status']
    if rec['not_me']:
        return 'not yours (--not-me)'
    if not rec['labeled']:
        return 'no labels: counted as yours'
    words, _, emails = label_words(rec)
    if any(k and is_me(k, emails.get(k, '')) for k in words):
        return 'labeled: your turns found'
    return 'labeled: none of these labels is yours yet'


def norm_rel(x):
    p = Path(os.path.expanduser(x))
    if p.is_absolute():
        try:
            return p.resolve().relative_to(INBOX.resolve()).as_posix()
        except ValueError:
            return p.as_posix()
    parts = p.as_posix().strip('/')
    for prefix in ('voice-data/recordings/', 'recordings/'):
        if parts.startswith(prefix) and not (INBOX / parts).exists():
            parts = parts[len(prefix):]
    return parts


def cmd_scan(a):
    saved = load_speakers()
    is_me = matcher(saved['me'])
    recs = survey(saved['not_me'])
    totals, files, shown, mails, recorders = Counter(), Counter(), {}, {}, Counter()
    for r in recs:
        if r['status'] != 'ok':
            continue
        words, names, emails = label_words(r)
        for k, n in words.items():
            if k:
                totals[k] += n
                files[k] += 1
                shown.setdefault(k, names[k] + (' <%s>' % emails[k] if emails.get(k) else ''))
                if emails.get(k):
                    mails.setdefault(k, emails[k])
        if r['recorder']:
            recorders['%s <%s>' % r['recorder']] += 1
    if a.json:
        out = []
        for r in recs:
            words, names, _ = label_words(r) if r['status'] == 'ok' else (Counter(), {}, {})
            out.append({'file': r['rel'], 'format': r['format'], 'status': r['status'], 'note': r['note'],
                        'plan': plan(r, is_me), 'date': r['date'], 'date_source': r['date_source'],
                        'words': r.get('words', 0), 'labeled': r['labeled'], 'not_me': r['not_me'], 'dup_of': r['dup_of'],
                        'speakers': {names[k] or '(no label)': n for k, n in words.most_common()}})
        labels = [{'label': shown[k], 'words': n, 'files': files[k], 'yours': is_me(k, mails.get(k, ''))}
                  for k, n in totals.most_common()]
        print(json.dumps({'recordings': str(INBOX), 'me': saved['me'], 'not_me': saved['not_me'], 'files': out,
                          'labels': labels, 'fathom_recorders': dict(recorders)}, indent=1, ensure_ascii=False))
        return
    print('recordings: %s (%d files)' % (INBOX, len(recs)))
    if not recs:
        print('Empty. Drop transcripts, captions or exports into it (folders are fine), then run scan again.')
        return
    print('\n  %-28s %8s  %s' % ('FORMAT', 'WORDS', 'FILE'))
    for r in recs:
        print('  %-28s %8s  %s' % (r['format'][:28] if r['status'] == 'ok' else r['status'],
                                    comma(r.get('words', 0)) if r['status'] != 'skipped' else '', r['rel']))
        if r['status'] == 'ok':
            words, names, _ = label_words(r)
            parts = ['%s %s' % (names[k] or '(no label)' if k else '(before any label)', comma(n))
                     for k, n in words.most_common()] if r['labeled'] else []
            print('  %-28s %8s  %s' % ('', '', ' | '.join(parts[:6]) + (' | ...' if len(parts) > 6 else '') if parts else plan(r, is_me)))
            if parts:
                print('  %-28s %8s  %s' % ('', '', plan(r, is_me)))
        else:
            print('  %-28s %8s  %s' % ('', '', r['note']))
    if totals:
        print('\nSPEAKER LABELS (all files)\n  %8s %6s  %s' % ('WORDS', 'FILES', 'LABEL'))
        for k, n in totals.most_common():
            print('  %8s %6d  %s%s' % (comma(n), files[k], shown[k], '   <- yours' if is_me(k, mails.get(k, '')) else ''))
    for who, n in recorders.most_common():
        print('\nFathom lists %s as the recorder of %d call%s. That is usually you.' % (who, n, '' if n == 1 else 's'))
    solo = [r for r in recs if r['status'] == 'ok' and not r['labeled']]
    if solo:
        mine = [r for r in solo if not r['not_me']]
        print('\nFiles with no labels: %d counted as yours (%s words), %d marked not yours.' % (
            len(mine), comma(sum(r['words'] for r in mine)), len(solo) - len(mine)))
    if saved['me']:
        print('\nYour labels (speakers.json): %s' % ', '.join(saved['me']))
    if saved['not_me']:
        print('Not yours (speakers.json): %s' % ', '.join(saved['not_me']))
    if any(r['labeled'] for r in recs if r['status'] == 'ok') and not saved['me']:
        print('\nNo labels picked yet. Next: python3 tools/voice/voice_ingest.py build --me "Label" [--me "Label 2"]')
    else:
        print('\nNext: python3 tools/voice/voice_ingest.py build')


def cmd_build(a):
    saved = load_speakers()
    me = [' '.join(x.split()) for x in a.me] if a.me else saved['me']
    not_me = [norm_rel(x) for x in a.not_me] if a.not_me else saved['not_me']
    save_speakers(me, not_me)
    is_me = matcher(me)
    recs = survey(not_me, a.keep_duplicates)
    CORPUS.mkdir(parents=True, exist_ok=True)
    turns, others, rows, seen, shown, unattributed = [], [], [], Counter(), {}, 0
    for r in sorted(recs, key=lambda r: (r['date'], r['rel'])):
        mine_w = other_w = none_w = 0
        words, names, emails = label_words(r) if r['status'] == 'ok' else (Counter(), {}, {})
        if r['status'] == 'ok':
            for k in words:
                if k:
                    seen[k] += words[k]
                    shown.setdefault(k, names[k])
            for u in to_units(r['segments'], r['solo']):
                if r['not_me']:
                    mine = False
                elif not r['labeled']:
                    mine = True
                elif not u['speaker']:
                    mine = None
                else:
                    mine = is_me(u['speaker'], u['email'])
                if mine is None:
                    none_w += u['words']
                elif mine:
                    mine_w += u['words']
                    turns.append({'source': r['rel'], 'format': r['format'], 'date': r['date'], 'title': r['title'],
                                  'speaker': u['speaker'], 'start': u['start'], 'ts': fmt_ts(u['start']),
                                  'words': u['words'], 'solo': r['solo'], 'text': u['text']})
                else:
                    other_w += u['words']
                    others.append(u['text'])
        unattributed += none_w
        rows.append({'source': r['rel'], 'format': r['format'], 'date': r['date'], 'date_source': r['date_source'],
                     'status': plan(r, is_me) if r['status'] == 'ok' else r['status'], 'labeled': 'yes' if r['labeled'] else 'no',
                     'me_words': mine_w, 'other_words': other_w, 'unattributed_words': none_w,
                     'me_share': round(mine_w / float(mine_w + other_w), 2) if mine_w + other_w else '',
                     'speakers': '; '.join('%s:%d' % (names[k] or '(none)', n) for k, n in words.most_common()) if r['labeled'] else '',
                     'note': r['note']})
    with (CORPUS / 'me_turns.jsonl').open('w', encoding='utf-8') as f:
        for t in turns:
            f.write(json.dumps(t, ensure_ascii=False) + '\n')
    (CORPUS / 'others.txt').write_text('\n'.join(others) + ('\n' if others else ''), encoding='utf-8')
    with (CORPUS / 'sources.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['source', 'format', 'date', 'date_source', 'status', 'labeled', 'me_words',
                                          'other_words', 'unattributed_words', 'me_share', 'speakers', 'note'])
        w.writeheader()
        w.writerows(rows)
    mine_words = sum(t['words'] for t in turns)
    used = {t['source'] for t in turns}
    print('corpus: %s of your words in %s turns and passages from %d sources; %s words from other speakers as the baseline'
          % (comma(mine_words), comma(len(turns)), len(used), comma(sum(r['other_words'] for r in rows))))
    print('your labels: %s' % (', '.join(me) if me else 'none (labeled files only feed the baseline)'))
    if not_me:
        print('not yours: %s' % ', '.join(not_me))
        for e in not_me:
            if not any(in_paths(r['rel'], [e]) for r in recs):
                print('  warning: no recordings file matches --not-me %s' % e)
    for p in me:
        if not any(is_me_one(p, k) for k in seen):
            print('  warning: no file has the label %s' % p)
    left = [(k, n) for k, n in seen.most_common() if not is_me(k)]
    if left:
        print('other labels: %s' % ', '.join('%s %s' % (shown[k], comma(n)) for k, n in left[:8]) + (' ...' if len(left) > 8 else ''))
    if unattributed:
        print('unattributed: %s words (text before the first speaker label, or after an unnamed speaker change)' % comma(unattributed))
    for r in recs:
        if r['status'] in ('skipped', 'duplicate', 'empty'):
            print('%s: %s (%s)' % (r['status'], r['rel'], r['note']))
    print('wrote %s, others.txt, sources.csv' % (CORPUS / 'me_turns.jsonl'))
    if not turns:
        print('None of these words are yours yet. Run scan, then build --me "Your label".')
        sys.exit(1)
    print('Next: python3 tools/voice/analyze.py')


def is_me_one(pattern, key):
    return matcher([pattern])(key)


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Sort transcripts in voice-data/recordings into your words and everyone else\'s.')
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('scan', help='list every file, its format and its speaker labels')
    s.add_argument('--json', action='store_true')
    b = sub.add_parser('build', help='write the corpus')
    b.add_argument('--me', action='append', default=[], metavar='LABEL', help='a speaker label that is you (repeat it)')
    b.add_argument('--not-me', action='append', default=[], metavar='PATH', help='a file or folder in the recordings folder that is not you')
    b.add_argument('--keep-duplicates', action='store_true', help='use every file even when the same talk is in two files')
    a = ap.parse_args()
    cmd_scan(a) if a.cmd == 'scan' else cmd_build(a)


if __name__ == '__main__':
    main()
