"""Run on an unmodified checkout before and after development. No network or hardware."""
import ast
import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'trainer'))
import trainer as t

LOCK = ROOT / 'tests' / 'preservation.json'
FILES = ['index.js', 'synth.js', 'charstyle.js', 'marinara/st-compat.js',
         'trainer/specialist.py', 'trainer/hybrid.py', 'trainer/visual.py']
FUNCTIONS = set('act_menu frame_prompt visual_request vlm_query verify_contact chat norm_label '
                'parse_vlm supports refine preserve_contact broad_suggestion label_window '
                'query_window load_taste choose_motifs cut_motifs'.split())


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def protected():
    records = {p: digest((ROOT / p).read_text(encoding='utf-8')) for p in FILES}
    src = (ROOT / 'trainer/trainer.py').read_text(encoding='utf-8')
    for node in ast.parse(src).body:
        if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS:
            records[node.name] = digest(ast.get_source_segment(src, node))
    for name in ('BUILTIN_ACTS', 'CONTACTS', 'IGNORE_DEFAULT'):
        value = getattr(t, name)
        records[name] = digest(json.dumps(sorted(value) if isinstance(value, set) else value, sort_keys=True))
    return records


class Contract(unittest.TestCase):
    def test_protected_surface(self):
        baseline = json.loads(LOCK.read_text())
        actual = protected()
        changed = sorted(k for k in set(actual) | set(baseline) if actual.get(k) != baseline.get(k))
        self.assertFalse(changed, 'Review behavior with owner before changing lock: ' + str(changed))

    def test_request_and_category_round_trip(self):
        labels = t.DEFAULT_LABELS + ['custom_motion']
        args = SimpleNamespace(model='selected-model', vlm_url='http://127.0.0.1:1234/v1',
                               api_key='', timeout=5, hints={})
        windows = []
        for i, label in enumerate(labels):
            reply = dict(act=label, contacts=[t.CONTACTS.get(label, 'other')]*4,
                         changed=False, confidence=.96, movement='original note')
            payload = json.dumps({'choices':[{'message':{'content':json.dumps(reply)}}]}).encode()
            with patch.object(t.urllib.request, 'urlopen', return_value=io.BytesIO(payload)) as request:
                pred = t.vlm_query(args, [b'x']*4, 0, 3, None, labels)
            req = request.call_args.args[0]
            self.assertEqual(req.full_url, args.vlm_url + '/chat/completions')
            body = json.loads(req.data)
            self.assertEqual(body['model'], args.model)
            self.assertEqual(pred['act'], label)
            self.assertIn(label, body['messages'][-1]['content'][0]['text'])
            w = dict(start=i*5, end=i*5+4, strokes=[[i*5000+j*500, 20+60*(j%2)] for j in range(9)])
            if label == 'titjob':
                pred['verification'] = reply['contacts']
            windows.append(t.label_window(w, pred, None))
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            p = Path(d)/'fixture.analysis.json'
            p.write_text(json.dumps(dict(video='fixture.mp4', windows=windows, complete=True)))
            before = p.read_bytes()
            out = Path(d)/'library.json'
            t.build(SimpleNamespace(analyses=[d], out=str(out), min_confidence=.5, ignore=None,
                                    taste=None, max_motifs=60, summary_url='', summary_model=''))
            self.assertEqual(p.read_bytes(), before)
            self.assertEqual(set(json.loads(out.read_text())['acts']), set(labels)-{'other'})

    def test_manual_override_keeps_original_evidence(self):
        original = dict(act='handjob', confidence=.99, notes='wrong')
        w = t.label_window({}, original, dict(act='custom_motion', notes='owner'))
        self.assertEqual((w['source'], w['act'], w['notes'], w['vlm']),
                         ('manual', 'custom_motion', 'owner', original))


if __name__ == '__main__':
    unittest.main()
