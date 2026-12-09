#!/usr/bin/env python3
"""Collect dependency license notices from the exact Cargo lockfiles."""
import json, pathlib, shutil, subprocess
root=pathlib.Path(__file__).resolve().parents[1]
output=root/'docs'/'licenses'/'crates';output.mkdir(parents=True,exist_ok=True)
cargo=shutil.which('cargo')
if not cargo: raise SystemExit('Install Rust and add cargo to PATH')
packages={}
for platform in ['x86_64-pc-windows-gnu','aarch64-linux-android']:
 meta=json.loads(subprocess.check_output([cargo,'metadata','--manifest-path',str(root/'desktop'/'Cargo.toml'),'--format-version','1','--locked','--filter-platform',platform],cwd=root,text=True))
 for package in meta['packages']:packages[package['id']]=package
rows=[]
for package in sorted(packages.values(),key=lambda x:(x['name'],x['version'])):
 if package.get('source') is None:continue
 base=pathlib.Path(package['manifest_path']).parent
 notices=[]
 for candidate in base.iterdir():
  if candidate.is_file() and any(candidate.name.upper().startswith(n) for n in ('LICENSE','LICENCE','COPYING','NOTICE','COPYRIGHT')):
   folder=output/(package['name']+'-'+package['version']);folder.mkdir(exist_ok=True)
   shutil.copyfile(candidate,folder/candidate.name);notices.append(candidate.name)
 rows.append('| '+package['name']+' | '+package['version']+' | '+(package.get('license') or 'See source')+' |')
text='''# Third-party notices\n\nABYSS FLEET original code is provided under the MIT license.\n\n## Fonts\n\n- Open Sans Regular/Semibold: Apache License 2.0, notices in `licenses/OpenSans-LICENSE.txt`.\n- Liberation Mono: SIL Open Font License 1.1, notices in `licenses/Liberation-LICENSE.txt`.\n\n## Windows WebView\n\nThe GNU Windows archive includes `WebView2Loader.dll` from webview2-com-sys 0.39.1 (Microsoft WebView2 SDK). The actual Microsoft Edge WebView2 Runtime must be installed on Windows; it is not redistributed inside this archive. See Microsoft's SDK license and distribution instructions:\n\n- https://www.nuget.org/packages/Microsoft.Web.WebView2/\n- https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution\n\n## Rust dependencies\n\nThese are dependency manifests resolved for the Windows and ARM64 Android targets, including build tools. Applicable notices copied from downloaded packages are in `licenses/crates/`. Exact resolved versions are locked in `desktop/Cargo.lock` and `Cargo.lock`.\n\n| Package | Version | Declared license |\n| --- | --- | --- |\n'''+ '\n'.join(rows)+'\n'
(root/'docs'/'THIRD_PARTY.md').write_text(text)
print('Collected dependency records:',len(rows))
print('License files:',len(list(output.rglob('*'))))
