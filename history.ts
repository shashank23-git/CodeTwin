import * as fs from 'node:fs'
import * as path from 'node:path'
type Snapshot={id:number; files:Record<string,string>; at:number}
type Session={start:number; events:Snapshot[]; end?:number; state:string; example?:boolean}
const valid=/^\d{10,16}\.json$/
export class History {
  constructor(private root?:string){}
  private file(id:number){
    if(!this.root || !valid.test(id+'.json'))throw Error('Open one local workspace to use saved sessions.')
    return path.join(this.root,'sessions',id+'.json')
  }
  list(){
    if(!this.root)return []
    const dir=path.join(this.root,'sessions')
    if(!fs.existsSync(dir))return []
    return fs.readdirSync(dir).filter(n=>valid.test(n)).map(n=>Number(n.split('.')[0])).sort((a,b)=>b-a)
  }
  save(s:Session){
    if(s.example)return
    const file=this.file(s.start)
    fs.mkdirSync(path.dirname(file),{recursive:true})
    const temp=file+'.pending'
    fs.writeFileSync(temp,JSON.stringify({saved:Date.now(),session:s}),{mode:0o600})
    fs.renameSync(temp,file)
  }
  load(id:number){
    const {saved,session:s}=JSON.parse(fs.readFileSync(this.file(id),'utf8'))
    if(!s||s.start!==id||!s.events?.length||s.events.some((e:Snapshot,i:number)=>e.id!==i))
      throw Error('Incomplete session. Cannot open for replay.')
    if(s.state!=='stopped'){
      require('./core').stop(s,saved)
      s.interrupted=true
    }
    return s
  }
  delete(id:number){
    const file=this.file(id)
    fs.rmSync(file,{force:true})
    fs.rmSync(file+'.pending',{force:true})
  }
}
