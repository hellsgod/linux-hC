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

ROOT = Path(__file__).resolve().parent
# key, label, choices (None = text), help
Y = ('no', 'yes')
GROUPS = {
    'CPU & architecture': [
        ('_processor_opt','Architecture',('generic','generic_v2','generic_v3','generic_v4','zen4','native'),'Native targets the build CPU; generic v1 is portable x86-64.'),
        ('_cpusched','Scheduler',('cachyos','bore','eevdf'),'BORE or upstream EEVDF. Other schedulers need additional pinned patches.'),
        ('_cpuidle_governor','Idle governor',('auto','menu','teo','nap','ladder','haltpoll'),'Built-in boot parameter; all available governors remain compiled in.'),
        ('_per_gov','Performance frequency governor',Y,'No retains the base configuration (schedutil).')],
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
        ('_use_current','Use running kernel config',Y,'Advanced: running config replaces most earlier settings.'),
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
    return values

def validate(folder, v):
    errors = []
    for k, (_, label, choices, _) in FIELDS.items():
        if k not in v or (choices and v[k] not in choices): errors.append('Invalid '+label)
    if v['_use_llvm_lto']=='none' and any(v[k]=='yes' for k in ('_autofdo','_propeller','_use_kcfi','_custom_llvm')): errors.append('Non-LTO path requires AutoFDO, Propeller, KCFI and custom LLVM off.')
    if v['_build_nvidia_open']==v['_use_kcfi']=='yes': errors.append('Disable KCFI or NVIDIA open modules.')
    if v['_custom_llvm']=='yes':
        for tool in ('clang','ld.lld','llvm-ar','llvm-nm','llvm-objcopy','llvm-objdump','llvm-readelf','llvm-strip'):
            if not os.access(Path(v['_custom_llvm_path'])/tool,os.X_OK): errors.append('Missing LLVM tool: '+tool)
        if not (Path(v['_custom_libclang_path'])/'libclang.so').is_file(): errors.append('Missing libclang.so')
    name=v['_autofdo_profile_name']
    if v['_autofdo']=='yes':
        if name and (Path(name).name!=name or not name.endswith('.afdo') or not (folder/name).is_file()): errors.append('Profile must be an existing local .afdo filename.')
    if v['_propeller_profiles']=='yes' and (v['_propeller']!='yes' or not all((folder/f).is_file() for f in ('propeller_cc_profile.txt','propeller_ld_profile.txt'))): errors.append('Propeller profiles require enabled Propeller and both profile files.')
    if v['_localmodcfg']=='yes' and not Path(v['_localmodcfg_path']).is_file(): errors.append('Module database missing.')
    if v['_use_current']=='yes' and not Path('/proc/config.gz').is_file(): errors.append('Running kernel config unavailable.')
    if v['_makenconfig']==v['_makexconfig']=='yes': errors.append('Choose only one Kconfig editor.')
    return errors

def save(folder,v):
    with tempfile.NamedTemporaryFile(mode='w',dir=folder,delete=False) as f:
        f.write('# Generated by linux-hC Configurator. Trusted shell assignments.\n')
        for k in FIELDS: f.write(k+'='+shlex.quote(v[k])+'\n')
    os.replace(f.name,folder/'config.conf')

def menu(stdscr,title,rows,helptext='',pos=0):
    while True:
        stdscr.erase(); h,w=stdscr.getmaxyx()
        def put(y,s,attr=0):
            if 0<=y<h-1: stdscr.addnstr(y,0,s,max(0,w-1),attr)
        put(0,'linux-hC Configurator v1.1.1 | '+title,curses.A_BOLD)
        n=max(1,h-5); start=max(0,pos-n+1)
        for i in range(start,min(len(rows),start+n)): put(i-start+2,rows[i],curses.A_REVERSE if i==pos else 0)
        put(h-3,helptext); put(h-2,'Up/Down: navigate | Enter: select | Esc: back')
        stdscr.refresh(); k=stdscr.getch()
        if k==curses.KEY_UP: pos=(pos-1)%len(rows)
        elif k==curses.KEY_DOWN: pos=(pos+1)%len(rows)
        elif k in (10,13,curses.KEY_ENTER): return pos,'enter'
        elif k==27: return pos,'back'

PROFILE_HELP = {
    'hC-balanced.afdo': 'General desktop and everyday workloads; no compilation recordings.',
    'hC-development.afdo': 'Development and compilation-heavy workloads.',
    'hC-interactive.afdo': 'Interactive workload profile generated by hC-autofdo.',
}

def profile_display(folder, v):
    if v['_autofdo'] != 'yes': return 'Disabled'
    name = v['_autofdo_profile_name']
    if not name: return 'Profiling build (without profile)'
    return name + ('' if (folder/name).is_file() else ' [missing]')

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

def edit(stdscr,label,value):
    stdscr.erase(); stdscr.addnstr(0,0,label, stdscr.getmaxyx()[1]-1); stdscr.addstr(1,0,'New value (empty is allowed): '); stdscr.refresh()
    curses.echo(); curses.curs_set(1)
    try: return stdscr.getstr(2,0,4096).decode()
    finally: curses.noecho(); curses.curs_set(0)

def notice(s,title,lines):
    menu(s,title,lines or ['OK'],'Enter or Esc to return')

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

def save_build_options(folder, options):
    with tempfile.NamedTemporaryFile(mode='w', dir=folder, delete=False) as f:
        json.dump(options, f, indent=2)
        f.write('\n')
    os.replace(f.name, folder / 'build-options.json')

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
    body = m[1]
    token = r"(?:'[0-9a-fA-F]{128}'|\"[0-9a-fA-F]{128}\"|[0-9a-fA-F]{128})"
    if not re.fullmatch(r'\s*' + token + r'(?:\s+' + token + r')*\s*', body):
        raise ValueError('Expected literal BLAKE2 checksums (no SKIP).')
    sums = shlex.split(body)
    # Count unconditional sources from the maintained one-source-per-line layout.
    src = re.search(r'^source=\(\n(.*?)\)\s*$', recipe, re.M | re.S)
    if (not src or len(re.findall(r'^\s*source\+=', recipe, re.M)) != 1
            or not re.search(r'^if \[\[ \$_build_nvidia_open == yes \]\]; then\n    source\+=\("nvidia-open-.*"\)\nfi$', recipe, re.M)
            or any(not re.fullmatch(r'\s*"[^"]+"', line) for line in src[1].splitlines())):
        raise ValueError('Unsupported source layout in PKGBUILD')
    count = len(src[1].splitlines())
    if len(sums) not in (count, count + 1):
        raise ValueError('Unexpected checksum count; refresh the original PKGBUILD manually.')
    if nvidia and len(sums) == count and not refresh:
        raise ValueError('NVIDIA checksum missing. Enable NVIDIA and run updpkgsums manually, or explicitly enable checksum refresh for this build.')
    if not nvidia and len(sums) == count + 1:
        recipe = recipe[:m.start(1)] + "\n" + "".join("    '" + checksum + "'\n" for checksum in sums[:-1]) + recipe[m.end(1):]
    return recipe


def run_build(folder, options):
    errors = build_preflight(options)
    if errors:
        print('\n'.join(errors)); return 1
    v = load(folder)
    profiling = v['_autofdo'] == 'yes' and not v['_autofdo_profile_name']
    start = time.monotonic()
    status = 1
    path = None
    try:
        recipe = build_recipe(folder, v['_build_nvidia_open'] == 'yes', options['checksums'])
        with tempfile.NamedTemporaryFile(mode='w', dir=folder, prefix='.PKGBUILD.tui.', delete=False) as f:
            path = Path(f.name)
            f.write(recipe)
        args = ['-p', path.name]
        commands = ([['updpkgsums', path.name]] if options['checksums'] else []) + [['makepkg', *args, '--verifysource'], build_command(options) + args]
        for command in commands:
            print('\n> '+shlex.join(command), flush=True)
            status = subprocess.call(command, cwd=folder)
            if status: break
        if status == 0:
            print('Expected package paths:')
            subprocess.call(['makepkg', *args, '--packagelist'], cwd=folder)
            if profiling:
                print('Profiling ELF: '+str(folder/'vmlinux.unstripped'))
                print('Copy this file into the hC-autofdo root directory before recording.')
            print('Packages were not installed.')
    except KeyboardInterrupt:
        status = 130
    except (OSError, ValueError) as exc:
        print(exc); status = 1
    finally:
        if path is not None:
            path.unlink(missing_ok=True)
    print(f'\nBuild {"successful" if status == 0 else "failed or interrupted"} (exit {status}); elapsed {time.monotonic()-start:.1f} s')
    return status

def app(s):
    curses.curs_set(0); branch=0
    while True:
        branch,action=menu(s,'Select branch',['Stable (linux-hC)','Release candidate (linux-hC-rc)','Exit'],pos=branch)
        if action=='back' or branch==2: return None
        folder=ROOT/('linux-hC','linux-hC-rc')[branch]; v=load(folder); options=build_options(folder); pos=0
        while True:
            names=list(GROUPS)+['Build options','Review configuration','Save configuration','Save & build','Portable defaults','Maintainer defaults','Back']
            pos,action=menu(s,folder.name,names,pos=pos)
            if action=='back' or names[pos]=='Back':
                if v!=load(folder) and menu(s,'Discard unsaved changes?',['No','Yes'])[0]!=1: continue
                break
            if names[pos] in GROUPS:
                fields=GROUPS[names[pos]]; j=0
                while True:
                    j,a=menu(s,names[pos],[f"{label}: {profile_display(folder,v) if k == '_autofdo_profile_name' else (v[k] or '(empty)')}" for k,label,_,_ in fields],pos=j)
                    if a=='back': break
                    k,label,choices,helptext=fields[j]
                    if k=='_autofdo_profile_name' and a=='enter':
                        select_profile(s,folder,v)
                    elif a=='enter' and choices:
                        i,a=menu(s,label,list(choices),helptext,choices.index(v[k]) if v[k] in choices else 0)
                        if a=='enter': v[k]=choices[i]
                    elif a=='enter':
                        val=edit(s,label,v[k]); v[k]=os.path.expanduser(val) if k.endswith('_path') else val
            elif names[pos]=='Build options':
                j=0
                while True:
                    keys=list(BUILD_LABELS)
                    rows=[f'{BUILD_LABELS[k]}: {"yes" if options[k] else "no"}' for k in keys]+['Command: '+shlex.join(build_command(options)), 'Back']
                    j,a=menu(s,'Build options',rows,pos=j)
                    if a=='back' or (a=='enter' and j==len(keys)+1): break
                    if a=='enter' and j<len(keys):
                        k=keys[j]
                        if k=='checksums' and not options[k]:
                            i,b=menu(s,'Warning: refreshes temporary build checksums',['Cancel','Enable checksum update'],'Only enable for sources you trust.')
                            if i!=1 or b!='enter': continue
                        options[k]=not options[k]
                        save_build_options(folder,options)
            elif names[pos]=='Review configuration': notice(s,'Review',[f'{FIELDS[k][1]}: {v[k]}' for k in FIELDS]+validate(folder,v))
            elif names[pos] in ('Save configuration','Save & build'):
                errors=validate(folder,v)
                if errors: notice(s,'Validation failed',errors); continue
                save(folder,v)
                if names[pos]=='Save & build':
                    errors=build_preflight(options)
                    if errors: notice(s,'Build prerequisites',errors); continue
                    i,a=menu(s,'Build with '+shlex.join(build_command(options))+'?',['Cancel','Build (no installation)'])
                    if i==1 and a=='enter':
                        if options['checksums']:
                            i,a=menu(s,'updpkgsums updates temporary recipe only',['Cancel','Update checksums and build'])
                            if i!=1 or a!='enter': continue
                        return folder, options.copy()
                else: notice(s,'Saved',['config.conf saved'])
            else:
                i,a=menu(s,'Replace current settings?',['Cancel','Reset'])
                if i!=1 or a!='enter': continue
                v=defaults(folder)
                if names[pos]=='Portable defaults': v.update(_processor_opt='generic',_custom_llvm='no',_build_nvidia_open='no',_autofdo='no',_cpuidle_governor='auto',_custom_llvm_path=str(Path.home()/'clang24/bin'),_custom_libclang_path=str(Path.home()/'clang24/lib'))

if __name__=='__main__':
    if os.geteuid()==0: raise SystemExit('Run as a regular user, not root.')
    try: folder=curses.wrapper(app)
    except (ValueError,OSError) as e: raise SystemExit(str(e))
    if folder: raise SystemExit(run_build(*folder))
