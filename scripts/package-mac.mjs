import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {existsSync, mkdtempSync, mkdirSync, readFileSync, rmSync, symlinkSync, writeFileSync, copyFileSync} from 'node:fs';
import {homedir, tmpdir} from 'node:os';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

// Package without scripting Finder, changing system security, or launching the app.
const project=resolve(dirname(fileURLToPath(import.meta.url)), '..');
const appArgument=process.argv.slice(2).find(value=>!value.startsWith('--'));
const app=resolve(appArgument||join(project,'desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/macos/Doers.app'));
if(process.platform!=='darwin'||!existsSync(join(app,'Contents/Info.plist')))throw new Error('Compile Doers.app no macOS antes de criar o instalador.');
const info=key=>execFileSync('/usr/libexec/PlistBuddy',['-c',`Print :${key}`,join(app,'Contents/Info.plist')],{encoding:'utf8'}).trim();
const version=info('CFBundleShortVersionString');
if(!/^\d+\.\d+\.\d+$/.test(version)||info('CFBundleName')!=='Doers')throw new Error('Metadados inesperados no aplicativo.');
const binary=join(app,'Contents/MacOS',info('CFBundleExecutable'));
const architecture=execFileSync('/usr/bin/lipo',['-archs',binary],{encoding:'utf8'}).trim();
if(architecture!=='arm64')throw new Error('Esta embalagem espera a versão Apple Silicon (arm64).');
execFileSync('/usr/bin/codesign',['--verify','--deep','--strict',app],{stdio:'inherit'});
const releases=join(project,'desktop/releases');
mkdirSync(releases,{recursive:true});
const name=`Doers-${version}-arm64.dmg`,dmg=join(releases,name);
if(existsSync(dmg))throw new Error(`O instalador já existe: ${dmg}. Preserve ou renomeie a versão anterior antes de empacotar.`);
const staging=mkdtempSync(join(tmpdir(),'doers-mac-installer-'));
try{
  execFileSync('/usr/bin/ditto',[app,join(staging,'Doers.app')]);
  symlinkSync('/Applications',join(staging,'Aplicativos'));
  writeFileSync(join(staging,'Leia-me.txt'),`DOERS ${version} — MAC APPLE SILICON\n\nArraste Doers.app para Aplicativos e abra o aplicativo.\nEntre com sua conta da plataforma para conversar com o Steve.\n\nA plataforma e os agentes continuam no servidor. É necessária conexão com a internet.\nO login do aplicativo é separado da sessão do navegador.\n\nEsta versão interna usa assinatura local ad-hoc e ainda não tem notarização Apple.\nNão inclui atualizações automáticas nem notificações em segundo plano.\nPermita o microfone quando quiser gravar um áudio.\n\nPlataforma: https://doers.srv1954243.hstgr.cloud/\n`);
  execFileSync('/usr/bin/hdiutil',['create','-volname','Doers','-srcfolder',staging,'-format','UDZO',dmg],{stdio:'inherit'});
  execFileSync('/usr/bin/hdiutil',['verify',dmg],{stdio:'inherit'});
}finally{rmSync(staging,{recursive:true,force:true});}
const bytes=readFileSync(dmg),hash=createHash('sha256').update(bytes).digest('hex');
writeFileSync(join(releases,`${name}.sha256`),`${hash}  ${name}\n`);
writeFileSync(join(releases,'release.json'),JSON.stringify({name,version,architecture,bytes:bytes.length,sha256:hash,built_at:new Date().toISOString(),platform:'https://doers.srv1954243.hstgr.cloud/',signing:'ad-hoc',notarized:false},null,2)+'\n');
if(process.argv.includes('--copy-downloads')){
  const destination=join(homedir(),'Downloads',name);
  if(existsSync(destination))throw new Error(`Já existe um instalador em Downloads: ${destination}`);
  copyFileSync(dmg,destination);
  console.log(`Instalador em ${destination}`);
}
console.log(`${name}: ${bytes.length} bytes, SHA-256 ${hash}`);
