"""脚本回归测试（只用标准库 unittest + scripts/requirements.txt 里的依赖，不开浏览器）。
在仓库根目录跑：python -m unittest discover -s tests -v
"""
import json, os, shutil, subprocess, sys, tempfile, unittest, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')
REF = os.path.join(ROOT, 'reference')


def run(script, *args, ok=True):
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *map(str, args)], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if ok and r.returncode: raise AssertionError(f'{script} 退出码 {r.returncode}\n{r.stdout}\n{r.stderr}')
    return r


class Tmp(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.dir = self._td.name

    def path(self, *p): return os.path.join(self.dir, *p)

    def write(self, name, text=''):
        os.makedirs(os.path.dirname(self.path(name)), exist_ok=True)
        with open(self.path(name), 'w', encoding='utf-8') as f: f.write(text)

    def example(self, underlay=False, **over):
        """示例户型写成临时目录里的 spec.json（build.py 会在 spec 旁边写 .build_walls.json，不能直接用 reference/ 里的）"""
        with open(os.path.join(REF, 'example-spec.json'), encoding='utf-8') as f: spec = json.load(f)
        if underlay: shutil.copy(os.path.join(REF, spec['underlay']['image']), self.dir)
        else: spec.pop('underlay', None)
        spec.update(over)
        self.write('spec.json', json.dumps(spec, ensure_ascii=False))
        return self.path('spec.json')


class BuildTitle(Tmp):
    def title(self, name):
        run('build.py', self.example(name=name), '-o', self.path('o.html'))
        with open(self.path('o.html'), encoding='utf-8') as f: html = f.read()
        return html[html.index('<title>'):html.index('</title>') + 8]

    def test_backslash(self):
        self.assertEqual(self.title('D:\\user\\1'), '<title>D:\\user\\1 · 装修设计器</title>')

    def test_html_is_escaped(self):
        self.assertEqual(self.title('</title><script>x</script>'), '<title>&lt;/title&gt;&lt;script&gt;x&lt;/script&gt; · 装修设计器</title>')


class BuildZip(Tmp):
    def zip(self, *args):
        r = run('build.py', self.path('spec.json'), '-o', self.path('o.html'), '--zip', *args)
        with zipfile.ZipFile(self.path('o.zip')) as z: return sorted(z.namelist()), json.loads(r.stdout.strip().splitlines()[-1])

    def test_only_generator_scripts(self):
        self.example()
        self.write('gen.py', "import json, helper\njson.dump({}, open('spec.json', 'w'))\n")
        self.write('gen_argv.py', "import json, sys\nspec = {'walls': []}\njson.dump(spec, open(sys.argv[1], 'w'))\n")
        self.write('helper.py', 'from deep import x\n'); self.write('deep.py', 'x = 1\n')
        self.write('unrelated.py', "TOKEN = 'secret'\n")
        names, out = self.zip()
        self.assertEqual([n for n in names if n.startswith('scripts/')], ['scripts/deep.py', 'scripts/gen.py', 'scripts/gen_argv.py', 'scripts/helper.py'])
        self.assertEqual(out['zip_skipped'], ['unrelated.py'])
        names, out = self.zip('--zip-with', 'unrelated.py')
        self.assertIn('scripts/unrelated.py', names); self.assertNotIn('zip_skipped', out)

    def test_zip_with_missing_file(self):
        self.example()
        r = run('build.py', self.path('spec.json'), '-o', self.path('o.html'), '--zip', '--zip-with', 'nope.py', ok=False)
        self.assertNotEqual(r.returncode, 0); self.assertIn('nope.py', r.stderr)

    def test_shipped_generators_are_recognised(self):
        self.example()
        gens = sorted(f for f in os.listdir(REF) if f.startswith('example-gen') and f.endswith('.py'))
        for f in gens: shutil.copy(os.path.join(REF, f), self.dir)
        names, out = self.zip()
        self.assertEqual([n for n in names if n.startswith('scripts/')], ['scripts/' + f for f in gens])

    def test_same_named_screenshots_kept(self):
        self.example(); self.write('check/plan2d.png', 'a'); self.write('check2/plan2d.png', 'b')
        names, _ = self.zip()
        self.assertEqual([n for n in names if n.startswith('screenshots/')], ['screenshots/check/plan2d.png', 'screenshots/check2/plan2d.png'])


class DxfInventory(Tmp):
    def test_car_blocks(self):
        import ezdxf
        d = ezdxf.new()
        for i, n in enumerate(['CAR', 'CAR_01', 'CAR1', 'CARPET', 'SCARF', 'CARD']):
            d.blocks.new(n).add_lwpolyline([(0, 0), (2000, 0), (2000, 1800), (0, 1800)], close=True)
            d.modelspace().add_blockref(n, (i * 3000, 0))
        d.saveas(self.path('t.dxf'))
        r = run('dxfinventory.py', self.path('t.dxf'), '--box', -500, -500, 19000, 3000, '--out', self.path('inv'))
        self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1])['guessed'], {'car': 3, 'rug': 1, '?': 2})


class QaFiles(Tmp):
    def test_pdf_and_dxf(self):
        import ezdxf, fitz
        doc = fitz.open()
        page = doc.new_page()
        for i in range(30): page.insert_text((50, 50 + i * 20), f'line {i}')
        doc.save(self.path('ok.pdf')); doc.close()
        d = ezdxf.new()
        for i in range(25): d.modelspace().add_line((0, i), (10, i))
        d.saveas(self.path('ok.dxf'))
        run('qa_files.py', self.dir)
        blank = fitz.open(); blank.new_page(); blank.save(self.path('blank.pdf')); blank.close()
        self.write('bad.pdf', 'not a pdf')
        r = run('qa_files.py', self.dir, ok=False)
        self.assertEqual(r.returncode, 1); self.assertIn('BAD blank.pdf', r.stdout); self.assertIn('BAD bad.pdf', r.stdout); self.assertIn('OK  ok.pdf', r.stdout)


class Recognition(Tmp):
    def test_example_does_not_regress(self):
        """示例户型的识别下限（写这条时：墙召回 70.3%、墙准确 92.3%、一致度 99.4%）。只有一个案例，只防明显变差，不代表整体精度"""
        run('bench.py', '--cases', self.example(underlay=True), '--out', self.path('bench'))
        with open(self.path('bench', 'bench.json'), encoding='utf-8') as f: row = json.load(f)['rows'][0]
        self.assertGreaterEqual(row['wall_recall'], .68, row); self.assertGreaterEqual(row['wall_precision'], .9, row)
        self.assertGreaterEqual(row['consistency'], .98, row); self.assertEqual(row['doors_flag'], 0, row)


if __name__ == '__main__': unittest.main()
