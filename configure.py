#!/usr/bin/env python3
"""Optional linux-hC configuration frontend; no root privileges required."""
import curses
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import shutil
import time
import json
import textwrap
from contextlib import contextmanager

VERSION = '1.2.0'
RUNNING = Path('/proc/config.gz')


ROOT = Path(__file__).resolve().parent
# key, label, choices (None = text), help
Y = ('no', 'yes')
GROUPS = {
    'CPU & architecture': [
        ('_processor_opt','Architecture',('generic','generic_v2','generic_v3','generic_v4','zen4','native'),'Native targets the build CPU; generic v1 is portable x86-64.'),
        ('_cpusched','Scheduler',('cachyos','bore','eevdf'),'BORE or upstream EEVDF. Other schedulers need additional pinned patches.'),
        ('_cpuidle_governor','Idle governor',('auto','menu','teo','nap','ladder','haltpoll'),'Built-in boot parameter; auto leaves selection to the kernel.'),
        ('_per_gov','Performance frequency governor',Y,'No keeps the frequency governor from the base config.')],
    'Kernel & memory': [
        ('_hells_config','hC tuning',Y,'Enable HELLS configuration.'),
        ('_HZ_ticks','Timer frequency',('100','250','300','1000'),'Kernel timer frequency in Hz.'),
        ('_tickrate','Tick mode',('periodic','idle','full'),'Periodic or tickless operation.'),
        ('_preempt','Preemption',('full','lazy'),'Full or lazy preemption.'),
        ('_hugepage','Transparent hugepages',('always','madvise'),'THP allocation policy.')],
    'Compiler & LTO': [
        ('_custom_llvm','Custom LLVM',Y,'Use a separately installed LLVM toolchain.'),
        ('_custom_llvm_path','LLVM bin directory',None,'Absolute path or ~/path.'),
        ('_custom_libclang_path','Libclang directory',None,'Directory containing libclang.so.'),
        ('_use_llvm_lto','LTO',('thin','full','none'),'None uses the existing non-LTO build path; AutoFDO requires LTO here.'),
        ('_use_lto_suffix','LTO package suffix',Y,'Append -lto to package name.'),
        ('_use_gcc_suffix','Non-LTO package suffix',Y,'Append -gcc to non-LTO package name.'),
        ('_use_kcfi','KCFI',Y,'Control-flow integrity; NVIDIA combination is not supported by this frontend.')],
    'AutoFDO & Propeller': [
        ('_autofdo_profile_name','AutoFDO profile',None,'Select a local profile, disable AutoFDO or create a profiling build.'),
        ('_build_debug','Debug package',Y,'Optional -dbg package; independent of profiling ELF export.'),
        ('_propeller','Propeller',Y,'Enable Propeller support.'),
        ('_propeller_profiles','Apply Propeller profiles',Y,'Requires both local propeller profile files.')],
    'Modules & advanced': [
        ('_build_nvidia_open','NVIDIA open modules',Y,'For supported NVIDIA GPUs.'),
        ('_localmodcfg','Local module configuration',Y,'Reduce modules using modprobed-db; may omit hardware drivers.'),
        ('_localmodcfg_path','Module database path',None,'Path to modprobed.db.'),
        ('_use_current','Use running kernel config',Y,'Advanced: apply your choices on top of /proc/config.gz.'),
        ('_makenconfig','Open nconfig',Y,'Interactive Kconfig editor before compilation.'),
        ('_makexconfig','Open xconfig',Y,'Graphical Kconfig editor before compilation.')]
}
FIELDS = {f[0]: f for group in GROUPS.values() for f in group}
FIELDS['_autofdo'] = ('_autofdo', 'AutoFDO', Y, 'Enable sample-based optimization.')

