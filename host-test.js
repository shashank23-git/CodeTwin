const vscode=require('vscode')
const assert=require('node:assert/strict')
const path=require('node:path'),fs=require('node:fs')
exports.run=async()=>{
 const report=path.join(__dirname,'host-result.json')
 try{
   const ext=vscode.extensions.getExtension('team12.codetwin-local')
   assert.ok(ext)
   await ext.activate()
   const all=await vscode.commands.getCommands(true)
   for(const c of ext.packageJSON.contributes.commands)assert.ok(all.includes(c.command),c.command)
   const demo=vscode.workspace.workspaceFolders[0].uri.fsPath
   const file=vscode.Uri.file(path.join(demo,'pricing.py'))
   const doc=await vscode.workspace.openTextDocument(file)
   assert.ok(doc.getText().includes('subtotal >= 500'))
   await vscode.commands.executeCommand('codetwin.timeline.focus')
   fs.writeFileSync(report,JSON.stringify({active:ext.isActive,commands:ext.packageJSON.contributes.commands.length,version:vscode.version}))
 } catch(e){fs.writeFileSync(report,JSON.stringify({error:String(e)}));throw e}
}
