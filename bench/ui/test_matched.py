import json
from pathlib import Path
import unittest
from audit_matched import audit
from matched import parse, verdict, check_run, ROWS, STEPS, KINDS


class Matched(unittest.TestCase):
    def test_audit(self):
        sample = Path(__file__).resolve().parents[1]/'results/ui-m4-pro-matched-shared/results.json'
        data = json.loads(sample.read_text())
        self.assertEqual(audit(data), {'win':15})
        data['trials'][0]['Vela']['resize_30'][0] = 0
        with self.assertRaises(ValueError):
            audit(data)
        data = json.loads(sample.read_text())
        data['trials'][0]['Rune']['order_text_cold'] = [1]*STEPS
        with self.assertRaises(ValueError):
            audit(data)

    def test_strict_verdict(self):
        for result, pair in [('win',[97,96]), ('mixed',[96,101]), ('mixed',[99,105]),
                             ('loss',[104,105]), ('tie',[98,102])]:
            self.assertEqual(verdict(pair, [100,100]),result)
        for bad in ([96], [90,0], [1,float('nan')]):
            with self.assertRaises(ValueError):
                verdict(bad, [100,100])

    def test_samples(self):
        lines = [f'SAMPLE {n} {i} {1100+i*75%400} 1' for n in ROWS for i in range(STEPS)]
        lines += [f'TEXT {mode} {i} 64 1' for mode in KINDS for i in range(STEPS)]
        self.assertEqual(len(parse('Rune', lines)),5)
        for bad in (lines[1:], lines[:-1], lines+lines[:1], ['SAMPLE 30 0 1111 1']+lines[1:],
                    lines[:-1]+['TEXT warm 23 63 1']):
            with self.assertRaises(ValueError):
                parse('Rune',bad)
        with self.assertRaises(ValueError):
            parse('Vela',lines)

    def test_glyphs(self):
        run = dict(family='IBM Plex Sans', glyphs=[62]+[59]*9, positions=[[i*9.6,0] for i in range(10)])
        check_run([run],'cold',0,0)
        for bad in (dict(run,family='fallback'), dict(run,positions=[[0,0]]*10),dict(run,glyphs=[1]*10)):
            with self.assertRaises(ValueError):
                check_run([bad],'cold',0,0)


if __name__ == '__main__':
    unittest.main()