def defaults(folder):
    values = {}
    for line in (folder/'PKGBUILD').read_text().splitlines():
        m = re.fullmatch(r': "\$\{(_\w+):?=(.*)\}"', line)
        if m and m[1] in FIELDS:
            values[m[1]] = os.path.expandvars(m[2].strip('"'))
    missing = FIELDS.keys() - values.keys()
    if missing:
        raise ValueError('Missing PKGBUILD defaults for ' + ', '.join(sorted(missing)))
    return values

def load(folder):
    values = defaults(folder)
    path = folder/'config.conf'
    if path.exists():
        for line in path.read_text().splitlines():
            if not line.strip() or line.lstrip().startswith('#'): continue
            parts = shlex.split(line)
            if len(parts) != 1 or '=' not in parts[0]: raise ValueError('Unsupported config line: '+line)
            k,v = parts[0].split('=',1)
            if k not in FIELDS: raise ValueError('Unknown option: '+k)
            values[k] = v
    if values['_propeller'] == 'no':
        values['_propeller_profiles'] = 'no'
    return values

def nonempty(path):
    try:
        return path.is_file() and path.stat().st_size > 0 and os.access(path, os.R_OK)
    except OSError:
        return False

def validate(folder, v):
    errors = []
    for k, (_, label, choices, _) in FIELDS.items():
        if k not in v or (choices and v[k] not in choices): errors.append('Invalid '+label)
    if errors:
        return errors
    if v['_use_llvm_lto']=='none' and any(v[k]=='yes' for k in ('_autofdo','_propeller','_use_kcfi','_custom_llvm')): errors.append('Non-LTO path requires AutoFDO, Propeller, KCFI and custom LLVM off.')
    if v['_build_nvidia_open'] == v['_use_kcfi'] == 'yes':
        errors.append('Disable KCFI or NVIDIA open modules.')
    if v['_custom_llvm']=='yes':
        for key in ('_custom_llvm_path','_custom_libclang_path'):
            if not Path(v[key]).is_absolute():
                errors.append('Choose an absolute path for ' + FIELDS[key][1])
        for tool in ('clang','ld.lld','llvm-ar','llvm-nm','llvm-objcopy','llvm-objdump','llvm-readelf','llvm-strip'):
            path = Path(v['_custom_llvm_path']) / tool
            if not path.is_file() or not os.access(path, os.X_OK):
                errors.append('Missing or non-executable LLVM tool ' + str(path))
        if not (Path(v['_custom_libclang_path'])/'libclang.so').is_file():
            errors.append('Missing libclang.so')
        if errors:
            errors.insert(0, 'Check Compiler & LTO paths or switch Custom LLVM off to use system LLVM.')
    name=v['_autofdo_profile_name']
    if v['_autofdo'] == 'yes' and name:
        if (not name.isprintable() or Path(name).name != name
                or not name.endswith('.afdo') or not nonempty(folder/name)):
            errors.append('Choose a readable, non-empty local .afdo file.')
    if v['_propeller_profiles']=='yes' and (v['_propeller']!='yes' or not all(nonempty(folder/f) for f in ('propeller_cc_profile.txt','propeller_ld_profile.txt'))): errors.append('Propeller profiles require enabled Propeller and two non-empty profile files.')
    if v['_localmodcfg']=='yes' and not nonempty(Path(v['_localmodcfg_path'])): errors.append('Module database missing.')
    if v['_use_current']=='yes' and not (RUNNING.is_file() and os.access(RUNNING, os.R_OK)): errors.append('Running kernel config unavailable.')
    if v['_makenconfig']==v['_makexconfig']=='yes': errors.append('Choose only one Kconfig editor.')
    return errors

def assignments(v):
    return ''.join(k+'='+shlex.quote(v[k])+'\n' for k in FIELDS)

def persist(folder, v, options):
    files = {
        'build-options.json': json.dumps(options, indent=2)+'\n',
        'config.conf': '# Generated by linux-hC Configurator. Trusted shell assignments.\n'+assignments(v),
    }
    staged = {}
    try:
        for name, data in files.items():
            with tempfile.NamedTemporaryFile(mode='w', dir=folder, delete=False) as f:
                staged[name] = Path(f.name)
                f.write(data)
        for name, path in staged.items():
            os.replace(path, folder/name)
    finally:
        for path in staged.values():
            path.unlink(missing_ok=True)

