# linux-hC

A personal Linux kernel built for my own use, based on the CachyOS PKGBUILD and a selection of patches from various upstream and community projects.

The goal is to create a responsive and efficient kernel tailored to my hardware and preferences, rather than a general-purpose kernel intended for everyone.

This repository is primarily maintained for my personal use. I make it publicly available for anyone interested in experimenting with it.

## Quick start · Configurator v1.2.0

The linux-hC repository includes both kernel variants and the optional terminal configurator. You can also [build manually](#building-manually).

On an up-to-date Arch Linux x86-64 system, install the basic tools, clone the repository and start the configurator.

```bash
sudo pacman -S --needed base-devel git python
git clone https://github.com/hellsgod/linux-hC.git
cd linux-hC
./configure.sh
```

If you already have a trusted checkout, run `./configure.sh` from its root. Run the configurator and makepkg as a regular user.

1. Choose **Stable** or **Release candidate**. Each variant remembers its own settings.
2. On first use, select **Portable defaults** for generic x86-64, system LLVM and ThinLTO. **Maintainer defaults** uses the custom LLVM paths in the PKGBUILD.
3. For an everyday desktop build, you can select **AutoFDO & Propeller → AutoFDO profile → hC-balanced.afdo**. Portable defaults leave AutoFDO and NVIDIA off. If you need NVIDIA Open, enable it under **Modules & advanced**.
4. Choose **Review configuration** to check prerequisites and expected packages. The preview runs `makepkg --packagelist` on a temporary PKGBUILD.
5. Select **Save & build**, read the summary and press Enter to continue to confirmation. Esc backs out without saving. **Save configuration** saves both kernel and build settings without compiling.

The configurator builds packages without installing them. See [Installing and booting](#installing-and-booting). Keep a working kernel installed as a fallback.

## About

`linux-hC` and `linux-hC-rc` use a modified version of the [CachyOS PKGBUILD](https://github.com/CachyOS/linux-cachyos).

I integrate selected patches and optimizations from projects such as ZEN, CachyOS, Clear Linux, XanMod, pf-kernel, and independent kernel developers.

My [kernel source repository](https://github.com/hellsgod/linux) contains separate branches for each kernel version, where I maintain the changes included in my patch collections, such as `base.patch` and `fixes.patch`.

Each change is kept as an individual commit, preserving the original author's attribution and commit message. This allows anyone interested to browse the corresponding branches and see exactly which changes are included, rather than having to dig through large patch files.

The patch files themselves are generated using `git diff`, as I previously encountered issues with `git format-patch` during the PKGBUILD build process.

Patches from [firelzrd](https://github.com/firelzrd), including BORE, poc-selector, NAP, Cambyses, and lru_cast, are maintained by their original developer and integrated separately.

`linux-hC` is a personal project, developed primarily for my own use and tailored to my hardware, preferences, and interests.

I enjoy experimenting with different approaches to kernel development, learning from other developers, and sharing ideas and improvements along the way.

I'm happy to make my work publicly available and always appreciate constructive feedback, bug reports, and technical discussions.

However, I prefer to keep this project as a hobby rather than turn it into a community-maintained kernel. Features and patches are selected based on my own interests and requirements, and I don't intend to provide ongoing support or accommodate individual feature requests.

You're welcome to use, modify, and experiment with it to suit your own needs.

## Design Philosophy

My goal with `linux-hC` is not to achieve maximum performance through aggressive tuning or brute-force optimizations, but to make better use of the available hardware by reducing unnecessary overhead and improving efficiency.

I primarily focus on three areas:

- **Responsiveness:** Keeping the system responsive and interactive, even under heavy workloads and high CPU utilization.
- **Efficiency:** Improving how system resources are managed and utilized, rather than simply pushing the hardware harder.
- **Practical performance:** Prioritizing consistent behavior and a smooth everyday experience over synthetic benchmark results.

I prefer targeted changes to scheduling, load balancing, CPU idle behavior, and memory management that fit this approach.

Patches are selected based on their design, potential benefits, and relevance to my own usage. I'm also willing to experiment with newer approaches, even if their benefits are not immediately measurable.

I don't believe that more features necessarily make a better kernel. Instead, I focus on a carefully selected set of changes that serve a clear purpose, rather than including every available tweak or optimization simply because it exists.

Most testing is done through real-world usage, including gaming, multitasking, and compiling large projects under full CPU load. Feedback from other users and different hardware configurations is also valuable.

I do not claim that every modification provides a measurable performance improvement, nor do I aim to outperform other kernels in benchmarks.

Ultimately, `linux-hC` is about finding a balance between responsiveness, efficiency, and stability that works well for my everyday use.

## Kernel Versions

| Package | Description |
|---|---|
| `linux-hC` | Stable upstream kernel releases |
| `linux-hC-rc` | Release candidates and experimental development |

**Development and support policy:**

- Most development takes place on the RC branch.
- I generally use the latest release candidate on my own system.
- When a new kernel series reaches stable, support for the previous stable series is dropped.
- No LTS versions are maintained.
- Kernel versions are not necessarily maintained until their upstream EOL.
- Features are added or removed based on my personal requirements and testing.
- Compatibility with other hardware configurations is not guaranteed.

This is not intended to be a kernel for everyone.

## Features

### Scheduling and CPU Management

- **BORE (Burst-Oriented Response Enhancer)** — Default scheduler enhancements by Masahito Suzuki. [Repository](https://github.com/firelzrd/bore-scheduler)
- **poc-selector** — Optimized idle CPU selection. [Repository](https://github.com/firelzrd/poc-selector)
- **Cambyses** — Custom load-balancing optimizations. [Repository](https://github.com/firelzrd/cambyses)
- **TEO** — Default CPU idle governor instead of menu, with the option to explicitly select a governor suited to the user's hardware and workload.
- **NAP** — Alternative CPU idle governor, compiled into the kernel but requiring explicit activation through the kernel command line. [Repository](https://github.com/firelzrd/nap)

### Memory Management

- Selected memory management tweaks from ZEN, including compaction and watermark adjustments.
- **lru_cast** — Cost-Aware Self-Tuning LRFU page replacement algorithm. [Repository](https://github.com/firelzrd/lru_cast)

### Compiler and Build Configuration

- Built using my custom **LLVM/Clang 24** toolchain. [Repository](https://github.com/hellsgod/clang)
- **ThinLTO** enabled by default.
- **AutoFDO (Automatic Feedback-Directed Optimization)** enabled by default, using workload-specific profiles generated with my [hC-AutoFDO](https://github.com/hellsgod/hC-autofdo) tool.
- Rust support enabled.
- Additional compiler and build configuration adjustments for my personal setup.

## AutoFDO and Workload Profiling

I use AutoFDO to guide compiler optimizations based on actual kernel activity rather than relying exclusively on static compiler heuristics.

Since I regularly compile the Linux kernel and LLVM while continuing to use my desktop for other tasks, I wanted my profiles to reflect more than just compilation workloads. Responsiveness, everyday desktop usage, scheduler activity, and transitions between load and idle are equally important to me.

For this purpose, I developed [hC-AutoFDO](https://github.com/hellsgod/hC-autofdo), a standalone tool that automates workload recording, profile conversion, recording quality analysis, and weighted profile merging.

The profiles included in this repository are collected on my AMD Ryzen 9 9950X.

### Available Profiles

I provide two AutoFDO profiles with different workload weightings:

| Workload | Development | Balanced |
|---|---:|---:|
| Linux kernel compilation | 46% | — |
| LLVM compilation | 29% | — |
| schbench | 10% | 30% |
| Desktop workload | 15% | 70% |

#### Development — `hC-development.afdo`

This profile reflects my own usage pattern, where compiling large projects is a regular part of my everyday desktop use.

It combines compilation workloads with scheduler activity and simulated desktop usage. The intention is to retain a focus on compilation-heavy workloads without neglecting interactive behavior.

#### Balanced — `hC-balanced.afdo`

This profile is intended for systems where compiling large projects is not a primary workload.

It places greater emphasis on everyday desktop usage, multitasking, scheduler activity, and transitions between load and idle.

Both profiles are generated from the same profiling session using different workload weightings. The Balanced profile excludes the compilation recordings entirely.

### Profile Selection

I deliberately distinguish between usage patterns rather than hardware classes. A laptop used for software development may benefit from a different profile than a powerful desktop primarily used for browsing, gaming, and everyday tasks.

I do not consider either profile universally superior. They represent different workload priorities, and their actual benefits may vary depending on hardware, kernel configuration, and individual usage.

If neither profile reflects your usage particularly well, you are welcome to use hC-AutoFDO to generate your own profile.

For more information about the profiling process, available presets, workload design, and configuration options, see the [hC-AutoFDO repository](https://github.com/hellsgod/hC-autofdo).

### Additional Patches

- Selected fixes and optimizations from Clear Linux, ZEN, CachyOS, XanMod, and pf-kernel.
- Various upstream fixes and patches.

The exact patch selection may change between kernel versions.

## Using the Configurator

Use the arrow keys, Home, End and Page Up/Down to navigate. Enter selects an item and Esc returns to the previous screen. In path fields, Ctrl-U clears the value and Esc cancels editing. Set `NO_COLOR=1` for monochrome output.

An asterisk beside the variant marks unsaved changes. Dimmed entries labelled **inactive** depend on another setting. For example, enable Custom LLVM to edit the toolchain paths.

### Starting configurations

| Setting | Maintainer defaults | Portable defaults |
|---|---|---|
| CPU architecture | Zen 4 | Generic x86-64 |
| Compiler | Custom LLVM | System LLVM |
| LTO | ThinLTO | ThinLTO |
| Scheduler | BORE (CachyOS selection) | BORE (CachyOS selection) |
| AutoFDO | Development profile | Disabled |
| NVIDIA open module | Enabled | Disabled |
| CPU idle governor | Auto | Auto |
| Debug package | Disabled | Disabled |

Maintainer defaults are read from the selected PKGBUILD, so they can evolve with the kernel. Portable defaults start from those defaults and override the architecture, toolchain, NVIDIA, AutoFDO and idle governor settings; they are not a separate kernel configuration. The table describes the settings shipped with this release.

### Configuration categories

| Category | Options |
|---|---|
| CPU & architecture | Architecture, scheduler, idle governor, performance frequency governor |
| Kernel & memory | hC tuning, timer frequency, tick mode, preemption, transparent hugepages |
| Compiler & LTO | Custom LLVM paths, Thin/Full/no LTO, package suffixes, KCFI |
| AutoFDO & Propeller | Profile selection, profiling build, optional debug package, Propeller |
| Modules & advanced | NVIDIA open module, localmodconfig, running kernel config, nconfig/xconfig |

The summary shows your selections before Kconfig resolves dependencies. The scheduler menu displays the legacy `cachyos` setting as BORE.

**Use running kernel config** loads `/proc/config.gz` before applying your settings. This applies to both variants and manual builds. Leave it off to start with the bundled config. Disabling the performance frequency override keeps the base frequency governor.

Review the final configuration if you use nconfig or xconfig. Local module selection may omit drivers for hardware you connect later.

### Build options

**Save configuration** writes the settings without building. **Save & build** verifies sources and builds with `makepkg -scC` by default:

| Option | Default | Purpose |
|---|---|---|
| `-s` | On | Install missing repository dependencies |
| `-c` | On | Clean work files after a successful build |
| `-C` | On | Clean the source directory before building |
| `updpkgsums` | Off | Regenerate temporary recipe checksums for intentional source changes |

The flags can be toggled independently. Checksum regeneration requires `pacman-contrib` and explicit confirmation; do not use it to bypass an unexpected integrity failure. `makepkg --verifysource` runs before compilation, and failed commands stop the sequence. The PKGBUILD declares build dependencies, including Rust and LLVM where applicable. AUR dependencies, unavailable repository versions (including the required pahole version for LTO), and custom toolchains must be supplied separately. Allow sufficient disk space and RAM for kernel compilation.

### Local configuration

Both kernel settings and build options stay in memory until you explicitly save or confirm a build. Resetting kernel defaults keeps your build options. A failed preflight or a cancelled confirmation leaves existing files untouched. After confirmation the saved settings remain available even if compilation fails.

The summary shows available RAM and free space on the variant filesystem. Below 30 GiB the configurator displays an advisory warning. Actual space requirements vary with the configuration and your makepkg directories. A profiling build requests confirmation before replacing an existing `vmlinux.unstripped`.

Each variant stores its own `config.conf` and `build-options.json`, ignored by Git. The former is sourced as trusted shell code by the PKGBUILD; only use files you trust. Removing `config.conf` restores the PKGBUILD defaults (subject to any environment overrides). Removing `build-options.json` restores the default TUI build options. Neither file is required for a manual build.

## Building Manually

Enter `linux-hC` or `linux-hC-rc` and edit the options near the top of the PKGBUILD. **Move any local `config.conf` aside before preparing a release.** Otherwise the PKGBUILD loads those overrides, and the NVIDIA selection can change the number of sources.

For an unchanged release, use the shipped checksums. After intentional changes to trusted sources or the NVIDIA source selection, maintainers can run `updpkgsums` followed by `makepkg -cC`.

### Architecture and compiler

```bash
: "${_processor_opt=generic}"
: "${_custom_llvm=no}"
: "${_use_llvm_lto:=thin}"
```

Supported architecture selections are `generic` (x86-64 baseline), `generic_v2`, `generic_v3`, `generic_v4`, `zen4` (znver4), and `native`. Higher ISA levels and native builds require compatible target CPUs. The graysky2 compiler patch is not used.

For custom LLVM, set `_custom_llvm=yes` and adjust `_custom_llvm_path` and `_custom_libclang_path` to the actual bin and lib directories. The latter is needed for Rust-related build components. My prebuilt toolchain is available in the [clang repository](https://github.com/hellsgod/clang).

### AutoFDO and NVIDIA

```bash
: "${_autofdo:=yes}"
: "${_autofdo_profile_name=hC-balanced.afdo}"
: "${_build_nvidia_open:=no}"
```

Use `hC-development.afdo`, `hC-balanced.afdo`, or a local `.afdo` filename. Set `_autofdo=no` to disable AutoFDO. Enable `_build_nvidia_open=yes` only for supported NVIDIA hardware and ensure the matching `nvidia-utils` version is available. The module is packaged separately for the corresponding kernel; it is not a substitute for the userspace driver.

Build without installing:

```bash
makepkg -scC
```

Maintainers can continue using `updpkgsums` after intentional source or manual configuration changes, followed by `makepkg` as usual. NVIDIA Open is appended to the source array only when enabled. Release PKGBUILDs should be published with NVIDIA enabled and the complete checksum array, with the NVIDIA checksum last.

### How the TUI handles checksums

The configurator uses the same settings for preview, source verification and compilation. It adjusts the checksum list in a temporary PKGBUILD and leaves the original untouched.

- Disabling NVIDIA skips its download and removes its final checksum from the temporary copy.
- Both bundled AutoFDO profiles stay in the source list. Release checksums do not cover custom local AutoFDO or Propeller profiles.
- If a manual update removed the NVIDIA checksum, restore the complete release checksums before enabling NVIDIA again.
- Enabling `updpkgsums` saves your preference with the other build options. Each build asks for confirmation. Regenerated checksums apply only to the temporary recipe.

### Testing the configurator

Run `python3 -m unittest -v` from the project root with Python 3 and Bash. The offline tests use temporary directories and mock the package manager. They exercise both recipes without downloading sources or compiling a kernel.

## Installing and booting

After a successful TUI build, use the reported package paths. For manual builds run `makepkg --packagelist` in the selected kernel directory. Install the desired kernel and matching headers using `sudo pacman -U` with their actual package filenames. Include the matching NVIDIA open module package if you selected it and need it. The optional debug package is not required for normal use or AutoFDO profiling.

Ensure your initramfs and bootloader entries are correctly configured for the new kernel. Keep an existing working kernel and boot entry available. Reboot into the new kernel and check `uname -r`.

## Creating a Personal AutoFDO Profile

1. In the configurator, select **AutoFDO & Propeller → AutoFDO profile → Profiling build (without profile)**. Leave **Debug package** disabled unless you independently need it.
2. Build and install the kernel, then boot it.
3. Copy the exported `vmlinux.unstripped` from the selected kernel directory into the root directory of [hC-autofdo](https://github.com/hellsgod/hC-autofdo).
4. Follow the hC-autofdo instructions to record workloads and generate a profile on the matching running kernel.
5. Copy the generated `.afdo` file into the selected linux-hC kernel directory. Reopen the profile menu (or refresh the list), select the file, and rebuild.

For the equivalent manual profiling build, use:

```bash
: "${_autofdo:=yes}"
: "${_autofdo_profile_name=}"
: "${_build_debug:=no}"
```

The empty profile name adds `-profile` to the kernel package name, for example `linux-hC-rc-profile`. Profiling builds enable full, non-split DWARF5 debug information independently of the optional `-dbg` package. The PKGBUILD copies the actual `vmlinux.unstripped` build artifact into the package directory before packaging; it does not substitute the ordinary `vmlinux`. The export survives `makepkg -scC` and is ignored by Git. It can exceed 1 GiB, so allow additional disk space.

Other build modes neither export nor delete this file. An older export may remain, so always use the ELF from the exact kernel build being profiled. The export is replaced only after a successful copy. The configurator discovers local `.afdo` files dynamically; only Development and Balanced are bundled.

## CPU Idle Governors

The configurator offers `auto`, `menu`, `teo`, `nap`, `ladder` and `haltpoll`. Explicit selections add `cpuidle.governor=` to the built-in x86 kernel command line, preserving unrelated arguments and leaving bootloader files untouched. Auto removes that built-in governor argument and lets the kernel select a governor. Governor ratings are not modified. Bootloader arguments may take precedence; runtime availability depends on hardware and kernel support.

Check the active and available governors after boot:

```bash
cat /sys/devices/system/cpu/cpuidle/current_governor
cat /sys/devices/system/cpu/cpuidle/available_governors
```

## A Modular Approach

My intention is to provide independent tools that help users tailor a kernel to their own hardware and workload, rather than prescribe a universally optimal configuration.

| Project | Purpose |
|---|---|
| linux-hC | Configure and build a kernel with selected patches and build options. |
| [hC-autofdo](https://github.com/hellsgod/hC-autofdo) | Generate personal AutoFDO profiles from representative workloads. |
| hC-idlebench | Measure CPU idle governor behavior on the target system to inform governor selection (separate project in development). |

None of these tools is a mandatory dependency of the others. You can build linux-hC manually, use a bundled profile or disable AutoFDO, and choose an idle governor without running benchmarks. The companion tools are intended to support informed choices, not guarantee performance improvements.

## Disclaimer

This kernel is provided **as-is**, without any warranty or guarantee of stability, compatibility, or performance.

It is developed and tested primarily on my own hardware. Experimental patches, release candidates, and other optimizations may introduce regressions or unexpected behavior.

Use it at your own risk.

## Credits

Thanks to the Linux kernel developers, CachyOS, ZEN, Clear Linux, XanMod, pf-kernel, and the independent developers whose work makes this project possible.

All credit for individual patches and features belongs to their respective authors and maintainers.

