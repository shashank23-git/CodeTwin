'use strict'
// Discover the local test tool from metadata only. Never invoke scripts from
// package.json, install dependencies or load a project's code during discovery.
const fs = require('node:fs')
const path = require('node:path')
const {createHash} = require('node:crypto')
const frameworks = ['vitest','jest']

function read(root,relative,limit=1024*1024) {
  const file=path.join(root,relative)
  const info=fs.lstatSync(file,{throwIfNoEntry:false})
  if (!info) return null
  if (!info.isFile() || info.nlink !== 1 || info.size > limit)
    throw Error('Cannot read npm metadata safely: '+relative)
  return fs.readFileSync(file)
}

function metadata(root,runner) {
  if (!frameworks.includes(runner)) throw Error('Choose auto, jest or vitest.')
  const manifest=read(root,'package.json')
  if (!manifest) throw Error('Open the project folder containing package.json.')
  const pkg=JSON.parse(manifest.toString('utf8').replace(/^\uFEFF/,''))
  if (![pkg.devDependencies,pkg.dependencies,pkg.optionalDependencies].some(d=>d && Object.hasOwn(d,runner)))
    throw Error('Project does not declare '+runner+'.')
  for (const dir of ['node_modules','node_modules/'+runner]) {
    if (!fs.lstatSync(path.join(root,dir),{throwIfNoEntry:false})?.isDirectory())
      throw Error('Missing local '+runner+' installation. Check the project dependencies.')
  }
  const local=read(root,'node_modules/'+runner+'/package.json')
  if (!local || JSON.parse(local.toString('utf8')).name!==runner)
    throw Error('Cannot identify the installed '+runner+' package.')
  return {manifest,local}
}

function runners(root) {
  return ['auto',...frameworks.filter(r=>{
    try {metadata(root,r);return true} catch {return false}
  })]
}

function projectSettings(root,runner='auto') {
  if (runner==='auto') return {runner}
  const {manifest,local}=metadata(root,runner)
  const hash=createHash('sha256').update(manifest).update(local)
  for (const name of ['package-lock.json','npm-shrinkwrap.json']) {
    const lock=read(root,name,16*1024*1024)
    if (lock) hash.update(name).update(lock)
  }
  return {runner,projectHash:hash.digest('hex')}
}

function verifyProject(root,session) {
  if (!session.runner || session.runner==='auto') return
  if (projectSettings(root,session.runner).projectHash!==session.projectHash)
    throw Error('The npm manifest, lockfile or test runner changed. Start a new recording.')
}

module.exports={runners,projectSettings,verifyProject,frameworks}