PROFILE_HELP = {
    'hC-balanced.afdo': 'General desktop and everyday workloads; no compilation recordings.',
    'hC-development.afdo': 'Development and compilation-heavy workloads.',
    'hC-interactive.afdo': 'Interactive workload profile generated by hC-autofdo.',
}

def profile_display(folder, v):
    if v['_autofdo'] != 'yes': return 'Disabled'
    name = v['_autofdo_profile_name']
    if not name: return 'Profiling build (without profile)'
    return name + ('' if nonempty(folder/name) else ' [missing or empty]')

def profile_choices(folder):
    return [('off',''), ('record','')] + [('file',p.name) for p in sorted(folder.glob('*.afdo')) if p.is_file()]

def select_profile(s, folder, v):
    pos = 0
    while True:
        opts = profile_choices(folder)
        current = ('off','') if v['_autofdo'] != 'yes' else (('file',v['_autofdo_profile_name']) if v['_autofdo_profile_name'] else ('record',''))
        rows = []
        for mode,name in opts:
            label = {'off':'Disabled','record':'Profiling build (without profile)'}.get(mode,name)
            rows.append(('[*] ' if (mode,name)==current else '[ ] ')+label + (' - '+PROFILE_HELP[name] if name in PROFILE_HELP else ''))
        rows += ['Refresh profile list','Back']
        pos = opts.index(current) if current in opts else min(pos,len(rows)-1)
        i,a = menu(s,'AutoFDO profile | '+folder.name,rows,'Current: '+profile_display(folder,v)+' | Copy custom .afdo files here.',pos)
        if a=='back' or i==len(opts)+1: return
        if i==len(opts): continue
        mode,name=opts[i]
        if mode=='file' and not (folder/name).is_file(): continue
        v['_autofdo']='no' if mode=='off' else 'yes'
        if mode!='off': v['_autofdo_profile_name']=name
        return

BUILD_DEFAULTS = {'deps': True, 'clean_after': True, 'clean_before': True, 'checksums': False}
BUILD_LABELS = {'deps': 'Install missing dependencies (-s)', 'clean_after': 'Clean after successful build (-c)', 'clean_before': 'Clean before build (-C)', 'checksums': 'Update checksums (updpkgsums)'}

def build_options(folder):
    path = folder / 'build-options.json'
    result = BUILD_DEFAULTS.copy()
    if path.exists():
        data = json.loads(path.read_text())
        if not isinstance(data, dict) or any(k not in result or type(v) is not bool for k,v in data.items()):
            raise ValueError('Invalid build-options.json')
        result.update(data)
    return result

def build_command(options):
    flags = ''.join(flag for key,flag in [('deps','s'),('clean_after','c'),('clean_before','C')] if options[key])
    return ['makepkg'] + (['-'+flags] if flags else [])

