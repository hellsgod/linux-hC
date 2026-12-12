"""Offline regression tests. Use only disposable copies of the release recipes."""
import contextlib
import io
import itertools
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch, Mock

import configure as c

ENTER = 'enter'
BACK = 'back'


class Configurator(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folders = [self.root / n for n in ('linux-hC', 'linux-hC-rc')]
        for d in self.folders:
            d.mkdir()
            shutil.copy(c.ROOT/d.name/'PKGBUILD', d)
            for name in ('hC-development.afdo', 'hC-balanced.afdo'):
                (d/name).write_bytes(b'fixture')
        self.d = self.folders[0]
        self.v = c.portable(self.d)
        self.opts = c.BUILD_DEFAULTS.copy()

    def test_release_matrix(self):
        for d, nv, mode in itertools.product(self.folders, ('yes','no'), ('off','record','file')):
            with self.subTest(branch=d.name, nvidia=nv, mode=mode):
                original = (d/'PKGBUILD').read_bytes()
                v = c.portable(d)
                v.update(_build_nvidia_open=nv, _autofdo='no' if mode=='off' else 'yes',
                         _autofdo_profile_name='' if mode=='record' else 'hC-balanced.afdo')
                self.assertEqual(c.validate(d,v), [])
                (d/'config.conf').write_text('exit 42\n')
                recipe = c.snapshot(d,v,self.opts)
                with c.temporary_recipe(d,recipe) as name:
                    result = subprocess.check_output(['bash','-c',
                        'source "$1" || exit 1; echo "$pkgbase ${#source[@]} ${#b2sums[@]} $_autofdo $_autofdo_profile_name"; echo "${pkgname[@]}"',
                        'test',name], cwd=d, text=True).splitlines()
                base = d.name+('-profile' if mode=='record' else '')
                count = 13 if nv=='yes' else 12
                self.assertEqual(result[0].split(), [base,str(count),str(count),v['_autofdo']]+
                                 ([v['_autofdo_profile_name']] if mode!='record' else []))
                self.assertEqual(result[1].split(), [base,base+'-headers']+
                                 ([base+'-nvidia-open'] if nv=='yes' else []))
                self.assertEqual(original, (d/'PKGBUILD').read_bytes())
                self.assertFalse(list(d.glob('.PKGBUILD.tui.*')))

    def test_defaults(self):
        for d in self.folders:
            self.assertEqual(c.defaults(d)['_custom_llvm'], 'yes')
            self.assertEqual(c.portable(d)['_processor_opt'], 'generic')
            rows = c.summary(d,c.portable(d),self.opts,[],[])
            self.assertIn('AutoFDO profile: Disabled',rows)
            self.assertNotIn('hC-development.afdo',' '.join(rows))
            self.assertIn('Scheduler: BORE',rows)
            self.assertNotIn('/home/hellsgod',' '.join(rows))

    def test_profiles(self):
        profile = self.d/'local-test.afdo'
        profile.touch()
        self.v.update(_autofdo='yes', _autofdo_profile_name=profile.name)
        self.assertIn(('file',profile.name),c.profile_choices(self.d))
        self.assertTrue(c.validate(self.d,self.v))
        profile.write_bytes(b'x')
        self.assertFalse(c.validate(self.d,self.v))
        profile.unlink()
        self.assertTrue(c.validate(self.d,self.v))
        self.assertNotIn(('file',profile.name),c.profile_choices(self.d))

    def test_checksum_formats(self):
        p = self.d/'PKGBUILD'
        s = p.read_text().replace('source=(\n','source=(\n  # comment (test)\n\n')
        s = s.replace('    source+=(', '  source+=(\n    ').replace('b2sums=(', 'b2sums=(\n # comment\n')
        p.write_text(s)
        short = c.build_recipe(self.d, False)
        p.write_text(short)
        with self.assertRaises(ValueError):
            c.build_recipe(self.d,True)
        self.assertEqual(c.build_recipe(self.d,True,True),short)
        p.write_text(s.replace('b2sums=(', 'b2sums=(SKIP '))
        with self.assertRaises(ValueError):
            c.build_recipe(self.d,False)
        p.write_text(s+'\nsource+=("extra")\n')
        with self.assertRaises(ValueError):
            c.build_recipe(self.d,False)

    def test_command_combinations(self):
        for deps, after, before, sums in itertools.product((False,True), repeat=4):
            opts = dict(deps=deps,clean_after=after,clean_before=before,checksums=sums)
            flags = 's'*deps+'c'*after+'C'*before
            self.assertEqual(c.build_command(opts),['makepkg']+(['-'+flags] if flags else []))

    def test_discard_escape(self):
        events = [(0,ENTER),(5,ENTER),(0,ENTER),(0,BACK),(0,BACK),(1,BACK),
                  (0,BACK),(1,ENTER)]
        with patch.object(c,'menu',side_effect=events) as menu:
            c.branch_menu(None,self.d)
            self.assertEqual(menu.call_count,len(events))
        self.assertFalse((self.d/'config.conf').exists())
        self.assertFalse((self.d/'build-options.json').exists())

    def test_save_and_reload(self):
        events = [(0,ENTER),(5,ENTER),(0,ENTER),(0,BACK),(7,ENTER),(0,BACK)]
        with patch.object(c,'menu',side_effect=events), patch.object(c,'notice'):
            c.branch_menu(None,self.d)
        self.assertEqual(c.load(self.d),self.v)
        self.assertFalse(c.build_options(self.d)['deps'])
        self.assertTrue(c.build_options(self.folders[1])['deps'])
        with patch.object(c,'menu',return_value=(0,BACK)) as m:
            c.branch_menu(None,self.d)
            self.assertEqual(m.call_count,1)
            self.assertEqual(m.call_args.args[1],self.d.name)

    def test_build_confirmation(self):
        for errors, events, accepted in [
            (['missing'],[(0,ENTER)],False), ([],[(0,BACK)],False),
            ([],[(0,ENTER),(1,BACK)],False), ([],[(0,ENTER),(1,ENTER)],True)]:
            with patch.object(c,'build_preflight',return_value=errors), patch.object(
                    c,'packages',return_value=['linux-hC.pkg.tar.zst']), patch.object(c,'menu',side_effect=events):
                job = c.review(None,self.d,self.v,self.opts,True)
                self.assertEqual(bool(job),accepted)
                for path in ('config.conf','build-options.json'):
                    self.assertEqual((self.d/path).exists(),accepted)

    def test_preview_and_cleanup(self):
        recipe = c.snapshot(self.d,self.v,self.opts)
        for result in [subprocess.CompletedProcess([],1,'','failure'),OSError('no command')]:
            with patch.object(c.subprocess,'run',side_effect=[result]), self.assertRaises((ValueError,OSError)):
                c.packages(self.d,recipe)
            self.assertFalse(list(self.d.glob('.PKGBUILD.tui.*')))

    def test_build_cleanup(self):
        recipe = c.snapshot(self.d,self.v,self.opts)
        for calls,code in [([0,0,0],0),([1],1),([0,2],2),([0,0,KeyboardInterrupt()],130)]:
            with patch.object(c.subprocess,'call',side_effect=calls) as run, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(c.run_build(self.d,self.v,dict(self.opts,checksums=True),recipe,[]),code)
                self.assertEqual(run.call_count,len(calls))
                self.assertEqual(run.call_args_list[0].args[0][0],'updpkgsums')
            self.assertFalse(list(self.d.glob('.PKGBUILD.tui.*')))

    def test_path_editor(self):
        screen = Mock()
        screen.getmaxyx.return_value = (10,32)
        screen.get_wch.side_effect = [c.curses.KEY_HOME,'/',c.curses.KEY_END,'x','\n']
        self.assertEqual(c.edit(screen,'Path','a'*50),'/'+'a'*50+'x')
        screen.get_wch.side_effect = ['\x1b']
        self.assertIsNone(c.edit(screen,'Path','original'))

    def test_running_base_first(self):
        for d in self.folders:
            src = (d/'PKGBUILD').read_text()
            self.assertEqual(src.count('zcat /proc/config.gz'),1)
            self.assertLess(src.index('zcat /proc/config.gz'), src.index('### Select CPU optimization'))
            self.assertLess(src.index('zcat /proc/config.gz'), src.index('scripts/config -e AUTOFDO_CLANG'))

    def test_preparation_order(self):
        import gzip
        for d in self.folders:
            v = c.portable(d)
            v.update(_use_current='yes', _processor_opt='generic_v3', _cpuidle_governor='teo')
            recipe = c.snapshot(d,v,self.opts)
            # Substitute a local gzipped config. Record calls to scripts/config
            # without requiring kernel sources or emulating Kconfig resolution.
            body = recipe.split('    # Select the base before',1)[1].split('\n',1)[1]
            body = body.split('    ### Rewrite configuration',1)[0]
            body = body.replace('/proc/config.gz','base.gz')
            (d/'base.gz').write_bytes(gzip.compress(b'CONFIG_TEST=y\n'))
            (d/'scripts').mkdir()
            tool = d/'scripts/config'
            tool.write_text('#!/bin/bash\ngrep -qx CONFIG_TEST=y .config || exit 5\necho ARGS "$@" >> calls\n')
            tool.chmod(0o755)
            script = ('set -e\n'+c.assignments(v)+'\nrun_test() {\n'+body+'\n}\nrun_test\n')
            subprocess.run(['bash','-c',script],cwd=d,check=True,capture_output=True)
            calls = (d/'calls').read_text()
            for arg in ('--set-val X86_64_VERSION 3','-e LTO_CLANG_THIN',
                        '-d AUTOFDO_CLANG','--set-str CMDLINE cpuidle.governor=teo'):
                self.assertIn(arg,calls)

    def test_refresh_and_elf_confirmation(self):
        self.v.update(_autofdo='yes',_autofdo_profile_name='')
        self.opts['checksums'] = True
        elf = self.d/'vmlinux.unstripped'
        elf.write_bytes(b'old')
        for decisions in ([False],[True,False],[True,True,False]):
            with patch.object(c,'build_preflight',return_value=[]), patch.object(
                    c,'packages',return_value=['linux-hC-profile.pkg.tar.zst']), patch.object(
                    c,'notice',return_value=ENTER), patch.object(c,'confirm',side_effect=decisions):
                self.assertIsNone(c.review(None,self.d,self.v,self.opts,True))
                self.assertEqual(elf.read_bytes(),b'old')
                self.assertFalse((self.d/'config.conf').exists())

    def test_propeller(self):
        self.v.update(_propeller='yes',_propeller_profiles='yes')
        files = [self.d/name for name in ('propeller_cc_profile.txt','propeller_ld_profile.txt')]
        for f in files:
            f.touch()
        self.assertTrue(c.validate(self.d,self.v))
        for f in files:
            f.write_text('profile')
        self.assertFalse(c.validate(self.d,self.v))

if __name__ == '__main__':
    unittest.main()
