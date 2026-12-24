const ts=require(process.argv[2]||'typescript')
const fs=require('node:fs')
for(const name of ['history','engine','extension']){
  const out=ts.transpileModule(fs.readFileSync(name+'.ts','utf8'),{
    reportDiagnostics:true,compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}})
  if(out.diagnostics.length)throw Error(JSON.stringify(out.diagnostics))
  fs.writeFileSync(name+'.js',out.outputText)
}