def build_preflight(options):
    required = ['makepkg', 'pacman'] + (['updpkgsums'] if options['checksums'] else [])
    missing = [tool for tool in required if not shutil.which(tool)]
    if missing:
        return ['Missing commands: '+', '.join(missing), 'Install base-devel and, for updpkgsums, pacman-contrib.']
    if subprocess.run(['pacman','-Q','base-devel'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        return ['Install base-devel first: sudo pacman -S --needed base-devel']
    return []

def build_recipe(folder, nvidia, refresh=False):
    """Use release checksums, never regenerate implicitly."""
    recipe = (folder / 'PKGBUILD').read_text()
    # updpkgsums places the first hash on the opening line and the
    # closing parenthesis after the last hash. Accept either layout.
    matches = list(re.finditer(r'^b2sums[ \t]*=\(([^()]*)\)', recipe, re.M))
    if len(matches) != 1:
        raise ValueError('Unsupported b2sums layout in PKGBUILD')
    m = matches[0]
    body = re.sub(r'(?m)(?<!\S)#.*$', '', m[1])
    token = r"(?:'[0-9a-fA-F]{128}'|\"[0-9a-fA-F]{128}\"|[0-9a-fA-F]{128})"
    if not re.fullmatch(r'\s*' + token + r'(?:\s+' + token + r')*\s*', body):
        raise ValueError('Expected literal BLAKE2 checksums (no SKIP).')
    sums = shlex.split(body)
    # Only accept literal, quoted source entries and a single trailing NVIDIA source.
    clean = re.sub(r'(?m)(?<!\S)#.*$', '', recipe)
    arrays = list(re.finditer(r'^[ \t]*source=\(([^()]*)\)', clean, re.M))
    nv = re.search(r'^\s*if\s+\[\[\s+"?\$_build_nvidia_open"?\s+==\s+"?yes"?\s+\]\]\s*(?:;|\n)\s*then\s+source\+=\(\s*"nvidia-open-[^"\n]+"\s*\)\s*(?:;|\n)\s*fi\b', clean, re.M)
    entry = r"""(?:"[^"\n]+"|'[^'\n]+')"""
    if (len(arrays) != 1 or not nv or nv.start() < arrays[0].end()
            or len(re.findall(r'\bsource\+=', clean)) != 1
            or not re.fullmatch(r'\s*'+entry+r'(?:\s+'+entry+r')*\s*',arrays[0][1])):
        raise ValueError('Unsupported source layout. Expected quoted sources followed by optional NVIDIA.')
    count = len(shlex.split(arrays[0][1]))
    if len(sums) not in (count, count + 1):
        raise ValueError('Unexpected checksum count; refresh the original PKGBUILD manually.')
    if nvidia and len(sums) == count and not refresh:
        raise ValueError('NVIDIA checksum missing. Enable NVIDIA and run updpkgsums manually, or explicitly enable checksum refresh for this build.')
    if not nvidia and len(sums) == count + 1:
        recipe = recipe[:m.start(1)] + "\n" + "".join("    '" + checksum + "'\n" for checksum in sums[:-1]) + recipe[m.end(1):]
    return recipe


def profiling(v):
    return v['_autofdo'] == 'yes' and not v['_autofdo_profile_name']


def snapshot(folder, v, options):
    recipe = build_recipe(folder, v['_build_nvidia_open'] == 'yes', options['checksums'])
    # Freeze the draft for every makepkg invocation, including --packagelist.
    hook = 'if [[ -f ./config.conf ]]; then\n    source ./config.conf\nfi\n'
    if recipe.count(hook) != 1:
        raise ValueError('Cannot locate the config.conf loader in PKGBUILD.')
    return recipe.replace(hook, assignments(v), 1)


@contextmanager
def temporary_recipe(folder, recipe):
    path = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', dir=folder, prefix='.PKGBUILD.tui.', delete=False) as f:
            path = Path(f.name)
            f.write(recipe)
        yield path.name
    finally:
        if path:
            path.unlink(missing_ok=True)


def packages(folder, recipe):
    with temporary_recipe(folder, recipe) as name:
        result = subprocess.run(['makepkg', '-p', name, '--packagelist'], cwd=folder,
                                text=True, capture_output=True)
    paths = result.stdout.splitlines()
    if result.returncode or not paths:
        raise ValueError(result.stderr.strip() or 'Could not determine package names.')
    return paths


def run_build(folder, v, options, recipe, paths):
    start = time.monotonic()
    status = 1
    try:
        with temporary_recipe(folder, recipe) as name:
            commands = []
            if options['checksums']:
                commands.append(['updpkgsums', name])
            commands.extend([['makepkg', '-p', name, '--verifysource'],
                             build_command(options) + ['-p', name]])
            for command in commands:
                print('\n> '+shlex.join(command), flush=True)
                status = subprocess.call(command, cwd=folder)
                if status:
                    break
            if status == 0:
                print('Expected package paths:', *paths, sep='\n')
                if profiling(v):
                    elf = folder / 'vmlinux.unstripped'
                    if nonempty(elf):
                        print('Copy', elf, 'into the hC-autofdo root before recording.')
                    else:
                        print('ERROR: Missing or empty profiling ELF', elf)
                        status = 1
                print('Packages were not installed.')
    except KeyboardInterrupt:
        status = 130
    except OSError as exc:
        print(exc)
        status = 1
    print(f'Build {"successful" if status == 0 else "failed or interrupted"} (exit {status}), elapsed {time.monotonic()-start:.1f} s')
    return status


def portable(folder):
    v = defaults(folder)
    v.update(_processor_opt='generic', _custom_llvm='no', _build_nvidia_open='no',
             _autofdo='no', _cpuidle_governor='auto',
             _custom_llvm_path=str(Path.home()/'clang24/bin'),
             _custom_libclang_path=str(Path.home()/'clang24/lib'))
    return v


def available(key, v):
    lto = v['_use_llvm_lto'] != 'none'
    return {
        '_custom_llvm_path': v['_custom_llvm'] == 'yes',
        '_custom_libclang_path': v['_custom_llvm'] == 'yes',
        '_use_lto_suffix': lto,
        '_use_gcc_suffix': not lto,
        '_localmodcfg_path': v['_localmodcfg'] == 'yes',
        '_propeller_profiles': v['_propeller'] == 'yes',
    }.get(key, True)


def display(folder, key, v):
    if key == '_autofdo_profile_name':
        return profile_display(folder, v)
    if key == '_cpusched':
        return 'BORE' if v[key] in ('cachyos', 'bore') else v[key].upper()
    return v[key] or '(empty)'


def resources(folder, v):
    rows = []
    free = shutil.disk_usage(folder).free / 2**30
    rows.append(f'Free space in {folder.name} filesystem  {free:.1f} GiB')
    if free < 30:
        rows.append('Warning: Under 30 GiB free here. Check the actual BUILDDIR before compiling.')
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemAvailable:'):
                rows.append(f'Available RAM  {int(line.split()[1])/2**20:.1f} GiB')
    except OSError:
        pass
    if v['_processor_opt'] == 'native':
        rows.append('Note: Native targets this CPU. Other machines may fail to boot.')
    if v['_localmodcfg'] == 'yes':
        rows.append('Warning: Local module selection may omit drivers needed later.')
    if profiling(v) and (folder/'vmlinux.unstripped').exists():
        rows.append('Warning: This build will replace vmlinux.unstripped. Save any recording copy first.')
    return rows


def summary(folder, v, options, paths, errors):
    rows = ['-- '+folder.name+' / Package preview']
    rows.extend([Path(p).name for p in paths] or ['Package names unavailable'])
    rows += ['Export vmlinux.unstripped: '+('yes' if profiling(v) else 'no'),
             'Base config: '+('/proc/config.gz' if v['_use_current']=='yes' else 'Bundled config')]
    for title, fields in GROUPS.items():
        rows.append('-- '+title)
        for key, label, _, _ in fields:
            if not available(key, v):
                continue
            if key == '_custom_llvm':
                label = 'Compiler'
                value = ('GCC' if v['_use_llvm_lto']=='none' else
                         'Custom LLVM' if v[key]=='yes' else 'System LLVM')
            else:
                value = display(folder, key, v)
            rows.append(label+': '+value)
    rows += ['-- Build', 'Command: '+shlex.join(build_command(options)),
             'Refresh checksums: '+('yes' if options['checksums'] else 'no')]
    rows += resources(folder, v)
    return ['Error: '+e for e in errors]+rows


COLORS = {}
IDLE = {
    'auto': 'Leave governor selection to the kernel.',
    'menu': 'Predict idle duration using timers and recent activity.',
    'teo': 'Timer Events Oriented governor. Uses timer deadlines and idle history.',
    'nap': 'Alternative CPU idle governor included in linux-hC.',
    'ladder': 'Step between idle states based on recent idle durations.',
    'haltpoll': 'Polling before halt, primarily for virtual machines.',
}


def init_ui():
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    if hasattr(curses, 'set_escdelay') and 'ESCDELAY' not in os.environ:
        curses.set_escdelay(100)
    if curses.has_colors() and 'NO_COLOR' not in os.environ:
        try:
            curses.use_default_colors()
            for i, color in enumerate((curses.COLOR_CYAN, curses.COLOR_GREEN,
                                       curses.COLOR_YELLOW, curses.COLOR_RED), 1):
                curses.init_pair(i, color, -1)
                COLORS[i] = curses.color_pair(i)
        except curses.error:
            COLORS.clear()


def style(row):
    if row.startswith('-- '):
        return COLORS.get(1, 0) | curses.A_BOLD
    if row.startswith('Error:') or '[missing or empty]' in row:
        return COLORS.get(4, curses.A_BOLD)
    if row.startswith(('Warning:', 'Note:')):
        return COLORS.get(3, curses.A_BOLD)
    if row.endswith(': yes') or row.startswith('[*]'):
        return COLORS.get(2, curses.A_BOLD)
    if row.endswith((': no', ': Disabled')):
        return curses.A_DIM
    return 0


def put(s, y, text, attr=0):
    h, w = s.getmaxyx()
    if 0 <= y < h and w > 1:
        try:
            s.addnstr(y, 0, text, w-1, attr)
        except curses.error:
            pass


def menu(s, title, rows, helptext='', pos=0, disabled=(), document=False):
    pos = min(pos, len(rows)-1)
    while True:
        s.erase()
        h, w = s.getmaxyx()
        width = max(1, w-1)
        hint = helptext(pos) if callable(helptext) else helptext
        hints = textwrap.wrap(hint, width)[:max(0, min(4, h-6))]
        size = max(1, h-4-len(hints))
        lines = rows
        if document:
            lines = [part for row in rows for part in (textwrap.wrap(row, width) or [''])]
        end = max(0, len(lines)-(size if document else 1))
        pos = min(pos, end)
        start = pos if document else max(0, min(pos-size//2, len(lines)-size))
        counter = f' [{start+1}-{min(start+size,len(lines))}/{len(lines)}]' if len(lines)>size else ''
        put(s, 0, 'linux-hC v'+VERSION+counter, COLORS.get(1, 0)|curses.A_BOLD)
        put(s, 1, title, curses.A_BOLD)
        for i in range(start, min(len(lines), start+size)):
            attr = curses.A_DIM if i in disabled else style(lines[i])
            if i == pos and not document:
                attr |= curses.A_REVERSE
            put(s, 2+i-start, lines[i], attr)
        for i, hint in enumerate(hints):
            put(s, h-2-len(hints)+i, hint, COLORS.get(1,0))
        put(s, h-1, 'Up/Down  PgUp/PgDn  Home/End  Enter '+('continue' if document else 'select')+'  Esc back')
        s.refresh()
        k = s.getch()
        if k in (curses.KEY_UP, curses.KEY_DOWN):
            new = pos + (1 if k == curses.KEY_DOWN else -1)
            pos = max(0,min(end,new)) if document else new % len(lines)
        elif k == curses.KEY_HOME:
            pos = 0
        elif k == curses.KEY_END:
            pos = end
        elif k == curses.KEY_PPAGE:
            pos = max(0, pos-size)
        elif k == curses.KEY_NPAGE:
            pos = min(end, pos+size)
        elif k in (10,13,curses.KEY_ENTER) and pos not in disabled:
            return pos, 'enter'
        elif k == 27:
            return pos, 'back'


def notice(s, title, lines):
    return menu(s, title, lines or ['OK'], document=True)[1]


def confirm(s, title, action, hint=''):
    return menu(s, title, ['Cancel', action], hint) == (1, 'enter')


def edit(s, label, value):
    cursor = len(value)
    while True:
        s.erase()
        width = max(1, s.getmaxyx()[1]-2)
        start = max(0, cursor-width+1)
        put(s, 0, label, curses.A_BOLD)
        put(s, 2, value[start:cursor]+'|'+value[cursor:])
        put(s, 4, 'Left/Right  Home/End  Ctrl-U clear  Enter accept  Esc cancel')
        s.refresh()
        k = s.get_wch()
        if k == '\x1b':
            return None
        if k in ('\n', '\r', curses.KEY_ENTER):
            return os.path.expanduser(value)
        if k == curses.KEY_HOME:
            cursor = 0
        elif k == curses.KEY_END:
            cursor = len(value)
        elif k == curses.KEY_LEFT:
            cursor = max(0, cursor-1)
        elif k == curses.KEY_RIGHT:
            cursor = min(len(value), cursor+1)
        elif k in ('\b','\x7f',curses.KEY_BACKSPACE) and cursor:
            cursor -= 1
            value = value[:cursor]+value[cursor+1:]
        elif k == curses.KEY_DC:
            value = value[:cursor]+value[cursor+1:]
        elif k == '\x15':
            value, cursor = '', 0
        elif isinstance(k, str) and k.isprintable():
            value = value[:cursor]+k+value[cursor:]
            cursor += 1


def group_menu(s, folder, title, v):
    fields = GROUPS[title]
    j = 0
    while True:
        disabled = {i for i, f in enumerate(fields) if not available(f[0], v)}
        rows = [label+': '+('inactive' if i in disabled else display(folder, key, v))
                for i,(key,label,_,_) in enumerate(fields)]
        j, action = menu(s, title, rows, lambda i: fields[i][3], j, disabled)
        if action == 'back':
            return
        key, label, choices, hint = fields[j]
        if key == '_autofdo_profile_name':
            select_profile(s, folder, v)
        elif choices:
            current = v[key]
            labels = list(choices)
            if key == '_cpusched':
                choices = ('bore', 'eevdf')
                labels = ['BORE', 'EEVDF']
                current = 'bore' if current == 'cachyos' else current
            elif key == '_cpuidle_governor':
                hint = lambda i: IDLE[choices[i]]
            index = choices.index(current) if current in choices else 0
            i, action = menu(s, label, labels, hint, index)
            if action == 'enter':
                v[key] = choices[i]
                if key == '_propeller' and v[key] == 'no':
                    v['_propeller_profiles'] = 'no'
        else:
            value = edit(s, label, v[key])
            if value is not None:
                if value.strip():
                    v[key] = value
                else:
                    notice(s, label, ['Error: A path is required. Previous value retained.'])


def options_menu(s, options):
    keys = list(BUILD_LABELS)
    j = 0
    while True:
        rows = [BUILD_LABELS[k]+': '+('yes' if options[k] else 'no') for k in keys]
        j, action = menu(s, 'Build options', rows+['Back'],
                         'Command: '+shlex.join(build_command(options)), j)
        if action == 'back' or j == len(keys):
            return
        k = keys[j]
        if k == 'checksums' and not options[k]:
            if not confirm(s, 'Refresh temporary checksums?', 'Enable checksum update',
                           'Only for intentional changes to trusted sources.'):
                continue
        options[k] = not options[k]


def review(s, folder, v, options, build):
    errors = validate(folder, v) + build_preflight(options)
    paths = []
    recipe = None
    if not os.access(folder, os.W_OK | os.X_OK):
        errors.append('Cannot write to '+str(folder))
    try:
        recipe = snapshot(folder, v, options)
        if not errors:
            paths = packages(folder, recipe)
    except (OSError, ValueError) as exc:
        errors.append(str(exc))
    title = 'Build summary / Enter to continue' if build and not errors else 'Build summary'
    action = notice(s, title, summary(folder, v, options, paths, errors))
    if action == 'back' or not build or errors:
        return None
    if profiling(v) and (folder/'vmlinux.unstripped').exists():
        if not confirm(s, 'Replace existing vmlinux.unstripped?', 'Allow replacement'):
            return None
    if options['checksums'] and not confirm(s, 'Refresh temporary checksums?', 'Update for this build',
                                            'Only proceed if all sources are trusted.'):
        return None
    if not confirm(s, 'Save and build with '+shlex.join(build_command(options))+'?',
                   'Save and build (no installation)', folder.name+' / '+profile_display(folder,v)):
        return None
    persist(folder, v, options)
    return folder, v.copy(), options.copy(), recipe, paths


def branch_menu(s, folder):
    saved = load(folder)
    previous = build_options(folder)
    v, options = saved.copy(), previous.copy()
    first = not (folder/'config.conf').exists()
    if first:
        i, action = menu(s, folder.name+' / Starting configuration',
                         ['Portable defaults (recommended)', 'Maintainer defaults'],
                         lambda i: ['Generic x86-64, system LLVM, ThinLTO, no NVIDIA or AutoFDO.',
                                    'Read the release PKGBUILD. Check your toolchain paths.'][i])
        if action == 'back':
            return None
        if i == 0:
            v = portable(folder)
    names = list(GROUPS)+['Build options','Review configuration','Save configuration',
                          'Save & build','Portable defaults','Maintainer defaults','Back']
    pos = 0
    while True:
        dirty = v != saved or options != previous
        pos, action = menu(s, folder.name+(' *' if dirty else ''), names,
                           'Changes apply to this variant only. * Unsaved changes' if dirty else '', pos)
        item = names[pos]
        if action == 'back' or item == 'Back':
            if not dirty or confirm(s, 'Discard unsaved changes?', 'Discard'):
                return None
            continue
        try:
            if item in GROUPS:
                group_menu(s, folder, item, v)
            elif item == 'Build options':
                options_menu(s, options)
            elif item in ('Portable defaults', 'Maintainer defaults'):
                if confirm(s, 'Replace kernel settings?', 'Reset', 'Build options remain unchanged.'):
                    v = portable(folder) if item == 'Portable defaults' else defaults(folder)
            elif item == 'Save configuration':
                errors = validate(folder,v)
                if errors:
                    notice(s, 'Validation failed', ['Error: '+e for e in errors])
                    continue
                persist(folder, v, options)
                saved, previous = v.copy(), options.copy()
                notice(s, 'Saved', ['config.conf and build-options.json saved.',
                                    'Move config.conf aside before a manual release build.'])
            else:
                result = review(s, folder, v, options, item == 'Save & build')
                if result:
                    return result
        except (ValueError, OSError) as exc:
            notice(s, 'Configuration error', ['Error: '+str(exc)])


def app(s):
    init_ui()
    branch = 0
    while True:
        branch, action = menu(s, 'Select branch', ['Stable (linux-hC)',
                              'Release candidate (linux-hC-rc)', 'Exit'], pos=branch)
        if action == 'back' or branch == 2:
            return None
        try:
            result = branch_menu(s, ROOT/('linux-hC','linux-hC-rc')[branch])
            if result:
                return result
        except (ValueError, OSError) as exc:
            notice(s, 'Cannot open variant', ['Error: '+str(exc),
                   'Check config.conf and build-options.json in the selected directory.'])


if __name__ == '__main__':
    if os.geteuid() == 0:
        raise SystemExit('Run as a regular user, not root.')
    try:
        job = curses.wrapper(app)
        if job:
            raise SystemExit(run_build(*job))
    except KeyboardInterrupt:
        raise SystemExit(130)
