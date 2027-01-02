"""Portable checks of the frame oracle and strict two-pass comparison."""
import copy
from pathlib import Path
import tempfile
import unittest

from frames import BATCH, CASES, ENGINES, STEPS, STEMS, compare, expected_frames, parse, pixels, route, summarize


def fixture():
    expected = []
    output = []
    for case in CASES:
        for step in range(STEPS):
            if case in STEMS:
                for _ in range(BATCH):
                    expected.append([(10,0,0)])
                    output.extend(['GL 10 0 15','END'])
            output.append(f'FRAME {case} {step} 100 200')
    return output,expected


class Frames(unittest.TestCase):
    def test_reference(self):
        self.assertEqual(len({route(i) for i in range(BATCH*STEPS)}), BATCH*STEPS)
        self.assertIsNone(compare([(10,0,19)],[(10,0,0)]))
        for bad in ([],[(11,0,0)],[(10,float('nan'),0)],[(10,0.2,0)],[(10,0,float('inf'))]):
            self.assertTrue(compare(bad,[(10,0,0)]))
        self.assertTrue(compare([(10,0,19),(11,5,21)],[(10,0,0),(11,5,0)]))

    def test_incomplete(self):
        output,expected = fixture()
        for bad in (output[:-1], output+output[:1], output[1:], output+['GL 1 1 1']):
            with self.assertRaises(ValueError):
                parse(bad,expected)

    def test_unranked(self):
        sample = parse(*fixture())
        passes = [{e:copy.deepcopy(sample) for e in ENGINES} for _ in range(2)]
        for trial in passes:
            trial['Vela']['gpu']['cpu'] = [10]*STEPS
        passes[0]['Rune']['gpu']['mismatches'] = 1
        passes[1]['Vela']['seats']['mismatches'] = 1
        rows = summarize(passes)
        self.assertEqual(rows[0]['verdict'],dict(BloodUI='win',GPUI='win',Rune='unranked'))
        self.assertEqual(set(rows[2]['verdict'].values()),{'unranked'})
        with self.assertRaises(ValueError):
            summarize(passes[:1])

    def test_pixel_oracle(self):
        samples = {k:dict(mismatches=0) for k in CASES}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'frames.bin'
            with path.open('wb') as f:
                for case,step,frame in expected_frames():
                    if case=='seats' and step==0:
                        self.assertEqual(frame[(7*640+16)*4:][:4],b'\0\xff\0\xff')
                        self.assertEqual(frame[-4:],b'\0\0\0\xff')
                    f.write(frame)
            pixels(path,samples)
            self.assertFalse(any(s['mismatches'] for s in samples.values()))
            with path.open('r+b') as f:
                f.seek(-1,2)
                f.write(b'\x00')
            pixels(path,samples)
            self.assertEqual(samples['editor']['mismatches'],1)
            with path.open('ab') as f:
                f.write(b'!')
            with self.assertRaises(ValueError):
                pixels(path,samples)


if __name__ == '__main__':
    unittest.main()
